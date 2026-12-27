"""What was known on a given day. Models read the past only through this, so they cannot see the future."""
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb

from . import config


@dataclass(frozen=True)
class DataInfo:
    made_up: bool
    customers: int
    seed: int


def data_info(processed_dir: Path) -> DataInfo:
    path = Path(processed_dir) / "info.json"
    if not path.exists():
        raise SystemExit("No prepared data found. Run the prepare step first.")
    return DataInfo(**json.loads(path.read_text(encoding="utf-8")))


class History:
    """
    DuckDB tables. Everything dated ends the day before `today`:

      sales      article_id, day, units, avg_price            every H&M customer
      age_sales  age_group, article_id, day, units            every H&M customer, recent weeks only
      purchases  user_id, article_id, day, quantity, price    the sampled customers
      people     user_id, age, age_group                      the sampled customers
      articles   article_id, product_id, colour_id, product_type_id, department_id
    """

    def __init__(self, processed_dir: Path, today: date):
        self.today = today
        self.last_day = today - timedelta(days=1)
        self.db = duckdb.connect()
        folder = Path(processed_dir)
        self.db.execute("""CREATE TABLE sales AS SELECT * FROM read_parquet($file) WHERE day < $today""",
                        {"file": str(folder / "daily_sales.parquet"), "today": today})
        by_age = folder / "recent_sales_by_age.parquet"
        if not by_age.exists():
            raise SystemExit("The prepared data is from an older version. Run the prepare step again.")
        self.db.execute("CREATE TABLE age_sales AS SELECT * FROM read_parquet($file) WHERE day < $today",
                        {"file": str(by_age), "today": today})
        # Facts that never change. Today's price and stock are left out on purpose: they are from after the test week.
        self.db.execute("""CREATE TABLE articles AS
            SELECT a.article_id, a.product_id, a.colour_id, p.product_type_id, p.department_id
            FROM read_csv($articles, header = true) a JOIN read_csv($products, header = true) p USING (product_id)""",
                        {"articles": str(folder / "articles.csv"), "products": str(folder / "products.csv")})
        self.db.execute(f"""CREATE TABLE people AS
            SELECT user_id, {today.year} - birth_year AS age, {config.age_group_sql(f"({today.year} - birth_year)")} AS age_group
            FROM read_csv($file, header = true, types = {{'birth_year': 'INTEGER'}})""", {"file": str(folder / "users.csv")})
        self.db.execute("CREATE TABLE purchases AS " + PURCHASES + " WHERE day < $today",
                        {**purchase_files(folder), "today": today})

    def close(self) -> None:
        self.db.close()


PURCHASES = """
    SELECT * FROM (
        SELECT o.user_id, i.article_id, left(o.placed_at, 10)::DATE AS day, i.quantity, i.unit_price AS price
        FROM read_csv($items, header = true, columns = {'order_id': 'BIGINT', 'article_id': 'BIGINT',
                      'quantity': 'INTEGER', 'unit_price': 'DOUBLE'}) i
        JOIN read_csv($orders, header = true, columns = {'order_id': 'BIGINT', 'user_id': 'BIGINT',
                      'status': 'VARCHAR', 'channel': 'VARCHAR', 'placed_at': 'VARCHAR'}) o USING (order_id))
"""


def purchase_files(folder: Path) -> dict[str, str]:
    return {"items": str(Path(folder) / "order_items.csv"), "orders": str(Path(folder) / "orders.csv")}
