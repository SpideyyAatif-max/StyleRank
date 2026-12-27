"""Do the answers fit the requests? People rate them without knowing which system gave them.

Four systems answer the same written requests:
  keyword    the shop's search, for any of the words
  meaning    the embedding model alone
  blended    the embedding model plus the ranking model, for a random returning customer
  assistant  the whole assistant, for the same customer

It runs in stages. 20 requests choose how much the request counts against buying habits. Only then are the answers to the
other 60 made, rated and scored, once. Everything stays in data/request-test on this computer, because it shows H&M products.
"""
import json
import random
from datetime import datetime
from pathlib import Path
from threading import Lock

import numpy as np

from . import assistant, config
from .scoring import average_with_interval
from .wishes import FILLER, Vocabulary, words_of

SYSTEMS = ("keyword", "meaning", "blended", "assistant")
WEIGHTS = (0.3, 0.5, 0.7, 0.9, 1.0)
SHOWN = 5
SCALE = {0: "Does not fit", 1: "Fits partly", 2: "Fits well"}
_lock = Lock()


def requests() -> dict[str, list[dict]]:
    return json.loads((config.ROOT / "evaluation" / "requests.json").read_text(encoding="utf-8"))


class Folder:
    """The files of one test. Written under another name first, so a crash cannot damage earlier ratings."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path or config.ROOT / "data" / "request-test")

    def read(self, name: str) -> dict | None:
        file = self.path / f"{name}.json"
        return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None

    def write(self, name: str, value: dict) -> None:
        self.path.mkdir(parents=True, exist_ok=True)
        temporary = self.path / f"{name}.unfinished"
        temporary.write_text(json.dumps(value), encoding="utf-8")
        temporary.replace(self.path / f"{name}.json")

    def raters(self) -> dict[int, dict[str, int]]:
        return {int(f.stem.split("-")[1]): json.loads(f.read_text(encoding="utf-8")) for f in sorted(self.path.glob("rater-*.json"))}

    @property
    def stage(self) -> str | None:
        """Which answers are being rated now: the test ones as soon as they exist."""
        return "test" if (self.path / "test.json").exists() else "tuning" if (self.path / "tuning.json").exists() else None


# ---- Making the lists ---------------------------------------------------------------------------------------------------

def _keyword(db, text: str) -> dict[int, dict]:
    words = [w for w in words_of(text) if w not in FILLER] or words_of(text)
    rows = db.execute("""SELECT a.article_id, a.product_id, p.name, ts_rank(s.document, q)::float8 AS match, tr.trend_rank
        FROM article_search s CROSS JOIN websearch_to_tsquery('english', %s) q JOIN articles a USING (article_id) JOIN products p USING (product_id)
        LEFT JOIN trending_articles tr USING (article_id) WHERE s.document @@ q AND a.stock_on_hand > 0
        ORDER BY match DESC, tr.trend_rank NULLS LAST, a.article_id LIMIT 200""", (" or ".join(words),)).fetchall()
    return {r["article_id"]: r for r in rows}


def _customers(db, count: int, seed: int) -> list[int]:
    found = [r["user_id"] for r in db.execute("""SELECT user_id FROM orders GROUP BY user_id HAVING count(*) >= 5 ORDER BY user_id""").fetchall()]
    return random.Random(seed).choices(found, k=count)


def make(open_db, split: str, encoder, llm, picks, weight: float | None) -> dict:
    """`picks` is the PickService. For tuning there is no weight yet, so the assistant answers once with each possible one."""
    asked = requests()[split]
    with open_db() as db:
        vocabulary = assistant.load_vocabulary(db)
        customers = _customers(db, len(asked), seed=len(asked))
    lists, readers = {}, set()
    for request, customer in zip(asked, customers):
        text, answers = request["text"], {}
        with open_db() as db:
            bought = [tuple(r.values()) for r in db.execute(
                "SELECT i.article_id, o.placed_at, i.quantity, i.unit_price::float8 AS price FROM orders o JOIN order_items i USING (order_id) "
                "WHERE o.user_id = %s", (customer,)).fetchall()]
            if weight is not None:
                found = _keyword(db, text)
                near = assistant.matching_articles(db, assistant.Wanted(style=text, audience="anyone"), _Everyone(vocabulary), encoder.encode(text), [])
                answers["keyword"] = assistant.varied(list(found), found)
                answers["meaning"] = assistant.varied(list(near), near)
        if weight is not None:
            likelihood = {a: score for a, (score, _) in picks.score(customer, bought, list(near)).items()}
            answers["blended"] = assistant.varied(assistant.blend(near, likelihood, weight), near)
        understood = assistant.understand([text], vocabulary, llm)
        readers.add(understood.reader)
        for w in ([weight] if weight is not None else WEIGHTS):
            answer, _ = assistant.find(open_db, [text], understood, vocabulary, encoder,
                                       lambda articles: picks.score(customer, bought, articles), [], already_asked=True, weight=w)
            answers["assistant" if weight is not None else f"assistant@{w}"] = [a["article_id"] for a in answer.articles]
        lists[request["id"]] = answers
    return {"made": f"{datetime.now():%Y-%m-%d %H:%M}", "split": split, "weight": weight, "embedding_model": encoder.model.name if encoder.model else "none",
            "readers": sorted(readers), "requests": asked, "lists": lists}


class _Everyone:
    """The systems without a reader cannot know who the clothes are for, so they leave no section out."""

    def __init__(self, vocabulary: Vocabulary):
        self.departments_for = {"anyone": []}
        self.colour_names, self.type_names = vocabulary.colour_names, vocabulary.type_names


# ---- Rating ---------------------------------------------------------------------------------------------------------------

def pairs(made: dict) -> list[tuple[str, int]]:
    """Every article that any system gave for a request, once, in an order that gives nothing away."""
    result = []
    for number, request in enumerate(made["requests"]):
        articles = sorted({a for answer in made["lists"][request["id"]].values() for a in answer})
        random.Random(number).shuffle(articles)
        result += [(request["id"], a) for a in articles]
    return result


def next_to_rate(folder: Folder, rater: int) -> dict:
    stage = folder.stage
    if not stage:
        return {"stage": None}
    made, ratings = folder.read(stage), folder.read(f"rater-{rater}") or {}
    todo = pairs(made)
    left = [p for p in todo if f"{p[0]}|{p[1]}" not in ratings]
    request = next((r for r in made["requests"] if left and r["id"] == left[0][0]), None)
    return {"stage": stage, "total": len(todo), "done": len(todo) - len(left),
            "request": request and {"id": request["id"], "text": request["text"], "articles": [a for r, a in left if r == request["id"]]}}


def rate(folder: Folder, rater: int, request_id: str, given: dict[int, int]) -> None:
    allowed = set(pairs(folder.read(folder.stage))) if folder.stage else set()
    if not all((request_id, article) in allowed and value in SCALE for article, value in given.items()):
        raise ValueError("Those articles are not part of this test.")
    with _lock:
        ratings = folder.read(f"rater-{rater}") or {}
        folder.write(f"rater-{rater}", ratings | {f"{request_id}|{article}": value for article, value in given.items()})


def finished(folder: Folder) -> list[int]:
    made = folder.read(folder.stage)
    needed = {f"{r}|{a}" for r, a in pairs(made)}
    return [rater for rater, ratings in folder.raters().items() if needed <= set(ratings)]


# ---- Scoring --------------------------------------------------------------------------------------------------------------

def ndcg(answer: list[int], value: dict[int, float]) -> float:
    """1.0 means the best rated articles in the best order. An empty place counts as zero."""
    discount = 1 / np.log2(np.arange(2, SHOWN + 2))
    gained = np.array([value.get(a, 0.0) for a in answer[:SHOWN]] + [0.0] * (SHOWN - len(answer[:SHOWN])))
    best = np.array((sorted(value.values(), reverse=True) + [0.0] * SHOWN)[:SHOWN])
    return float((gained * discount).sum() / (best * discount).sum()) if best.sum() else 0.0


def kappa(first: list[int], second: list[int]) -> float:
    """Cohen's kappa: how much two people agree beyond chance. 0 is chance, 1 is always."""
    a, b = np.array(first), np.array(second)
    agree, chance = (a == b).mean(), sum((a == k).mean() * (b == k).mean() for k in SCALE)
    return float((agree - chance) / (1 - chance)) if chance < 1 else 1.0


