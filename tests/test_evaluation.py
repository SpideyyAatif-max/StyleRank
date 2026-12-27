import csv
from datetime import date

import numpy as np
import pytest

from stylerank import __main__ as commands
from stylerank import config, evaluation
from stylerank.baselines import BuyAgain, Popular
from stylerank.demo_data import write_demo
from stylerank.history import History
from stylerank.prepare import prepare

A, B, C, D = 100001001, 100002001, 100003001, 100004001


def build(raw_dir, out, purchases):
    """Replace the purchases in the small hand-written files, then prepare them."""
    with (raw_dir / "articles.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    rows.append({**rows[0], "article_id": f"0{D}", "product_code": "0100004"})
    with (raw_dir / "articles.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    lines = [f"{day},{who},0{article},0.05,2" for day, who, article in purchases]
    (raw_dir / "transactions_train.csv").write_text("t_dat,customer_id,article_id,price,sales_channel_id\n" + "\n".join(lines) + "\n")
    prepare(raw_dir, out)
    with (out / "users.csv").open(encoding="utf-8") as file:
        ids = {row["birth_year"]: int(row["user_id"]) for row in csv.DictReader(file)}
    return {"aaa": ids["1990"], "bbb": ids[""], "ccc": ids["1970"]}


PAST = [
    ("2020-08-01", "aaa", D),                                                     # old purchase
    ("2020-09-05", "aaa", A), ("2020-09-07", "aaa", B),                           # newest is B
    ("2020-09-06", "bbb", C), ("2020-09-06", "bbb", C), ("2020-09-06", "bbb", C),  # C sells best
    ("2020-09-08", "bbb", A),
    ("2020-08-20", "ccc", D), ("2020-08-20", "ccc", D), ("2020-08-20", "ccc", D), ("2020-08-20", "ccc", D),
]
FUTURE = [("2020-09-09", "aaa", D), ("2020-09-10", "ccc", D), ("2020-09-10", "ccc", D), ("2020-09-10", "ccc", D)]


def picks(out, model, users):
    history = History(out, today=date(2020, 9, 9))
    try:
        return [[a for a in row if a != -1] for row in model.recommend(history, np.array(list(users)), 12).tolist()]
    finally:
        history.close()


def test_popular_uses_only_the_last_days(raw_dir, tmp_path):
    ids = build(raw_dir, tmp_path / "out", PAST)
    assert picks(tmp_path / "out", Popular(7), [ids["aaa"], ids["ccc"]]) == [[C, A, B], [C, A, B]]
    assert picks(tmp_path / "out", Popular(40), [ids["aaa"]]) == [[D, C, A, B]]


def test_buy_again_puts_newest_own_purchases_first(raw_dir, tmp_path):
    ids = build(raw_dir, tmp_path / "out", PAST)
    out = tmp_path / "out"
    # Order of the answer follows the order of the question, and nothing repeats.
    assert picks(out, BuyAgain(30), [ids["ccc"], ids["aaa"]]) == [[D, C, A, B], [B, A, C]]
    assert picks(out, BuyAgain(60), [ids["aaa"]]) == [[B, A, D, C]]
    assert picks(out, BuyAgain(14), [ids["ccc"]]) == [[C, A, B]]


@pytest.mark.parametrize("model", [Popular(7), BuyAgain(30)])
def test_models_cannot_see_the_future(raw_dir, tmp_path, model):
    ids = build(raw_dir, tmp_path / "before", PAST)
    before = picks(tmp_path / "before", model, ids.values())
    same = build(raw_dir, tmp_path / "after", PAST + FUTURE)
    assert same == ids
    assert picks(tmp_path / "after", model, ids.values()) == before


def test_compare_on_a_tiny_week(raw_dir, tmp_path):
    build(raw_dir, tmp_path / "out", PAST + FUTURE)
    results = evaluation.compare([Popular(7), BuyAgain(30)], tmp_path / "out", "tuning", "popular-7d")
    found = {(r.model, r.metric, r.group): r for r in results}
    # aaa and ccc both bought D. Popular never lists it. Buy-again gives ccc a perfect list and aaa nothing.
    assert found["popular-7d", "Recall@10", "all"].value == 0
    assert found["buy-again-30d", "Recall@10", "all"].value == 0.5
    assert found["buy-again-30d", "Recall@10 gain over popular-7d", "all"].value == 0.5
    assert found["buy-again-30d", "MAP@12", "age 50 and over"].value == 1
    assert found["buy-again-30d", "MAP@12", "all"].customers == 2
    assert not any(r.group == "new customers" for r in results)


@pytest.fixture
def demo(tmp_path, monkeypatch, db, test_database):
    write_demo(tmp_path / "raw", customers=300, products=60)
    prepare(tmp_path / "raw", tmp_path / "out")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "out")
    monkeypatch.setattr(config, "MODEL_DIR", tmp_path / "models")
    db.autocommit = False
    return db


def test_evaluate_stores_labelled_scores(demo, capsys):
    commands.evaluate(demo, final=False)
    assert "Never report these numbers" in capsys.readouterr().out
    rows = demo.execute("""SELECT DISTINCT test_set, trained_through FROM evaluation_results
                           JOIN model_versions USING (model_version_id)""").fetchall()
    assert rows == [("MADE-UP DATA, tuning week, 300 customers sampled (seed 42)", date(2020, 9, 8))]
    assert demo.execute("SELECT count(*) FROM evaluation_results WHERE value NOT BETWEEN low AND high").fetchone()[0] == 0
    # Groups split everyone exactly once.
    counts = dict(demo.execute("""SELECT DISTINCT customer_group, customers FROM evaluation_results""").fetchall())
    assert sum(n for g, n in counts.items() if g.startswith("age")) == counts["all"]
    assert sum(n for g, n in counts.items() if g.endswith("customers")) == counts["all"]


def test_final_week_needs_a_model_and_is_scored_once(demo):
    with pytest.raises(SystemExit, match="Train the ranking model first"):
        commands.evaluate(demo, final=True)
    commands.train_ranker(demo)
    commands.evaluate(demo, final=True)
    with pytest.raises(SystemExit, match="already scored"):
        commands.evaluate(demo, final=True)
    commands.evaluate(demo, final=False)
    commands.evaluate(demo, final=False)


def test_unfinished_preparation_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="prepare step"):
        evaluation.test_set_name(tmp_path, "tuning")
