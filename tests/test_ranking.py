import csv
import random
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from stylerank import __main__ as commands
from stylerank import config
from stylerank.api import create_app
from stylerank.api.picks import PickService
from stylerank.baselines import Popular
from stylerank.demo_data import write_demo
from stylerank.evaluation import buyers_in_week
from stylerank.features import FEATURES
from stylerank.history import History
from stylerank.prepare import prepare
from stylerank.ranking import Examples, Ranker, best_first, train
from stylerank.scoring import score
from tests.test_api import register, visitor

TODAY = date(2020, 9, 9)


@pytest.fixture(scope="module")
def loyal(tmp_path_factory):
    """Shoppers who, week after week, mostly buy one favourite article each. A useful model must learn that."""
    folder = tmp_path_factory.mktemp("loyal")
    write_demo(folder / "raw", customers=400, products=80)
    with (folder / "raw" / "customers.csv").open() as file:
        customers = [row["customer_id"] for row in csv.DictReader(file)]
    with (folder / "raw" / "articles.csv").open(encoding="utf-8") as file:
        articles = [row["article_id"] for row in csv.DictReader(file)]
    rng = random.Random(0)
    rows = []
    for customer in customers:
        favourite = rng.choice(articles)
        for week in range(20):
            if rng.random() < 0.6:
                day = date(2020, 9, 22) - timedelta(days=7 * week + rng.randrange(7))
                rows.append((day.isoformat(), customer, favourite if rng.random() < 0.7 else rng.choice(articles), 0.05, 2))
    rows.sort()
    with (folder / "raw" / "transactions_train.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["t_dat", "customer_id", "article_id", "price", "sales_channel_id"])
        writer.writerows(rows)
    prepare(folder / "raw", folder / "out")
    return folder / "out"


@pytest.fixture(scope="module")
def model(loyal):
    return train(loyal, TODAY, rounds=30, say=lambda *_: None)


def test_model_learns_a_clear_habit(loyal, model):
    buyers = buyers_in_week(loyal, TODAY, TODAY + timedelta(days=6))
    history = History(loyal, today=TODAY)
    result = {m.name: score(m.recommend(history, buyers.users, 12), buyers.truth_rows, buyers.truth_articles)["MAP@12"].mean()
              for m in (model, Popular(7))}
    history.close()
    assert result["ranker"] > 0.5 > 5 * result["popular-7d"]
    assert model.trained_through == date(2020, 9, 8)


def test_training_cannot_see_the_future(loyal, model, tmp_path):
    """Remove every sale from today on. The model must come out exactly the same."""
    import shutil

    import duckdb
    shutil.copytree(loyal, tmp_path / "cut")
    for name in ("daily_sales", "recent_sales_by_age"):
        source, target = loyal / f"{name}.parquet", tmp_path / "cut" / f"{name}.parquet"
        target.unlink()
        duckdb.connect().execute(f"COPY (SELECT * FROM '{source.as_posix()}' WHERE day < DATE '{TODAY}') TO '{target.as_posix()}' (FORMAT parquet)")
    kept = set()
    for name, keep in (("orders", lambda row: row["placed_at"][:10] < TODAY.isoformat()), ("order_items", lambda row: row["order_id"] in kept)):
        with (loyal / f"{name}.csv").open() as file:
            reader = csv.DictReader(file)
            rows = [row for row in reader if keep(row)]
        if name == "orders":
            kept = {row["order_id"] for row in rows}
        with (tmp_path / "cut" / f"{name}.csv").open("w", newline="") as file:
            writer = csv.DictWriter(file, reader.fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    again = train(tmp_path / "cut", TODAY, rounds=30, say=lambda *_: None)
    assert again.booster.model_to_string() == model.booster.model_to_string()


def test_best_first():
    examples = Examples(np.zeros((5, 1)), np.array([0, 0, 0, 2, 2]), np.array([7, 8, 9, 7, 8]), np.zeros(5))
    lists = best_first(examples, np.array([0.1, 0.9, 0.5, 0.3, 0.3]), customers=3, k=2)
    assert lists.tolist() == [[8, 9], [-1, -1], [7, 8]]


def test_save_and_load_give_the_same_picks(loyal, model, tmp_path):
    assert Ranker.load(tmp_path / "models") is None
    model.save(tmp_path / "models")
    loaded = Ranker.load(tmp_path / "models")
    history = History(loyal, today=TODAY)
    # Asking in small parts must not change anything either.
    first, second = model.recommend(history, np.arange(1, 41), 12), loaded.recommend(history, np.arange(1, 41), 12, part=7)
    history.close()
    assert (first == second).all() and (loaded.rounds, loaded.data) == (30, model.data)


def test_number_of_trees_is_chosen_on_the_check_week(loyal):
    said = []
    chosen = train(loyal, TODAY, weeks=3, say=said.append)
    scores = {int(line.split()[0]): float(line.split()[3]) for line in said if "on the check week" in line}
    assert chosen.rounds == max(scores, key=scores.get) and len(chosen.importance()) == len(FEATURES)


def test_too_little_data_is_explained(loyal):
    with pytest.raises(SystemExit, match="too few purchases"):
        train(loyal, date(2019, 1, 1), rounds=5, say=lambda *_: None)


@pytest.fixture
def picking(db, test_database, loyal, model, tmp_path, monkeypatch):
    """The shop with a trained model behind it."""
    monkeypatch.setattr(config, "PROCESSED_DIR", loyal)
    monkeypatch.setattr(config, "MODEL_DIR", tmp_path / "models")
    db.autocommit = False
    from stylerank.database import load
    from stylerank.evaluation import activate
    load(db, loyal)
    model.save(tmp_path / "models")
    activate(db, "ranking", "popular-7d", {}, TODAY)
    activate(db, "ranking", model.name, model.settings, model.trained_through)
    db.autocommit = True
    service = PickService(loyal, tmp_path / "models")
    assert service.load()
    with TestClient(create_app({**config.api_db_settings(), "dbname": test_database["dbname"]}, tmp_path / "site", service)) as shop:
        yield shop


def order(person, article):
    assert person.put(f"/api/cart/{article}", json={"quantity": 1}).status_code == 200
    assert person.post("/api/orders").status_code == 201


def stocked(db, count=1):
    return [row[0] for row in db.execute("""SELECT min(article_id) FROM articles WHERE stock_on_hand > 3
        GROUP BY product_id HAVING count(*) > 1 ORDER BY 1 LIMIT %s""", (count,)).fetchall()]


def test_new_shopper_gets_best_sellers(picking):
    picks = register(picking, "sara@example.com").get("/api/picks").json()
    assert not picks["personal"] and 0 < len(picks["articles"]) <= 12
    assert {a["reason"] for a in picks["articles"]} == {"Popular this week"}
    assert visitor(picking).get("/api/picks").status_code == 401


def test_picks_follow_shop_orders(picking, db):
    sara, omar = register(picking, "sara@example.com"), register(picking, "omar@example.com")
    article = stocked(db)[0]
    order(sara, article)
    picks = sara.get("/api/picks").json()
    assert picks["personal"]
    assert picks["articles"][0]["article_id"] == article and picks["articles"][0]["reason"] == "You bought this before"
    assert not omar.get("/api/picks").json()["personal"]
    # Another shopper's request in between leaves nothing behind.
    assert [a["article_id"] for a in sara.get("/api/picks").json()["articles"]] == [a["article_id"] for a in picks["articles"]]


def test_shop_rules(picking, db):
    sara = register(picking, "sara@example.com")
    article, other = stocked(db, 2)
    order(sara, article)
    db.execute("UPDATE articles SET stock_on_hand = 0 WHERE article_id = %s", (article,))
    sara.put(f"/api/cart/{other}", json={"quantity": 1})
    shown = [a["article_id"] for a in sara.get("/api/picks").json()["articles"]]
    assert article not in shown and other not in shown
    products = [r[0] for r in db.execute("SELECT product_id FROM articles WHERE article_id = ANY (%s)", (shown,)).fetchall()]
    assert len(products) == len(set(products))


def test_personal_picks_can_be_switched_off(picking, db):
    sara = register(picking, "sara@example.com")
    order(sara, stocked(db)[0])
    assert sara.patch("/api/me", json={"personalise": False}).json()["personalise"] is False
    assert not sara.get("/api/picks").json()["personal"] and sara.get("/api/me").json()["personalise"] is False
    sara.patch("/api/me", json={"personalise": True})
    assert sara.get("/api/picks").json()["personal"]


def test_clicks_and_orders_are_credited(picking, db):
    sara, omar = register(picking, "sara@example.com"), register(picking, "omar@example.com")
    order(sara, stocked(db)[0])
    picks = sara.get("/api/picks").json()
    article, url = picks["articles"][1]["article_id"], f"/api/picks/{picks['request_id']}/events"
    click = {"article_id": article, "event_type": "click"}
    assert sara.post(url, json=click).status_code == 204
    assert omar.post(url, json=click).status_code == 404
    assert sara.post(url, json={**click, "article_id": 999999999}).status_code == 404
    assert sara.post(url, json={**click, "event_type": "purchase"}).status_code == 422
    order(sara, article)
    shown, clicked, purchased = db.execute("SELECT shown, clicked, purchased FROM recommendation_funnel WHERE name = 'ranker'").fetchone()
    assert (clicked, purchased) == (1, 1) and shown >= 2


def test_old_and_new_orders_keep_their_place_in_time(loyal, model, tmp_path):
    model.save(tmp_path)
    service = PickService(loyal, tmp_path)
    assert service.load() and service._history.last_day == date(2020, 9, 22)
    now = datetime.now(timezone.utc)
    service.picks(1, [(100000001, now, 1, 0.05), (100000001, now - timedelta(days=3), 1, 0.05),
                      (100000001, datetime(2020, 8, 1, 12, tzinfo=timezone.utc), 1, 0.05)])
    days = [r[0] for r in service._history.db.execute("SELECT day FROM purchases WHERE user_id = 1 ORDER BY day").fetchall()]
    assert days == [date(2020, 8, 1), date(2020, 9, 19), date(2020, 9, 22)]


def test_model_from_other_data_is_not_used(loyal, model, tmp_path):
    write_demo(tmp_path / "raw", customers=50, products=30)
    prepare(tmp_path / "raw", tmp_path / "out")
    model.save(tmp_path / "models")
    assert not PickService(tmp_path / "out", tmp_path / "models").load()


def test_shop_works_without_a_model(db, test_database, tmp_path, loyal):
    db.autocommit = False
    from stylerank.database import load
    load(db, loyal)
    db.autocommit = True
    with TestClient(create_app({**config.api_db_settings(), "dbname": test_database["dbname"]}, tmp_path, PickService(tmp_path, tmp_path))) as shop:
        picks = register(shop, "sara@example.com").get("/api/picks").json()
        assert picks["request_id"] is None and picks["articles"] and not picks["personal"]


def test_show_picks_command(picking, db, capsys):
    db.autocommit = False
    commands.show_picks(db, 1)
    assert "Picks:" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="bought nothing"):
        commands.show_picks(db, 999999)
