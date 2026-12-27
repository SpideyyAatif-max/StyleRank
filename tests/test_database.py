from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from psycopg import errors

from stylerank.database import create_schema, load, summary
from stylerank.prepare import prepare


def add_shop(db, shoppers=2, articles=3, stock=10):
    db.execute("INSERT INTO departments VALUES (1, 'Occasion', 'Women')")
    db.execute("INSERT INTO product_types VALUES (1, 'Dress', 'Full body')")
    db.execute("INSERT INTO colours VALUES (1, 'Black')")
    db.execute("INSERT INTO products VALUES (1, 'Dress A', 1, 1)")
    db.execute("""INSERT INTO articles (article_id, product_id, colour_id, pattern, current_price, stock_on_hand)
                  SELECT n, 1, 1, 'Solid', 0.05, %s FROM generate_series(1, %s) n""", (stock, articles))
    db.execute("""INSERT INTO users (email, password_hash, role)
                  SELECT 's' || n || '@example.invalid', '!', 'shopper' FROM generate_series(1, %s) n""", (shoppers,))


def as_role(settings, role, user_id=None):
    conn = psycopg.connect(**settings, autocommit=True)
    conn.execute(f"SET ROLE {role}")
    if user_id:
        conn.execute("SELECT set_config('app.user_id', %s, false)", (str(user_id),))
    return conn


def buy_all_at_once(settings, shoppers):
    start = Barrier(len(shoppers))

    def buy(user_id):
        with as_role(settings, "shop_app", user_id) as conn:
            start.wait()
            try:
                conn.execute("SELECT place_order(%s)", (user_id,))
                return "bought"
            except psycopg.DatabaseError as error:
                return "sold out" if "out of stock" in str(error) else str(error)

    with ThreadPoolExecutor(len(shoppers)) as pool:
        return list(pool.map(buy, shoppers))


def test_last_units_are_never_oversold(db, test_database):
    add_shop(db, shoppers=200, articles=1, stock=5)
    db.execute("INSERT INTO cart_items SELECT n, 1, 1 FROM generate_series(1, 200) n")
    results = buy_all_at_once(test_database, range(1, 201))
    assert (results.count("bought"), results.count("sold out")) == (5, 195)
    assert db.execute("SELECT stock_on_hand FROM articles").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 5


def test_opposite_carts_do_not_deadlock(db, test_database):
    add_shop(db, shoppers=60, articles=8, stock=60)
    db.execute("INSERT INTO cart_items SELECT u, a, 1 FROM generate_series(1, 60) u, generate_series(1, 8) a ORDER BY random()")
    assert buy_all_at_once(test_database, range(1, 61)) == ["bought"] * 60


def test_failed_order_changes_nothing(db):
    add_shop(db)
    db.execute("UPDATE articles SET stock_on_hand = 0 WHERE article_id = 2")
    db.execute("INSERT INTO cart_items VALUES (1, 1, 1), (1, 2, 1)")
    with pytest.raises(psycopg.DatabaseError, match="article 2 is out of stock"):
        db.execute("SELECT place_order(1)")
    assert db.execute("SELECT stock_on_hand FROM articles WHERE article_id = 1").fetchone()[0] == 10
    assert db.execute("SELECT count(*) FROM cart_items").fetchone()[0] == 2
    assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0


def test_order_keeps_the_price_paid(db):
    add_shop(db)
    db.execute("INSERT INTO cart_items VALUES (1, 1, 2)")
    db.execute("SELECT place_order(1)")
    db.execute("UPDATE articles SET current_price = 0.09 WHERE article_id = 1")
    assert float(db.execute("SELECT unit_price FROM order_items").fetchone()[0]) == 0.05


def test_price_history_records_real_changes_only(db):
    add_shop(db, articles=1)
    count = lambda: db.execute("SELECT count(*) FROM price_history").fetchone()[0]
    assert count() == 1
    db.execute("UPDATE articles SET current_price = 0.09")
    db.execute("UPDATE articles SET current_price = 0.09")
    db.execute("UPDATE articles SET stock_on_hand = 3")
    assert count() == 2


def test_shoppers_see_only_their_own_rows(db, test_database):
    add_shop(db)
    db.execute("INSERT INTO cart_items VALUES (1, 1, 1), (2, 2, 1)")
    db.execute("SELECT place_order(1), place_order(2)")
    db.execute("INSERT INTO conversations (user_id) VALUES (1), (2)")
    db.execute("INSERT INTO messages (conversation_id, sender, body) VALUES (1, 'shopper', 'a'), (2, 'shopper', 'b')")
    with as_role(test_database, "shop_app", 1) as shopper:
        for table in ("orders", "order_items", "conversations", "messages"):
            assert shopper.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 1, table
        with pytest.raises(errors.InsufficientPrivilege):
            shopper.execute("INSERT INTO messages (conversation_id, sender, body) VALUES (2, 'shopper', 'x')")
        with pytest.raises(errors.InsufficientPrivilege):
            shopper.execute("INSERT INTO orders (user_id) VALUES (2)")


def test_assistant_can_only_read_the_catalogue(db, test_database):
    add_shop(db)
    with as_role(test_database, "assistant_ro") as assistant:
        assert assistant.execute("SELECT count(*) FROM articles").fetchone()[0] == 3
        for command in ("SELECT * FROM users", "SELECT * FROM orders", "SELECT * FROM messages",
                        "SELECT * FROM cart_items", "UPDATE articles SET current_price = 1",
                        "DELETE FROM articles", "SELECT place_order(1)"):
            with pytest.raises(errors.InsufficientPrivilege):
                assistant.execute(command)


def test_feedback_needs_a_shown_item(db):
    add_shop(db)
    db.execute("INSERT INTO model_versions (stage, name, is_active) VALUES ('ranking', 'r1', true)")
    db.execute("INSERT INTO recommendation_requests (user_id, model_version_id) VALUES (1, 1)")
    db.execute("INSERT INTO recommendation_items VALUES (1, 1, 1, 0.9, 'trending', NULL)")
    add = "INSERT INTO feedback_events (request_id, article_id, event_type) VALUES (1, %s, 'click')"
    db.execute(add, (1,))
    with pytest.raises(errors.ForeignKeyViolation):
        db.execute(add, (2,))
    with pytest.raises(errors.UniqueViolation):
        db.execute("INSERT INTO model_versions (stage, name, is_active) VALUES ('ranking', 'r2', true)")


def test_setup_refuses_to_erase_by_accident(db):
    with pytest.raises(SystemExit, match="--reset"):
        create_schema(db)


def test_load_from_raw_files_to_database(db, raw_dir, tmp_path):
    db.autocommit = False
    report = prepare(raw_dir, tmp_path / "out")
    counts = load(db, tmp_path / "out")
    assert counts["orders"] == report.orders == 4
    assert counts["order_items"] == report.order_items
    found = summary(db)
    assert found["Units bought"] == report.units == 6
    assert found["Test-week customers"] == 1
    assert db.execute("SELECT description FROM articles WHERE article_id = 100003001").fetchone()[0] == ""
    assert db.execute("SELECT count(*) FROM users WHERE birth_year IS NULL").fetchone()[0] == 1
    # New rows continue after the loaded ids.
    new = db.execute("INSERT INTO orders (user_id) VALUES (1) RETURNING order_id").fetchone()[0]
    assert new == 5
    db.commit()
    with pytest.raises(SystemExit, match="already has data"):
        load(db, tmp_path / "out")
