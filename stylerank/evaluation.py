"""Score recommenders on one week of real purchases and store the results in PostgreSQL."""
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import psycopg

from . import config
from .candidates import Candidates, source_lists
from .history import PURCHASES, History, data_info, purchase_files
from .scoring import FOUND, LIST_LENGTH, average_with_interval, found_share, score

WEEKS = {"tuning": (config.TUNE_START, config.TUNE_END), "final": (config.TEST_START, config.TEST_END)}
GAIN = " gain over "


@dataclass
class Buyers:
    """The customers who bought something in the week, and what they bought."""
    users: np.ndarray
    truth_rows: np.ndarray
    truth_articles: np.ndarray
    groups: dict[str, np.ndarray]


def buyers_in_week(folder: Path, start: date, end: date) -> Buyers:
    db = duckdb.connect()
    db.execute("CREATE TABLE purchases AS " + PURCHASES, purchase_files(folder))
    week = {"start": start, "end": end}
    db.execute("""CREATE TABLE buyers AS SELECT user_id, row_number() OVER (ORDER BY user_id) - 1 AS row
                  FROM (SELECT DISTINCT user_id FROM purchases WHERE day BETWEEN $start AND $end)""", week)
    truth = db.execute("""SELECT DISTINCT b.row, p.article_id FROM purchases p JOIN buyers b USING (user_id)
                          WHERE p.day BETWEEN $start AND $end ORDER BY ALL""", week).fetchnumpy()
    people = db.execute("""
        SELECT b.user_id, coalesce($year - u.birth_year, -1) AS age,
               EXISTS (SELECT 1 FROM purchases p WHERE p.user_id = b.user_id AND p.day < $start) AS returning
        FROM buyers b LEFT JOIN read_csv($users, header = true, all_varchar = false) u USING (user_id)
        ORDER BY b.row""", {"start": start, "year": start.year, "users": str(Path(folder) / "users.csv")}).fetchnumpy()
    db.close()
    age, returning = np.asarray(people["age"]), np.asarray(people["returning"], dtype=bool)
    ages = {f"age {name}": (age >= low) & (age < high) for name, low, high in config.AGE_GROUPS}
    return Buyers(
        users=np.asarray(people["user_id"], dtype=np.int64),
        truth_rows=np.asarray(truth["row"]), truth_articles=np.asarray(truth["article_id"]),
        groups={"all": np.ones(len(age), dtype=bool), "new customers": ~returning, "returning customers": returning,
                **ages, "age unknown": age < 0})


@dataclass(frozen=True)
class Result:
    model: str
    metric: str
    group: str
    value: float
    low: float
    high: float
    customers: int


def _summarise(scores: dict[str, dict[str, np.ndarray]], groups: dict[str, np.ndarray], reference: str) -> list[Result]:
    """Averages for every model, metric and group, plus gains measured customer by customer against `reference`."""
    results = []
    for name, values in scores.items():
        for metric, each in values.items():
            for group, members in groups.items():
                if members.any():
                    count = int(members.sum())
                    results.append(Result(name, metric, group, *average_with_interval(each[members]), count))
                    if name != reference:
                        gain = each[members] - scores[reference][metric][members]
                        results.append(Result(name, metric + GAIN + reference, group, *average_with_interval(gain), count))
    return results


def _week_and_past(folder: Path, week: str) -> tuple[Buyers, History]:
    start, end = WEEKS[week]
    buyers = buyers_in_week(folder, start, end)
    if not len(buyers.users):
        raise SystemExit(f"No sampled customer bought anything from {start} to {end}.")
    return buyers, History(folder, today=start)


def compare(models, folder: Path, week: str, reference: str) -> list[Result]:
    """Score every recommender for the same customers. Gains are over the one named `reference`."""
    buyers, history = _week_and_past(folder, week)
    scores = {m.name: score(m.recommend(history, buyers.users, LIST_LENGTH), buyers.truth_rows, buyers.truth_articles)
              for m in models}
    history.close()
    return _summarise(scores, buyers.groups, reference)


def compare_candidates(candidates: Candidates, folder: Path, week: str) -> list[Result]:
    """How many real purchases are among the candidates, and among each source alone?"""
    buyers, history = _week_and_past(folder, week)
    lists = {candidates.name: candidates.recommend(history, buyers.users, candidates.size)}
    lists |= source_lists(history, len(buyers.users), candidates.size)
    history.close()
    scores = {name: {FOUND: found_share(picks, buyers.truth_rows, buyers.truth_articles)} for name, picks in lists.items()}
    return _summarise(scores, buyers.groups, reference="popular only")


def test_set_name(folder: Path, week: str) -> str:
    """Scores compare only within one name, so it says which data and which sample they came from."""
    info = data_info(folder)
    source = "MADE-UP DATA" if info.made_up else "H&M data"
    return f"{source}, {week} week, {info.customers:,} customers sampled (seed {info.seed})"


def already_scored(conn: psycopg.Connection, test_set: str) -> bool:
    return conn.execute("SELECT EXISTS (SELECT 1 FROM evaluation_results WHERE test_set = %s)", (test_set,)).fetchone()[0]


def activate(conn: psycopg.Connection, stage: str, name: str, settings: dict, trained_through: date | None) -> None:
    """Make this the one live model of its stage."""
    with conn.transaction():
        conn.execute("UPDATE model_versions SET is_active = false WHERE stage = %s AND is_active", (stage,))
        conn.execute("""INSERT INTO model_versions (stage, name, settings, trained_through, is_active)
                        VALUES (%s, %s, %s, %s, true) ON CONFLICT (stage, name) DO UPDATE
                        SET settings = EXCLUDED.settings, trained_through = EXCLUDED.trained_through, is_active = true""",
                     (stage, name, json.dumps(settings), trained_through))
    conn.commit()


def store(conn: psycopg.Connection, stage: str, models: dict[str, dict], results: list[Result], test_set: str,
          trained_through: date) -> None:
    """`models` gives the settings of each model by name."""
    with conn.transaction():
        ids = {}
        for name, settings in models.items():
            ids[name] = conn.execute(
                """INSERT INTO model_versions (stage, name, settings, trained_through) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (stage, name) DO UPDATE SET settings = EXCLUDED.settings,
                       trained_through = EXCLUDED.trained_through
                   RETURNING model_version_id""",
                (stage, name, json.dumps(settings), trained_through)).fetchone()[0]
        with conn.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO evaluation_results
                   (model_version_id, test_set, metric, customer_group, value, low, high, customers)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                [(ids[r.model], test_set, r.metric, r.group, r.value, r.low, r.high, r.customers) for r in results])
