import re
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import errors

from stylerank import config
from stylerank.api import create_app
from stylerank.api.security import AttemptLimit, hash_password, make_token, password_matches, read_token
from stylerank.database import load
from stylerank.demo_data import write_demo
from stylerank.prepare import prepare

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session")
def demo_files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo")
    write_demo(folder / "raw", customers=200, products=60)
    prepare(folder / "raw", folder / "out")
    return folder / "out"


@pytest.fixture
def shop(db, test_database, demo_files, tmp_path):
    """The real API on a loaded test database, signed in to PostgreSQL with its own limited account."""
    db.autocommit = False
    load(db, demo_files)
    db.autocommit = True
    api_account = {**config.api_db_settings(), "dbname": test_database["dbname"]}
    with TestClient(create_app(api_account, site=tmp_path / "site")) as client:
        yield client


def visitor(shop):
    """Another browser on the same server, with its own cookies."""
    return TestClient(shop.app)


def register(shop, email):
    person = visitor(shop)
    reply = person.post("/api/register", json={"email": email, "password": PASSWORD})
    assert reply.status_code == 201, reply.text
    person.user_id = reply.json()["user_id"]
    return person


def staff(shop, db, role):
    person = register(shop, f"{role}@example.com")
    db.execute("UPDATE users SET role = %s WHERE user_id = %s", (role, person.user_id))
    return person


def in_stock(shop, count=1):
    return [a["article_id"] for a in shop.get("/api/articles?in_stock=true&page_size=60").json()["articles"]][:count]


# Accounts

def test_register_sign_out_and_in(shop):
    person = register(shop, "  Sara@Example.com ")
    assert person.get("/api/me").json() == {"user_id": person.user_id, "email": "sara@example.com", "role": "shopper",
                                              "personalise": True}
    assert person.post("/api/logout").status_code == 204
    assert person.get("/api/me").status_code == 401
    assert person.post("/api/login", json={"email": "SARA@example.com", "password": PASSWORD}).status_code == 200
    assert person.get("/api/me").status_code == 200


def test_cookie_is_hidden_from_scripts(shop):
    reply = visitor(shop).post("/api/register", json={"email": "a@example.com", "password": PASSWORD})
    assert "HttpOnly" in reply.headers["set-cookie"] and "SameSite=lax" in reply.headers["set-cookie"]


@pytest.mark.parametrize("email, password", [("not-an-email", PASSWORD), ("a@example.com", "short"), ("a b@example.com", PASSWORD)])
def test_bad_sign_ups_are_explained(shop, email, password):
    reply = shop.post("/api/register", json={"email": email, "password": password})
    assert reply.status_code == 422 and isinstance(reply.json()["detail"], str)


def test_same_email_cannot_register_twice(shop):
    register(shop, "sara@example.com")
    assert shop.post("/api/register", json={"email": "SARA@example.com", "password": PASSWORD}).status_code == 409


def test_nobody_can_register_as_admin(shop, test_database):
    reply = shop.post("/api/register", json={"email": "a@example.com", "password": PASSWORD, "role": "admin"})
    assert reply.json()["role"] == "shopper"
    with psycopg.connect(**{**config.api_db_settings(), "dbname": test_database["dbname"]}) as conn:
        conn.execute("SET ROLE login_app")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("INSERT INTO users (email, password_hash, role) VALUES ('x@example.com', '!', 'admin')")


def test_wrong_password_and_unknown_email_look_the_same(shop):
    register(shop, "sara@example.com")
    wrong = shop.post("/api/login", json={"email": "sara@example.com", "password": "wrong password"})
    unknown = shop.post("/api/login", json={"email": "nobody@example.com", "password": "wrong password"})
    assert (wrong.status_code, wrong.json()) == (unknown.status_code, unknown.json())
    assert wrong.status_code == 401


def test_loaded_customers_cannot_sign_in(shop):
    for password in ("!", ""):
        assert shop.post("/api/login", json={"email": "customer1@example.invalid", "password": password}).status_code == 401


