import psycopg
import pytest
from fastapi.testclient import TestClient

from stylerank import config, online
from stylerank.api import create_app
from stylerank.api.picks import PickService
from stylerank.database import create_schema, load, refresh_views
from stylerank.evaluation import WEEKS
from stylerank.open_catalogue import TYPES, write_open_catalogue
from stylerank.prepare import prepare
from stylerank.ranking import train
from tests.test_api import visitor


@pytest.fixture(scope="module")
def invented(tmp_path_factory):
    folder = tmp_path_factory.mktemp("open")
    write_open_catalogue(folder / "raw", customers=400, products=115)
    prepare(folder / "raw", folder / "out")
    train(folder / "out", WEEKS["tuning"][0], rounds=20, weeks=2, say=lambda *_: None).save(folder / "models")
    return folder


@pytest.fixture
def public(db, test_database, invented, monkeypatch, tmp_path):
    db.autocommit = False
    load(db, invented / "out")
    db.autocommit = True
    monkeypatch.setenv("DEMO_ACCOUNTS", "true")
    monkeypatch.setenv("CLIENT_ADDRESS_HEADER", "CF-Connecting-IP")
    service = PickService(invented / "out", invented / "models")
    assert service.load()
    with TestClient(create_app({**config.api_db_settings(), "dbname": test_database["dbname"]}, tmp_path, service)) as shop:
        yield shop


def test_catalogue_is_complete_and_repeatable(tmp_path):
    for name in ("a", "b"):
        write_open_catalogue(tmp_path / name, customers=50, products=46)
    for file in ("articles.csv", "customers.csv", "transactions_train.csv", "MADE_UP.txt"):
        assert (tmp_path / "a" / file).read_bytes() == (tmp_path / "b" / file).read_bytes()
    text = (tmp_path / "a" / "articles.csv").read_text()
    assert all(kind[1] in text for kind in TYPES)


def test_demo_account_has_a_past_and_personal_picks(public):
    person = visitor(public)
    user = person.post("/api/demo").json()
    assert user["email"].endswith("@demo.invalid") and user["role"] == "shopper"
    assert person.get("/api/orders").json() and person.get("/api/picks").json()["personal"]
    # Without a password nobody can come back to it, and nobody can leave personal data here.
    assert visitor(public).post("/api/login", json={"email": user["email"], "password": "none"}).status_code == 401
    assert visitor(public).post("/api/register", json={"email": "me@example.com", "password": "a long password"}).status_code == 403
    assert public.get("/api/site").json() == {"demo_accounts": True, "invented": True, "online_model": False}


def test_limits_count_visitors_and_not_the_proxy(public):
    codes = [visitor(public).post("/api/demo", headers={"CF-Connecting-IP": "9.9.9.9"}).status_code for _ in range(21)]
    assert codes == [201] * 20 + [429]
    assert visitor(public).post("/api/demo", headers={"CF-Connecting-IP": "8.8.8.8"}).status_code == 201


def test_no_demo_accounts_on_a_private_shop(db, test_database, tmp_path):
    with TestClient(create_app({**config.api_db_settings(), "dbname": test_database["dbname"]}, tmp_path, PickService(tmp_path, tmp_path))) as shop:
        assert shop.post("/api/demo").status_code == 404 and not shop.get("/api/site").json()["demo_accounts"]
        # A header that nobody asked for must not decide whose attempts are counted.
        assert shop.app.state.address_header == ""


def test_tidy_removes_only_old_demo_accounts(public, db):
    old, new = visitor(public), visitor(public)
    old_id, new_id = old.post("/api/demo").json()["user_id"], new.post("/api/demo").json()["user_id"]
    old.post("/api/chat", json={"text": "a dress"})
    db.execute("UPDATE users SET created_at = now() - interval '3 days' WHERE user_id = %s", (old_id,))
    before = db.execute("SELECT count(*) FROM users").fetchone()[0]
    db.autocommit = False
    assert online.tidy(db) == 1
    db.autocommit = True
    assert db.execute("SELECT count(*) FROM users").fetchone()[0] == before - 1
    assert db.execute("SELECT count(*) FROM orders WHERE user_id = %s", (old_id,)).fetchone()[0] == 0
    assert new.get("/api/orders").json() and old.get("/api/me").status_code == 401


def test_new_orders_do_not_take_over_trending(public, db):
    before = db.execute("SELECT array_agg(article_id ORDER BY article_id) FROM trending_articles").fetchone()[0]
    db.execute("INSERT INTO orders (user_id) VALUES (1)")  # an order of today, years after the data ends
    refresh_views(db, trending=False)
    assert db.execute("SELECT array_agg(article_id ORDER BY article_id) FROM trending_articles").fetchone()[0] == before


def test_real_data_is_refused(monkeypatch, tmp_path):
    (tmp_path / "info.json").write_text('{"made_up": false, "customers": 1, "seed": 1}')
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path)
    with pytest.raises(SystemExit, match="may not be published"):
        online.start_public()


def test_first_and_second_start(test_database, invented, monkeypatch, tmp_path):
    address = psycopg.conninfo.make_conninfo(**{k: v for k, v in test_database.items() if k != "sslmode"}, sslmode="prefer")
    with psycopg.connect(address, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
    settings = config.api_db_settings()
    monkeypatch.setenv("DATABASE_URL", address)
    monkeypatch.setenv("API_DB_PASSWORD", settings["password"])
    for name, folder in (("PROCESSED_DIR", "out"), ("MODEL_DIR", "models")):
        monkeypatch.setattr(config, name, invented / folder)
    monkeypatch.setattr(config, "VECTOR_DIR", tmp_path / "vectors")
    online.start_public()
    with psycopg.connect(address) as conn:
        articles = conn.execute("SELECT count(*) FROM article_embeddings").fetchone()[0]
        conn.execute("UPDATE articles SET stock_on_hand = 77 WHERE article_id = (SELECT min(article_id) FROM articles)")
    assert articles > 100
    online.start_public()  # must keep what is there
    with psycopg.connect(address) as conn:
        assert conn.execute("SELECT count(*) FROM articles WHERE stock_on_hand = 77").fetchone()[0] >= 1


def test_database_address(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://me:p%40ss@ep-cool-1-pooler.eu.neon.tech/shop?sslmode=require&channel_binding=require")
    settings = config.db_settings()
    assert (settings["host"], settings["password"], settings["dbname"], settings["sslmode"]) == ("ep-cool-1.eu.neon.tech", "p@ss", "shop", "require")
    assert config.api_db_settings()["user"] == "stylerank_api"