def scores(folder: Folder, split: str, raters: list[int]) -> dict[str, np.ndarray]:
    """NDCG@5 of every list, one number per request. Two people's ratings are averaged."""
    made, given = folder.read(split), folder.raters()
    result = {}
    for request in made["requests"]:
        answers = made["lists"][request["id"]]
        value = {a: float(np.mean([given[r][f"{request['id']}|{a}"] for r in raters])) for a in {a for x in answers.values() for a in x}}
        for system, answer in answers.items():
            result.setdefault(system, []).append(ndcg(answer, value))
    return {system: np.array(each) for system, each in result.items()}


def best_weight(folder: Folder, raters: list[int]) -> tuple[float, dict[float, float]]:
    found = scores(folder, "tuning", raters)
    means = {w: float(found[f"assistant@{w}"].mean()) for w in WEIGHTS}
    return max(means, key=lambda w: (round(means[w], 6), -abs(w - assistant.REQUEST_WEIGHT))), means


def limits_kept(db, made: dict) -> dict[str, tuple[int, int]]:
    """For requests that state a kind, colour or price: how many picks respect all of them?"""
    vocabulary = assistant.load_vocabulary(db)
    result = {system: [0, 0] for system in SYSTEMS}
    for request in made["requests"]:
        types = set().union(*map(vocabulary.types, request["kinds"]))
        colours = set().union(*map(vocabulary.colours, request["colours"]))
        if not (types or colours or request["bands"]):
            continue
        for system in SYSTEMS:
            for row in db.execute("""SELECT p.product_type_id, a.colour_id, b.price_band FROM articles a JOIN products p USING (product_id)
                    JOIN article_price_bands b USING (article_id) WHERE a.article_id = ANY (%s)""", (made["lists"][request["id"]][system],)).fetchall():
                kind, colour, band = row.values()
                result[system][1] += 1
                result[system][0] += ((not types or kind in types) and (not colours or colour in colours)
                                      and (not request["bands"] or band in request["bands"]))
    return {system: tuple(count) for system, count in result.items()}


