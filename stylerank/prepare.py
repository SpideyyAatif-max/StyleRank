"""Turn the three H&M CSV files into clean files that match the database tables.

DuckDB reads the 31.8 million purchases straight from disk, so they never have to fit in memory.
"""
import json
from dataclasses import dataclass
from pathlib import Path

import duckdb

from . import config
from .demo_data import MARKER

RAW_FILES = ("articles.csv", "customers.csv", "transactions_train.csv")


@dataclass
class Report:
    customers: int
    orders: int
    order_items: int
    units: int
    articles: int
    products: int
    products_with_mixed_details: int
    articles_never_sold: int
    test_week_customers: int


def _quoted(path: Path) -> str:
    return "'" + path.as_posix().replace("'", "''") + "'"


def prepare(raw_dir: Path, out_dir: Path, customers: int = 100_000, seed: int = 42) -> Report:
    raw_dir, out_dir = Path(raw_dir), Path(out_dir)
    missing = [name for name in RAW_FILES if not (raw_dir / name).exists()]
    if missing:
        raise FileNotFoundError(f"Missing in {raw_dir}: {', '.join(missing)}")
    if customers < 1:
        raise ValueError("customers must be at least 1")
    out_dir.mkdir(parents=True, exist_ok=True)
    # Removed first and written last, so a run that stops halfway is never mistaken for a finished one.
    (out_dir / "info.json").unlink(missing_ok=True)

    db = duckdb.connect()

    def save(query: str, name: str) -> None:
        db.execute(f"COPY ({query}) TO {_quoted(out_dir / name)} (HEADER, DELIMITER ',')")

    def count(query: str) -> int:
        return db.execute(query).fetchone()[0]

    db.execute(f"""
        CREATE VIEW purchases AS SELECT * FROM read_csv({_quoted(raw_dir / RAW_FILES[2])},
            header = true, columns = {{'t_dat': 'DATE', 'customer_id': 'VARCHAR',
            'article_id': 'BIGINT', 'price': 'DOUBLE', 'sales_channel_id': 'INTEGER'}})""")
    db.execute(f"""
        CREATE TABLE raw_articles AS
        SELECT * FROM read_csv({_quoted(raw_dir / RAW_FILES[0])}, header = true, all_varchar = true)""")
    db.execute(f"""
        CREATE TABLE raw_customers AS SELECT customer_id, TRY_CAST(age AS DOUBLE)::INT AS age
        FROM read_csv({_quoted(raw_dir / RAW_FILES[1])}, header = true, all_varchar = true)""")

    # Sales by ALL customers, not only the sample. Popularity baselines and past prices need these.
    daily = _quoted(out_dir / "daily_sales.parquet")
    db.execute(f"""
        COPY (SELECT article_id, t_dat AS day, count(*) AS units, avg(price) AS avg_price
              FROM purchases GROUP BY ALL ORDER BY day, article_id) TO {daily} (FORMAT parquet)""")
    unknown = count(f"""SELECT count(DISTINCT article_id) FROM {daily}
        WHERE article_id NOT IN (SELECT article_id::BIGINT FROM raw_articles)""")
    if unknown:
        raise ValueError(f"{unknown} purchased articles are missing from articles.csv")

    # The same sales split by customer age, for trending lists. Only recent weeks are ever used, so only those are kept.
    db.execute(f"""
        COPY (SELECT {config.age_group_sql('c.age')} AS age_group, p.article_id, p.t_dat AS day, count(*) AS units
              FROM purchases p LEFT JOIN raw_customers c USING (customer_id)
              WHERE p.t_dat >= DATE '{config.TUNE_START}' - 84
              GROUP BY ALL ORDER BY day, age_group, article_id)
        TO {_quoted(out_dir / 'recent_sales_by_age.parquet')} (FORMAT parquet)""")

    # Sorting by a seeded hash gives the same random sample on every computer.
    db.execute(f"""
        CREATE TABLE sample AS
        SELECT customer_id, row_number() OVER (ORDER BY key, customer_id) AS user_id
        FROM (SELECT DISTINCT customer_id, md5(customer_id || '{int(seed)}') AS key FROM purchases)
        ORDER BY key, customer_id LIMIT {int(customers)}""")
    save("""SELECT s.user_id, 'customer' || s.user_id || '@example.invalid' AS email,
                   '!' AS password_hash, 'shopper' AS role, 2020 - c.age AS birth_year, true AS personalise
            FROM sample s LEFT JOIN raw_customers c USING (customer_id) ORDER BY user_id""", "users.csv")

    db.execute("""
        CREATE TABLE sampled AS
        SELECT s.user_id, p.t_dat, CASE p.sales_channel_id WHEN 1 THEN 'store' ELSE 'online' END AS channel,
               p.article_id, p.price
        FROM purchases p JOIN sample s USING (customer_id)""")

    # H&M has no order numbers. One customer, one day and one channel counts as one order.
    db.execute("""
        CREATE TABLE orders AS
        SELECT row_number() OVER (ORDER BY t_dat, user_id, channel) AS order_id, user_id, t_dat, channel
        FROM (SELECT DISTINCT user_id, t_dat, channel FROM sampled)""")
    # Noon UTC keeps the calendar date the same in almost every time zone.
    save("""SELECT order_id, user_id, 'completed' AS status, channel,
                   strftime(t_dat, '%Y-%m-%d') || ' 12:00:00+00' AS placed_at
            FROM orders ORDER BY order_id""", "orders.csv")
    # Repeated rows mean several units of one article.
    save("""SELECT order_id, article_id, count(*) AS quantity,
                   greatest(round(avg(price), 8), 0.00000001)::DECIMAL(12,8) AS unit_price
            FROM sampled JOIN orders USING (user_id, t_dat, channel)
            GROUP BY order_id, article_id ORDER BY order_id, article_id""", "order_items.csv")

    save("""SELECT department_no::INT AS department_id, min(department_name) AS name, min(section_name) AS section
            FROM raw_articles GROUP BY 1 ORDER BY 1""", "departments.csv")
    save("""SELECT product_type_no::INT AS product_type_id, min(product_type_name) AS name,
                   min(product_group_name) AS type_group
            FROM raw_articles GROUP BY 1 ORDER BY 1""", "product_types.csv")
    save("""SELECT colour_id, CASE WHEN count(*) OVER (PARTITION BY name) > 1
                                   THEN name || ' (' || colour_id || ')' ELSE name END AS name
            FROM (SELECT colour_group_code::INT AS colour_id, min(colour_group_name) AS name
                  FROM raw_articles GROUP BY 1) ORDER BY 1""", "colours.csv")

    # Some product codes carry different names or departments per colour. Keep the most common set.
    db.execute("""
        CREATE TABLE product_options AS
        SELECT product_code::BIGINT AS product_id, prod_name AS name, product_type_no::INT AS product_type_id,
               department_no::INT AS department_id, count(*) AS uses
        FROM raw_articles GROUP BY ALL""")
    save("""SELECT product_id, name, product_type_id, department_id FROM product_options
            QUALIFY row_number() OVER (PARTITION BY product_id
                ORDER BY uses DESC, name, product_type_id, department_id) = 1
            ORDER BY product_id""", "products.csv")

    # Price: the last one seen. Never sold: the middle price of its product type.
    # Stock is made up, because H&M gives none: 5% sold out, the rest 1 to 200 units.
    db.execute(f"""
        CREATE TABLE priced AS
        SELECT r.*, last.price AS last_price FROM raw_articles r
        LEFT JOIN (SELECT article_id, arg_max(avg_price, day) AS price FROM {daily} GROUP BY 1) last
          ON last.article_id = r.article_id::BIGINT""")
    save(f"""
        SELECT article_id::BIGINT AS article_id, product_code::BIGINT AS product_id,
               colour_group_code::INT AS colour_id, graphical_appearance_name AS pattern,
               coalesce(detail_desc, '') AS description,
               'images/' || left(article_id, 3) || '/' || article_id || '.jpg' AS image_path,
               greatest(round(coalesce(last_price,
                   median(last_price) OVER (PARTITION BY product_type_no),
                   median(last_price) OVER ()), 8), 0.00000001)::DECIMAL(12,8) AS current_price,
               CASE WHEN md5_number_lower('sold-out{int(seed)}' || article_id) % 100 < 5 THEN 0
                    ELSE 1 + md5_number_lower('stock{int(seed)}' || article_id) % 200 END AS stock_on_hand
        FROM priced ORDER BY 1""", "articles.csv")

    report = Report(
        customers=count("SELECT count(*) FROM sample"),
        orders=count("SELECT count(*) FROM orders"),
        order_items=count("SELECT count(*) FROM (SELECT DISTINCT user_id, t_dat, channel, article_id FROM sampled)"),
        units=count("SELECT count(*) FROM sampled"),
        articles=count("SELECT count(*) FROM raw_articles"),
        products=count("SELECT count(DISTINCT product_id) FROM product_options"),
        products_with_mixed_details=count("""SELECT count(*) FROM
            (SELECT product_id FROM product_options GROUP BY 1 HAVING count(*) > 1)"""),
        articles_never_sold=count("SELECT count(*) FROM priced WHERE last_price IS NULL"),
        test_week_customers=count("""SELECT count(DISTINCT user_id) FROM sampled
            WHERE t_dat BETWEEN DATE '2020-09-16' AND DATE '2020-09-22'"""),
    )
    db.close()
    info = {"made_up": (raw_dir / MARKER).exists(), "customers": report.customers, "seed": seed}
    (out_dir / "info.json").write_text(json.dumps(info), encoding="utf-8")
    return report
