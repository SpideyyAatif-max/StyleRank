"""The ranking model: LightGBM learns from past weeks which candidates customers went on to buy.

For each training week, the model sees what was known on the first day of that week and learns from what was bought
during it. It never sees a purchase from the week it will be scored on.
"""
import json
import time
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .baselines import EMPTY
from .candidates import Candidates
from .features import FEATURES, as_matrix, feature_query
from .history import DataInfo, History, data_info
from .scoring import LIST_LENGTH, score

WEEK = timedelta(days=7)
ROUNDS_TO_TRY = (50, 100, 150, 200, 300, 400)
PARAMETERS = {
    "objective": "lambdarank", "metric": "None", "lambdarank_truncation_level": 20, "learning_rate": 0.05,
    "num_leaves": 31, "min_data_in_leaf": 100, "feature_fraction": 0.7, "bagging_fraction": 0.8, "bagging_freq": 1,
    "lambda_l2": 5.0, "seed": 0, "deterministic": True, "force_row_wise": True, "verbose": -1,
}


@dataclass
class Examples:
    matrix: np.ndarray
    rows: np.ndarray
    articles: np.ndarray
    bought: np.ndarray


def _fetch(history: History, query: str) -> Examples:
    found = history.db.execute(query + " ORDER BY row, slot").fetchnumpy()
    return Examples(as_matrix(found), np.asarray(found["row"]), np.asarray(found["article_id"]), np.asarray(found["bought"]))


def _labelled(history: History, candidates: Candidates, buyers, keep: float | None) -> Examples:
    """The candidates of a week's buyers, marked with what they bought. `keep` thins out the ones not bought."""
    candidates.build(history, buyers.users)
    features = feature_query(history)
    history.db.register("truth_rows", {"row": buyers.truth_rows, "article_id": buyers.truth_articles})
    history.db.execute("CREATE OR REPLACE TEMP TABLE truth AS SELECT * FROM truth_rows")
    history.db.unregister("truth_rows")
    query = f"""SELECT f.*, (t.article_id IS NOT NULL)::INT AS bought FROM ({features}) f
                LEFT JOIN truth t ON t.row = f.row AND t.article_id = f.article_id"""
    if keep is not None:
        # A customer without a single hit among the candidates teaches the model nothing about order.
        query = f"""SELECT * FROM ({query}) WHERE row IN (SELECT c.row FROM candidates c JOIN truth USING (row, article_id))
                    AND (bought = 1 OR md5_number_lower(row || '-' || article_id) % 1000 < {int(keep * 1000)})"""
    return _fetch(history, query)


def best_first(examples: Examples, scores: np.ndarray, customers: int, k: int) -> np.ndarray:
    """Each customer's k highest-scoring articles."""
    order = np.lexsort((examples.articles, -scores, examples.rows))
    rows, articles = examples.rows[order], examples.articles[order]
    starts = np.r_[True, rows[1:] != rows[:-1]] if len(rows) else np.zeros(0, dtype=bool)
    places = np.arange(len(rows)) - np.maximum.accumulate(np.where(starts, np.arange(len(rows)), 0)) if len(rows) else rows
    kept = places < k
    lists = np.full((customers, k), EMPTY, dtype=np.int64)
    lists[rows[kept], places[kept]] = articles[kept]
    return lists


def _fit(weeks: list[Examples], rounds: int):
    import lightgbm
    data = lightgbm.Dataset(
        np.concatenate([w.matrix for w in weeks]), np.concatenate([w.bought for w in weeks]),
        group=np.concatenate([np.unique(w.rows, return_counts=True)[1] for w in weeks]), feature_name=list(FEATURES))
    return lightgbm.train(PARAMETERS, data, num_boost_round=rounds)