def report(folder: Folder, db, raters: list[int]) -> str:
    made, found, limits = folder.read("test"), scores(folder, "test", raters), limits_kept(db, folder.read("test"))
    given = folder.raters()
    lines = ["# Request test", "", f"{len(made['requests'])} written requests, answered by four systems and rated blind by {len(raters)} "
             f"{'person' if len(raters) == 1 else 'people'} from 0 (does not fit) to 2 (fits well).", "",
             f"- Embedding model: {made['embedding_model']}", f"- Requests read by: {', '.join(made['readers'])}",
             f"- The request counts for {made['weight']:.0%}, chosen on 20 other requests", "",
             "| System | NDCG@5 | 95% interval | Gain over keyword search | 95% interval | Picks within the stated limits |", "|" + " --- |" * 6]
    for system in SYSTEMS:
        mean, low, high = average_with_interval(found[system])
        gain = "" if system == "keyword" else "{:+.3f} | {:+.3f} to {:+.3f}".format(*average_with_interval(found[system] - found["keyword"]))
        kept, total = limits[system]
        lines.append(f"| {system} | {mean:.3f} | {low:.3f} to {high:.3f} | {gain or ' | '} | {kept / max(total, 1):.1%} of {total} |")
    mean, low, _ = average_with_interval(found["assistant"] - found["keyword"])
    kept, total = limits["assistant"]
    lines += ["", f"- Better than keyword search, with the interval above zero: **{'passed' if low > 0 else 'not passed'}**",
              f"- At least 95% of the assistant's picks within the stated limits: **{'passed' if kept >= 0.95 * total else 'not passed'}**"]
    if len(raters) == 2:
        keys = [f"{r}|{a}" for r, a in pairs(made)]
        lines.append(f"- Agreement between the two people (Cohen's kappa): {kappa([given[raters[0]][k] for k in keys], [given[raters[1]][k] for k in keys]):.2f} "
                     f"on {len(keys):,} ratings")
    else:
        lines.append("- Only one person rated, so nobody checked these ratings.")
    return "\n".join([*lines, ""])
