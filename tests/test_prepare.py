import csv

import pytest

from stylerank.prepare import prepare


def rows(folder, name):
    with (folder / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_counts_and_orders(raw_dir, tmp_path):
    out = tmp_path / "out"
    report = prepare(raw_dir, out)
    assert report.customers == 2            # ccc never bought anything
    assert report.orders == 4               # aaa online, aaa store, bbb on two days
    assert report.units == 6
    assert report.test_week_customers == 1
    bought_twice = [r for r in rows(out, "order_items.csv") if r["quantity"] == "2"]
    assert [r["article_id"] for r in bought_twice] == ["100001001"]
    assert sorted(r["channel"] for r in rows(out, "orders.csv")) == ["online", "online", "online", "store"]


def test_missing_age_stays_unknown(raw_dir, tmp_path):
    prepare(raw_dir, tmp_path / "out")
    assert sorted(r["birth_year"] for r in rows(tmp_path / "out", "users.csv")) == ["", "1990"]


def test_articles(raw_dir, tmp_path):
    out = tmp_path / "out"
    report = prepare(raw_dir, out)
    articles = {r["article_id"]: r for r in rows(out, "articles.csv")}
    assert float(articles["100001001"]["current_price"]) == pytest.approx(0.04)       # the latest price
    assert float(articles["100002001"]["current_price"]) == pytest.approx(0.0000169)  # tiny but not zero
    assert float(articles["100003001"]["current_price"]) > 0                          # never sold
    assert report.articles_never_sold == 3
    assert articles["100001001"]["image_path"] == "images/010/0100001001.jpg"          # leading zero kept
    assert articles["100002001"]["description"] == 'Said "smart", with commas'


def test_conflicting_names_are_settled(raw_dir, tmp_path):
    out = tmp_path / "out"
    report = prepare(raw_dir, out)
    names = {r["product_id"]: r["name"] for r in rows(out, "products.csv")}
    assert names["100001"] == "Dress A"
    assert report.products_with_mixed_details == 1
    assert [r["name"] for r in rows(out, "colours.csv")] == ["Black", "White (10)", "White (11)"]


def test_same_seed_same_sample(raw_dir, tmp_path):
    prepare(raw_dir, tmp_path / "a", customers=1, seed=3)
    prepare(raw_dir, tmp_path / "b", customers=1, seed=3)
    for name in ("users.csv", "orders.csv", "articles.csv"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    assert len(rows(tmp_path / "a", "users.csv")) == 1


def test_popularity_counts_every_customer(raw_dir, tmp_path):
    import duckdb
    prepare(raw_dir, tmp_path / "out", customers=1)
    path = (tmp_path / "out" / "daily_sales.parquet").as_posix()
    assert duckdb.connect().execute(f"SELECT sum(units) FROM '{path}'").fetchone()[0] == 6


def test_missing_files_are_named(tmp_path):
    with pytest.raises(FileNotFoundError, match="articles.csv, customers.csv, transactions_train.csv"):
        prepare(tmp_path, tmp_path / "out")


def test_unknown_article_is_refused(raw_dir, tmp_path):
    with (raw_dir / "transactions_train.csv").open("a") as file:
        file.write("2020-09-02,aaa,0999999001,0.05,2\n")
    with pytest.raises(ValueError, match="1 purchased articles"):
        prepare(raw_dir, tmp_path / "out")
