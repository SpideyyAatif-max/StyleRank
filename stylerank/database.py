"""Create the database, fill it, and check what went in."""
import csv
from pathlib import Path

import psycopg
from psycopg import sql

from . import config

# Parents before children, so every foreign key finds its row.
LOAD_ORDER = ("departments", "product_types", "colours", "products", "articles",
              "users", "orders", "order_items")


def connect(**overrides) -> psycopg.Connection:
    settings = {**config.db_settings(), **overrides}
    try:
        return psycopg.connect(**settings, connect_timeout=10, options="-c timezone=UTC")
    except psycopg.OperationalError as error:
        raise SystemExit(f"Cannot reach the database. Is it running (docker compose up -d --wait)?\n{error}")


def has_tables(conn: psycopg.Connection) -> bool:
    return conn.execute("SELECT to_regclass('public.articles') IS NOT NULL").fetchone()[0]


def create_schema(conn: psycopg.Connection, reset: bool = False) -> None:
    """Run every file in database/ as one transaction: all of it works, or none of it stays."""
    if has_tables(conn) and not reset:
        raise SystemExit("The tables already exist. To erase them and start again, add --reset.")
    with conn.transaction():
        if reset:
            conn.execute("DROP SCHEMA public CASCADE")
            conn.execute("CREATE SCHEMA public")
            conn.execute("GRANT USAGE ON SCHEMA public TO PUBLIC")
        for path in sorted(config.SQL_DIR.glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))
        create_api_account(conn)
    conn.commit()


def create_api_account(conn: psycopg.Connection) -> None:
    """The account the API signs in with. NOINHERIT: it has no rights until it picks a role."""
    account = sql.Identifier(config.API_DB_USER)
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (config.API_DB_USER,)).fetchone()
    conn.execute(sql.SQL("{} ROLE {} LOGIN NOINHERIT PASSWORD {}").format(
        sql.SQL("ALTER" if exists else "CREATE"), account, sql.Literal(config.setting("API_DB_PASSWORD"))))
    for role in config.API_ROLES:
        conn.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(role), account))


def refresh_views(conn: psycopg.Connection, trending: bool = True) -> None:
    """
    Bring price bands and search up to date, and trending items if asked.

    Trending means the last week of the loaded data, which ended in 2020. A few orders placed in the shop today would
    otherwise become the whole list, so trending items are only worked out when data is loaded.
    """
    for view in ("article_price_bands", "article_search", *(["trending_articles"] if trending else [])):
        conn.execute(sql.SQL("REFRESH MATERIALIZED VIEW {}").format(sql.Identifier(view)))


def load(conn: psycopg.Connection, processed_dir: Path) -> dict[str, int]:
    """Copy the prepared files into the empty tables and return the row counts."""
    processed_dir = Path(processed_dir)
    missing = [t for t in LOAD_ORDER if not (processed_dir / f"{t}.csv").exists()]
    if missing:
        raise SystemExit("No prepared data found. Run the prepare step first.")
    if not has_tables(conn):
        raise SystemExit("The tables do not exist yet. Run the setup step first.")
    counts = {}
    with conn.transaction():
        for table in LOAD_ORDER:
            name = sql.Identifier(table)
            if conn.execute(sql.SQL("SELECT EXISTS (SELECT 1 FROM {})").format(name)).fetchone()[0]:
                raise SystemExit(f"Table {table} already has data. Run setup --reset, then load again.")
            path = processed_dir / f"{table}.csv"
            with path.open(encoding="utf-8", newline="") as file:
                columns = sql.SQL(", ").join(sql.Identifier(c) for c in next(csv.reader(file)))
            # An empty quoted value stays an empty text. An empty unquoted value means "unknown".
            force = sql.SQL(", FORCE_NOT_NULL (description)") if table == "articles" else sql.SQL("")
            command = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT csv, HEADER{})").format(name, columns, force)
            with path.open("rb") as file, conn.cursor() as cursor, cursor.copy(command) as copy:
                while block := file.read(1 << 20):
                    copy.write(block)
            counts[table] = conn.execute(sql.SQL("SELECT count(*) FROM {}").format(name)).fetchone()[0]
        # The files carried their own ids, so move the counters past them.
        for table, column in (("users", "user_id"), ("orders", "order_id")):
            conn.execute(sql.SQL("SELECT setval(pg_get_serial_sequence({}, {}), max({})) FROM {}").format(
                sql.Literal(table), sql.Literal(column), sql.Identifier(column), sql.Identifier(table)))
        refresh_views(conn)
    conn.commit()
    conn.execute("ANALYZE")
    conn.commit()
    return counts


def summary(conn: psycopg.Connection) -> dict[str, object]:
    one = lambda query, *args: conn.execute(query, args).fetchone()[0]
    buyers = """SELECT count(DISTINCT user_id) FROM orders
                WHERE (placed_at AT TIME ZONE 'UTC')::date BETWEEN %s AND %s"""
    return {
        "Customers": one("SELECT count(*) FROM users"),
        "Articles": one("SELECT count(*) FROM articles"),
        "Articles in stock": one("SELECT count(*) FROM articles WHERE stock_on_hand > 0"),
        "Orders": one("SELECT count(*) FROM orders"),
        "Units bought": one("SELECT coalesce(sum(quantity), 0)::bigint FROM order_items"),
        "First order": one("SELECT min(placed_at)::date FROM orders"),
        "Last order": one("SELECT max(placed_at)::date FROM orders"),
        "Tuning-week customers": one(buyers, config.TUNE_START, config.TUNE_END),
        "Test-week customers": one(buyers, config.TEST_START, config.TEST_END),
    }
