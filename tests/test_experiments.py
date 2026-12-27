import pytest

from stylerank import experiments
from stylerank.database import load
from stylerank.embeddings import SharedWords, VectorStore, article_texts, embed_texts, save_vectors
from tests.test_api import demo_files  # noqa: F401  (a fixture)


@pytest.fixture
def full_shop(db, demo_files, tmp_path):  # noqa: F811
    db.autocommit = False
    load(db, demo_files)
    texts, store = article_texts(db), VectorStore(tmp_path / "vectors", SharedWords.name)
    embed_texts(SharedWords(), list(texts.values()), store, say=lambda *_: None)
    save_vectors(db, SharedWords.name, texts, store)
    db.commit()
    db.autocommit = True
    db.prepare_threshold = None
    return db


def test_each_way_uses_the_plan_it_claims(full_shop):
    search = experiments.vector_search(full_shop, 5)
    assert [row.notes["Used the vector index"] for row in search.rows] == ["no", "yes", "yes", "yes"]
    filtered = experiments.filtered_vector_search(full_shop, 5)
    assert [row.notes["Used the vector index"] for row in filtered.rows][:4] == ["no", "yes", "yes", "yes"]
    assert filtered.rows[0].notes["True top 50 kept"] == "100.0%"
    history = experiments.purchase_history(full_shop, 5)
    assert "orders_user_time_idx" not in history.rows[0].plan and full_shop.execute("SELECT to_regclass('orders_user_time_idx')").fetchone()[0]
    # Nothing is left behind for whatever comes next.
    for setting in ("enable_sort", "jit"):
        assert full_shop.execute(f"SHOW {setting}").fetchone()[0] == "on"


def test_settings_cannot_leak(full_shop):
    full_shop.autocommit = False
    with pytest.raises(RuntimeError, match="leak"):
        experiments.trending(full_shop, 1)


def test_plans_hide_shop_data():
    plan = experiments._tidy("Order By: (embedding <=> '[0.1,-2e-05]'::vector) Filter: (user_id = '123'::bigint)")
    assert plan == "Order By: (embedding <=> [query]) Filter: (user_id = [customer])"


def test_kept_counts_equally_near_articles():
    best = [(1, 0.1), (2, 0.2)]
    assert experiments.kept([(1, 0.1), (3, 0.2)], best) == 1.0  # another article at the same distance
    assert experiments.kept([(1, 0.1), (3, 0.3)], best) == 0.5 and experiments.kept([], best) == 0.0


def test_rush_and_its_report(test_database):
    good, carts, careless = experiments.shopper_rush(rounds=2, shoppers=40)
    assert (good.bought, good.refused, good.oversold, good.deadlocks, good.other_errors) == ([5, 5], [35, 35], 0, 0, 0)
    assert (carts.bought, carts.refused, carts.oversold, carts.deadlocks) == ([20, 20], [20, 20], 0, 0)
    assert careless.oversold > 0  # the check has to be able to fail
    text = experiments.report({"Date": "x"}, [experiments.Experiment("T", "Q?", [experiments.Row("w", [1.0, 2.0])])], [good, carts, careless])
    assert "| w | 1.5 ms |" in text and "## 2. Many shoppers at once" in text