def test_repeated_guesses_are_stopped(shop):
    guess = {"email": "sara@example.com", "password": "wrong password"}
    codes = [shop.post("/api/login", json=guess).status_code for _ in range(12)]
    assert codes == [401] * 10 + [429] * 2


def test_attempt_limit_reopens():
    limit = AttemptLimit(1, seconds=0.05)
    assert limit.allow("a") and not limit.allow("a") and limit.allow("b")
    import time
    time.sleep(0.06)
    assert limit.allow("a")


def test_forged_and_broken_tokens_are_refused(shop):
    assert read_token(make_token(5, "s" * 40), "s" * 40) == 5
    assert read_token(make_token(5, "t" * 40), "s" * 40) is None
    person = visitor(shop)
    for token in ("nonsense", make_token(1, "t" * 40)):
        person.cookies.set("stylerank_session", token)
        assert person.get("/api/me").status_code == 401


def test_password_hashes():
    stored = hash_password(PASSWORD)
    assert stored != hash_password(PASSWORD)
    assert password_matches(PASSWORD, stored)
    assert not password_matches("other", stored) and not password_matches("!", "!") and not password_matches("", None)


# Catalogue

def test_browsing_needs_no_account(shop):
    page = shop.get("/api/articles?page_size=5").json()
    assert len(page["articles"]) == 5 and page["has_more"]
    assert "password" not in shop.get("/api/articles").text


def test_pages_do_not_repeat_or_skip(shop, db):
    seen, page = [], 1
    while True:
        reply = shop.get(f"/api/articles?page={page}&page_size=20").json()
        seen += [a["article_id"] for a in reply["articles"]]
        if not reply["has_more"]:
            break
        page += 1
    assert len(seen) == len(set(seen)) == db.execute("SELECT count(*) FROM articles").fetchone()[0]


def test_filters_work_together(shop):
    choices = shop.get("/api/filters").json()
    kind, colour = choices["types"][0], choices["colours"][0]
    found = shop.get("/api/articles", params={"type": kind["id"], "colour": colour["id"], "in_stock": True,
                                             "sort": "price_low"}).json()["articles"]
    assert found
    assert {(a["type"], a["colour"], a["in_stock"]) for a in found} == {(kind["name"], colour["name"], True)}
    assert [a["price"] for a in found] == sorted(a["price"] for a in found)
    cheap = shop.get("/api/articles?price_band=1").json()["articles"]
    assert {a["price_band"] for a in cheap} == {1}


def test_search_matches_words_across_fields(shop):
    found = shop.get("/api/articles", params={"q": "black dresses"}).json()["articles"]
    assert found and all(a["colour"] == "Black" and a["type"] == "Dress" for a in found)


@pytest.mark.parametrize("q", ["'; DROP TABLE users; --", '"unclosed', "&|!()", "%", "\x00", "🙂", "the"])
def test_odd_searches_do_not_break(shop, q):
    assert shop.get("/api/articles", params={"q": q}).status_code == 200


@pytest.mark.parametrize("query", ["page=0", "page_size=1000", "price_band=9", "sort=drop", "type=-1", "unknown=1"])
def test_bad_filters_are_refused(shop, query):
    assert shop.get(f"/api/articles?{query}").status_code == 422


def test_article_page_lists_other_colours(shop, db):
    article_id, product_id, colours = db.execute("""SELECT min(article_id), product_id, count(*) FROM articles
        GROUP BY product_id HAVING count(*) > 1 LIMIT 1""").fetchone()
    article = shop.get(f"/api/articles/{article_id}").json()
    assert len(article["other_colours"]) == colours - 1
    assert shop.get("/api/articles/999999999").status_code == 404


# Cart and orders