def train(folder: Path, today: date, rounds: int | None = None, weeks: int = 6, keep: float = 0.3,
          candidates: Candidates = Candidates(), say=print) -> "Ranker":
    """
    Learn from the `weeks` weeks before `today`. Without `rounds`, choose it first: train on all but the last of
    those weeks, see which number of trees does best on that last week, then train again on all of them.
    """
    from .evaluation import buyers_in_week
    learning, check = [], None
    for back in range(weeks, 0, -1):
        began, start = time.monotonic(), today - back * WEEK
        buyers = buyers_in_week(folder, start, start + timedelta(days=6))
        if not len(buyers.users):
            continue
        history = History(folder, today=start)
        examples = _labelled(history, candidates, buyers, keep)
        if len(examples.rows):
            learning.append(examples)
        if back == 1 and rounds is None:
            check = (_labelled(history, candidates, buyers, keep=None), buyers)
        history.close()
        say(f"Week of {start}: {int(examples.bought.sum()):,} purchases to learn from ({time.monotonic() - began:.0f} s)")
    if not learning or sum(int(w.bought.sum()) for w in learning) < 10:
        raise SystemExit("There are too few purchases to learn from.")

    if rounds is None:
        rounds = ROUNDS_TO_TRY[2]
        if check and len(learning) > 1:
            trial, (examples, buyers) = _fit(learning[:-1], max(ROUNDS_TO_TRY)), check
            results = {}
            for number in ROUNDS_TO_TRY:
                lists = best_first(examples, trial.predict(examples.matrix, num_iteration=number), len(buyers.users), LIST_LENGTH)
                results[number] = float(score(lists, buyers.truth_rows, buyers.truth_articles)["MAP@12"].mean())
                say(f"  {number} trees: MAP@12 {results[number]:.5f} on the check week")
            rounds = max(results, key=results.get)
        say(f"Using {rounds} trees.")
    return Ranker(_fit(learning, rounds), rounds, today - timedelta(days=1), candidates, data_info(folder))


class Ranker:
    name = "ranker"

    def __init__(self, booster, rounds: int, trained_through: date, candidates: Candidates, data: DataInfo):
        if booster.feature_name() != list(FEATURES):
            raise SystemExit("The saved model was trained with other features. Run the train step again.")
        self.booster, self.rounds, self.trained_through = booster, rounds, trained_through
        self.candidates, self.data = candidates, data

    @property
    def settings(self) -> dict:
        return {"method": "lightgbm", "trees": self.rounds, "parameters": PARAMETERS, "features": list(FEATURES),
                "candidates": asdict(self.candidates)}

    def recommend(self, history: History, users: np.ndarray, k: int, part: int = 5000) -> np.ndarray:
        users = np.asarray(users, dtype=np.int64)
        lists = [self._recommend_part(history, users[i:i + part], k) for i in range(0, len(users), part)]
        return np.concatenate(lists) if lists else np.empty((0, k), dtype=np.int64)

    def _recommend_part(self, history: History, users: np.ndarray, k: int) -> np.ndarray:
        self.candidates.build(history, users)
        examples = _fetch(history, f"SELECT *, 0 AS bought FROM ({feature_query(history)})")
        return best_first(examples, self.booster.predict(examples.matrix), len(users), k)

    def score_one(self, history: History, user: int, extra: list[int] = ()) -> tuple[np.ndarray, np.ndarray]:
        """One customer's candidates and some extra articles, each with its score."""
        self.candidates.build(history, np.array([user]))
        if len(extra):
            history.db.execute("""INSERT INTO candidates (row, article_id, slot)
                SELECT 0, article_id, 1000000 + article_id FROM articles WHERE article_id IN (SELECT unnest($extra::BIGINT[]))
                AND article_id NOT IN (SELECT article_id FROM candidates)""", {"extra": list(extra)})
        examples = _fetch(history, f"SELECT *, 0 AS bought FROM ({feature_query(history)})")
        return examples.articles, self.booster.predict(examples.matrix)

    def importance(self) -> list[tuple[str, float]]:
        """The share of the model's improvement that each feature brought."""
        gains = self.booster.feature_importance("gain")
        return sorted(zip(FEATURES, (gains / max(gains.sum(), 1)).tolist()), key=lambda pair: -pair[1])

    def save(self, folder: Path) -> None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.booster.save_model(str(folder / "ranker.txt"))
        details = {"rounds": self.rounds, "trained_through": self.trained_through.isoformat(),
                   "candidates": asdict(self.candidates), "data": asdict(self.data)}
        (folder / "ranker.json").write_text(json.dumps(details, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, folder: Path) -> "Ranker | None":
        path = Path(folder) / "ranker.json"
        if not path.exists():
            return None
        details = json.loads(path.read_text(encoding="utf-8"))
        # Read as text, because LightGBM cannot open every Windows path by itself.
        text = (Path(folder) / "ranker.txt").read_text(encoding="utf-8")
        try:
            import lightgbm
            booster = lightgbm.Booster(model_str=text)
        except (ImportError, OSError):  # OSError: LightGBM is there, but a system library it needs is not
            from .trees import Trees
            booster = Trees(text)
        return cls(booster, details["rounds"], date.fromisoformat(details["trained_through"]), Candidates(**details["candidates"]),
                   DataInfo(**details["data"]))
