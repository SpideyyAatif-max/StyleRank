import csv
from datetime import date

import numpy as np
import pytest

from stylerank.candidates import SOURCES, Candidates
from stylerank.history import History
from tests.test_evaluation import A, B, C, D, FUTURE, PAST, build

# Shoppers aaa and bbb both buy A and C, so A and C go together. Only aaa buys B.
SHARED = [("2020-09-01", "aaa", A), ("2020-09-01", "aaa", B), ("2020-09-02", "bbb", A), ("2020-09-02", "bbb", C),
          ("2020-08-30", "aaa", C), ("2020-09-03", "ccc", D), ("2020-09-04", "ccc", D)]


def table(out, users, **settings):
    """For each asked customer: article -> its slot and its place in each source that has it."""
    history = History(out, today=date(2020, 9, 9))
    Candidates(**settings).build(history, np.array(list(users)))
    rows = history.db.execute(f"SELECT row, article_id, slot, {', '.join(s + '_place' for s in SOURCES)} FROM candidates").fetchall()
    history.close()
    result = [{} for _ in users]
    for row, article, slot, *places in rows:
        result[row][article] = {"slot": slot, **{s: p for s, p in zip(SOURCES, places) if p}}
    return result


def test_each_source_by_hand(raw_dir, tmp_path):
    ids = build(raw_dir, tmp_path / "out", SHARED)
    # own_days=2 leaves everyone without own purchases.
    (ccc, bbb) = table(tmp_path / "out", [ids["ccc"], ids["bbb"]], own_days=2, taste_limit=0)
    # Last 7 days: D twice, then A and C from bbb. ccc is 50, so D also leads that age group.
    assert ccc[D] == {"slot": 1, "age": 1, "popular": 1}
    assert set(ccc) == {A, C, D} and ccc[A]["popular"] == 2 and ccc[C]["popular"] == 3
    # The age of bbb is unknown, and that group bought A and C.
    assert bbb == {A: {"slot": 1, "age": 1, "popular": 2}, C: {"slot": 2, "age": 2, "popular": 3}, D: {"slot": 3, "popular": 1}}


def test_bought_together(raw_dir, tmp_path):
    ids = build(raw_dir, tmp_path / "out", SHARED)
    (bbb,) = table(tmp_path / "out", [ids["bbb"]], own_days=30)
    # A and C share two buyers. B shares only one with either, which counts as chance.
    assert {article for article, places in bbb.items() if "own" in places} == {A, C}
    assert {article for article, places in bbb.items() if "together" in places} == {A, C}


def test_other_colours_of_own_products(raw_dir, tmp_path):
    # 100001002 is the same product as A in another colour, and someone bought it this week.
    other = 100001002
    ids = build(raw_dir, tmp_path / "out", [("2020-06-01", "aaa", A), ("2020-09-05", "bbb", other), ("2020-09-05", "ccc", D)])
    (aaa, ccc) = table(tmp_path / "out", [ids["aaa"], ids["ccc"]])
    assert aaa[other]["colours"] == 1 and aaa[A]["own"] == 1
    assert "colours" not in ccc[other]


def test_taste_prefers_own_departments(raw_dir, tmp_path):
    with (raw_dir / "articles.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        row["department_no"] = "7" if row["product_code"] == "0100002" else "8"  # B alone is in department 7
    with (raw_dir / "articles.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    week = [("2020-09-05", "bbb", C)] * 3 + [("2020-09-05", "ccc", B)]
    ids = build(raw_dir, tmp_path / "out", [("2020-05-01", "aaa", B)] + week)
    (aaa, bbb) = table(tmp_path / "out", [ids["aaa"], ids["bbb"]])
    # C sells three times as much, but aaa has only ever bought from the department of B.
    assert aaa[B]["taste"] == 1 and "taste" not in aaa[C]
    assert bbb[C]["taste"] == 1 and "taste" not in bbb[B]


def test_order_and_size(raw_dir, tmp_path):
    ids = build(raw_dir, tmp_path / "out", SHARED)
    everyone = table(tmp_path / "out", ids.values(), own_days=30)
    for found in everyone:
        assert sorted(places["slot"] for places in found.values()) == list(range(1, len(found) + 1))
        first_source = [min(SOURCES.index(s) for s in places if s != "slot") for places in
                        sorted(found.values(), key=lambda places: places["slot"])]
        assert first_source == sorted(first_source)
    assert all(len(found) == 2 for found in table(tmp_path / "out", ids.values(), size=2))


def test_candidates_cannot_see_the_future(raw_dir, tmp_path):
    ids = build(raw_dir, tmp_path / "before", PAST)
    build(raw_dir, tmp_path / "after", PAST + FUTURE)
    assert table(tmp_path / "before", ids.values()) == table(tmp_path / "after", ids.values())


def test_popular_fills_every_place(tmp_path):
    from stylerank.demo_data import write_demo
    from stylerank.prepare import prepare
    write_demo(tmp_path / "raw", customers=600, products=200)
    prepare(tmp_path / "raw", tmp_path / "out")
    history = History(tmp_path / "out", today=date(2020, 9, 9))
    lists = Candidates(size=50).recommend(history, np.arange(1, 301), 50)
    history.close()
    assert (lists > 0).all() and all(len(set(row)) == 50 for row in lists.tolist())


def test_old_prepared_data_is_explained(raw_dir, tmp_path):
    build(raw_dir, tmp_path / "out", PAST)
    (tmp_path / "out" / "recent_sales_by_age.parquet").unlink()
    with pytest.raises(SystemExit, match="Run the prepare step again"):
        History(tmp_path / "out", today=date(2020, 9, 9))
