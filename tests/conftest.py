import csv

import psycopg
import pytest

from stylerank import config
from stylerank.database import create_schema
from stylerank.demo_data import ARTICLE_COLUMNS

TEST_DB = "stylerank_test"


@pytest.fixture(scope="session")
def test_database():
    """A separate database, so the tests never touch the real one."""
    settings = config.db_settings()
    with psycopg.connect(**settings, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {TEST_DB}")
    yield {**settings, "dbname": TEST_DB}
    with psycopg.connect(**settings, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")


@pytest.fixture
def db(test_database):
    """Fresh, empty tables for every test."""
    with psycopg.connect(**test_database, options="-c timezone=UTC") as conn:
        create_schema(conn, reset=True)
        conn.autocommit = True
        yield conn


@pytest.fixture
def raw_dir(tmp_path):
    """Tiny hand-written H&M files that include the awkward cases found in real data."""
    folder = tmp_path / "raw"
    folder.mkdir()

    def article(article_id, name="Dress A", kind=265, colour=(9, "Black"), text="A dress"):
        row = dict.fromkeys(ARTICLE_COLUMNS, "1")
        row.update(article_id=article_id, product_code=article_id[:7], prod_name=name, product_type_no=kind,
                   product_type_name="Dress", colour_group_code=colour[0], colour_group_name=colour[1],
                   detail_desc=text)
        return row

    rows = [
        article("0100001001"),
        article("0100001002", colour=(10, "White")),
        article("0100001003", name="Dress A old", colour=(11, "White")),  # other name, repeated colour name
        article("0100002001", name="Dress B", text='Said "smart", with commas'),
        article("0100003001", name="Never sold", text=""),
    ]
    with (folder / "articles.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ARTICLE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    (folder / "customers.csv").write_text(
        "customer_id,FN,Active,club_member_status,fashion_news_frequency,age,postal_code\n"
        "aaa,,,ACTIVE,NONE,30,x\nbbb,1.0,1.0,ACTIVE,NONE,,x\nccc,,,ACTIVE,NONE,50,x\n")
    (folder / "transactions_train.csv").write_text(
        "t_dat,customer_id,article_id,price,sales_channel_id\n"
        "2020-09-01,aaa,0100001001,0.05,2\n"
        "2020-09-01,aaa,0100001001,0.05,2\n"        # same row twice: two units
        "2020-09-01,aaa,0100002001,0.02,2\n"
        "2020-09-01,aaa,0100002001,0.02,1\n"        # same day in a store: a second order
        "2020-09-16,bbb,0100001001,0.04,2\n"        # test week, later price
        "2020-09-08,bbb,0100002001,0.0000169,2\n")  # extremely small price
    return folder