def test_cart_to_order(shop, db):
    sara = register(shop, "sara@example.com")
    first, second = in_stock(shop, 2)
    before = db.execute("SELECT stock_on_hand FROM articles WHERE article_id = %s", (first,)).fetchone()[0]
    assert sara.put(f"/api/cart/{first}", json={"quantity": 1}).status_code == 200
    cart = sara.put(f"/api/cart/{second}", json={"quantity": 1}).json()
    assert len(cart["items"]) == 2 and cart["can_order"]
    assert cart["total"] == pytest.approx(sum(i["price"] for i in cart["items"]))
    assert len(sara.delete(f"/api/cart/{second}").json()["items"]) == 1
    order = sara.post("/api/orders")
    assert order.status_code == 201 and [i["article_id"] for i in order.json()["items"]] == [first]
    assert db.execute("SELECT stock_on_hand FROM articles WHERE article_id = %s", (first,)).fetchone()[0] == before - 1
    assert sara.get("/api/cart").json()["items"] == []
    assert [o["order_id"] for o in sara.get("/api/orders").json()] == [order.json()["order_id"]]
    assert sara.post("/api/orders").json()["detail"] == "Your cart is empty."


def test_shoppers_never_see_each_other(shop):
    sara, omar = register(shop, "sara@example.com"), register(shop, "omar@example.com")
    article = in_stock(shop)[0]
    sara.put(f"/api/cart/{article}", json={"quantity": 1})
    assert omar.get("/api/cart").json()["items"] == []
    omar.delete(f"/api/cart/{article}")
    assert len(sara.get("/api/cart").json()["items"]) == 1
    sara.post("/api/orders")
    assert omar.get("/api/orders").json() == []


def test_shopping_needs_an_account(shop):
    for method, path in (("GET", "/api/cart"), ("PUT", "/api/cart/1"), ("DELETE", "/api/cart/1"),
                         ("POST", "/api/orders"), ("GET", "/api/orders"), ("GET", "/api/me")):
        assert shop.request(method, path, json={"quantity": 1}).status_code == 401, path


def test_stock_limits_are_explained(shop, db):
    sara = register(shop, "sara@example.com")
    article = in_stock(shop)[0]
    db.execute("UPDATE articles SET stock_on_hand = 2 WHERE article_id = %s", (article,))
    assert sara.put(f"/api/cart/{article}", json={"quantity": 3}).json()["detail"] == "Only 2 left in stock."
    assert sara.put(f"/api/cart/{article}", json={"quantity": 0}).status_code == 422
    sara.put(f"/api/cart/{article}", json={"quantity": 2})
    db.execute("UPDATE articles SET stock_on_hand = 1 WHERE article_id = %s", (article,))
    assert sara.get("/api/cart").json()["can_order"] is False
    reply = sara.post("/api/orders")
    assert reply.status_code == 409 and "Nothing was ordered" in reply.json()["detail"]
    assert len(sara.get("/api/cart").json()["items"]) == 1
    db.execute("UPDATE articles SET stock_on_hand = 0 WHERE article_id = %s", (article,))
    assert sara.put(f"/api/cart/{article}", json={"quantity": 1}).json()["detail"] == "This article is sold out."


def test_twenty_shoppers_race_for_five_units(shop, db):
    article = in_stock(shop)[0]
    db.execute("UPDATE articles SET stock_on_hand = 5 WHERE article_id = %s", (article,))
    people = [register(shop, f"s{n}@example.com") for n in range(20)]
    for person in people:
        person.put(f"/api/cart/{article}", json={"quantity": 1})
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda person: person.post("/api/orders").status_code, people))
    assert (codes.count(201), codes.count(409)) == (5, 15)


# Staff

def test_merchandiser_changes_price_and_stock(shop, db):
    person, article = staff(shop, db, "merchandiser"), in_stock(shop)[0]
    changed = person.patch(f"/api/staff/articles/{article}", json={"price": "0.0777", "stock": 3}).json()
    assert (changed["price"], changed["stock"], len(changed["price_history"])) == (0.0777, 3, 2)
    assert shop.get(f"/api/articles/{article}").json()["price"] == 0.0777
    for bad in ({"price": 0}, {"price": -1}, {"stock": -1}, {"price": "NaN"}):
        assert person.patch(f"/api/staff/articles/{article}", json=bad).status_code == 422, bad
    assert person.patch("/api/staff/articles/999999999", json={"stock": 1}).status_code == 404
    assert person.get("/api/staff/users").status_code == 403


def test_shoppers_cannot_use_staff_pages(shop):
    sara, article = register(shop, "sara@example.com"), in_stock(shop)[0]
    for person, code in ((sara, 403), (shop, 401)):
        assert person.patch(f"/api/staff/articles/{article}", json={"stock": 1}).status_code == code
        assert person.get("/api/staff/users").status_code == code
        assert person.patch("/api/staff/users/1", json={"role": "admin"}).status_code == code


def test_analyst_sees_the_latest_scores(shop, db):
    analyst, sara = staff(shop, db, "analyst"), register(shop, "sara@example.com")
    assert analyst.get("/api/staff/evaluations").json() == []
    db.execute("INSERT INTO model_versions (stage, name) VALUES ('ranking', 'popular-7d'), ('ranking', 'buy-again-30d')")
    db.execute("""INSERT INTO evaluation_results
                  (model_version_id, test_set, metric, value, low, high, customers, run_at) VALUES
                  (1, 'week', 'MAP@12', 0.1, 0.05, 0.15, 9, '2026-01-01'), (1, 'week', 'MAP@12', 0.2, 0.1, 0.3, 9, '2026-01-02'),
                  (2, 'week', 'MAP@12', 0.3, 0.2, 0.4, 9, '2026-01-01')""")
    found = analyst.get("/api/staff/evaluations").json()
    assert [(r["model"], r["value"]) for r in found] == [("buy-again-30d", 0.3), ("popular-7d", 0.2)]
    assert sara.get("/api/staff/evaluations").status_code == 403
    assert staff(shop, db, "merchandiser").get("/api/staff/evaluations").status_code == 403
    assert analyst.get("/api/staff/users").status_code == 403


def test_admin_changes_roles_at_once(shop, db):
    admin, sara = staff(shop, db, "admin"), register(shop, "sara@example.com")
    article = in_stock(shop)[0]
    found = admin.get("/api/staff/users?q=SARA").json()
    assert [u["email"] for u in found] == ["sara@example.com"] and "password" not in str(found)
    assert admin.patch(f"/api/staff/users/{sara.user_id}", json={"role": "merchandiser"}).status_code == 200
    assert sara.get(f"/api/staff/articles/{article}").status_code == 200
    admin.patch(f"/api/staff/users/{sara.user_id}", json={"role": "shopper"})
    assert sara.get(f"/api/staff/articles/{article}").status_code == 403
    assert admin.patch(f"/api/staff/users/{admin.user_id}", json={"role": "shopper"}).status_code == 409
    assert admin.patch(f"/api/staff/users/{sara.user_id}", json={"role": "owner"}).status_code == 422


# The database account and the website files

def test_api_database_account_is_limited(shop, test_database):
    with psycopg.connect(**{**config.api_db_settings(), "dbname": test_database["dbname"]}, autocommit=True) as conn:
        for command in ("SELECT * FROM users", "SELECT * FROM orders", "SELECT * FROM articles", "DROP TABLE orders",
                        "SET ROLE stylerank", "SET ROLE merchandiser_app; DELETE FROM price_history",
                        "SET ROLE shop_app; SELECT * FROM users", "SET ROLE admin_app; SELECT password_hash FROM users"):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(command)
            conn.execute("RESET ROLE")


def test_website_files(shop, tmp_path):
    assert "npm run build" in shop.get("/").json()["detail"]
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("start page")
    (site / "app.js").write_text("script")
    (tmp_path / "secret.txt").write_text("private")
    assert shop.get("/app.js").text == "script"
    assert shop.get("/cart").text == "start page"
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "//etc/passwd"):
        assert "private" not in shop.get(path).text and "root:" not in shop.get(path).text
    assert shop.get("/api/nothing").status_code == 404


def test_env_file_keeps_existing_passwords(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    (tmp_path / ".env").write_text("DB_PASSWORD=mine")
    assert "DB_PASSWORD" not in config.write_env_file()
    text = (tmp_path / ".env").read_text()
    assert text.count("DB_PASSWORD=mine\n") == 1 and re.search(r"^APP_SECRET=.{60,}$", text, re.M)
    assert config.write_env_file() == []
