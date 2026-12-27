import numpy as np
import pytest

from stylerank import __main__ as commands
from stylerank import config
from stylerank.embeddings import SIZE, FashionSigLIP, SharedWords, VectorStore, article_texts, embed_texts, find
from tests.test_api import demo_files, in_stock, shop  # noqa: F401  (fixtures)


def quiet(*_):
    pass


def test_shared_words_vectors():
    black, same, other, empty = SharedWords().encode(["Black dress", "dress, BLACK!", "wool jumper", "?!"])
    assert black @ same == pytest.approx(1) and abs(black @ other) < 0.01
    assert np.linalg.norm([black, other, empty], axis=1) == pytest.approx([1, 1, 1])


def test_a_stopped_run_continues(tmp_path):
    class Counting(SharedWords):
        batch, seen = 2, []

        def encode(self, texts):
            self.seen += texts
            if "stop" in texts:
                raise KeyboardInterrupt
            return super().encode(texts)

    model = Counting()
    with pytest.raises(KeyboardInterrupt):
        embed_texts(model, ["a", "b", "stop"], VectorStore(tmp_path, model.name), quiet, part_size=2)
    model.seen.clear()
    store = VectorStore(tmp_path, model.name)
    embed_texts(model, ["a", "b", "c", "c"], store, quiet, part_size=2)
    assert model.seen == ["c"]
    assert store.known[store.key("a")] == pytest.approx(SharedWords().encode(["a"])[0], abs=1e-3)


def test_wrong_vector_size_is_refused(tmp_path):
    class Wrong(SharedWords):
        def encode(self, texts):
            return np.zeros((len(texts), 512))

    with pytest.raises(SystemExit, match="expects 768"):
        embed_texts(Wrong(), ["a"], VectorStore(tmp_path, "wrong"), quiet)


def test_fashion_model_code_path(monkeypatch):
    """The real model's structure with random weights, because the trained ones are a large download."""
    torch, open_clip = pytest.importorskip("torch"), pytest.importorskip("open_clip")

    def untrained(_):
        return (open_clip.create_model("ViT-B-16-SigLIP", pretrained=None),
                lambda texts: torch.tensor([[len(t)] * 64 for t in texts]))

    monkeypatch.setattr(FashionSigLIP, "_load", staticmethod(untrained))
    vectors = FashionSigLIP().encode(["one", "three"])
    assert vectors.shape == (2, SIZE) and vectors.dtype == np.float32
    assert np.linalg.norm(vectors, axis=1) == pytest.approx([1, 1], abs=1e-5)


@pytest.fixture
def embedded(shop, db, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "VECTOR_DIR", tmp_path / "vectors")
    db.autocommit = False
    commands.embed(db, quick=True)
    db.autocommit = True
    return shop


def test_every_article_gets_a_vector_and_repeating_is_safe(embedded, db):
    count = lambda: db.execute("SELECT count(*), count(DISTINCT article_id) FROM article_embeddings").fetchone()
    articles = db.execute("SELECT count(*) FROM articles").fetchone()[0]
    assert count() == (articles, articles)
    db.autocommit = False
    commands.embed(db, quick=True)
    db.autocommit = True
    assert count() == (articles, articles)
    assert db.execute("SELECT count(*) FROM pg_indexes WHERE indexname = 'embeddings_text_hnsw_idx'").fetchone()[0] == 1


def test_search_by_meaning_returns_the_closest(embedded, db):
    texts = article_texts(db)
    stocked = {row[0] for row in db.execute("SELECT article_id FROM articles WHERE stock_on_hand > 0").fetchall()}
    model = SharedWords()
    question = model.encode(["black linen dress"])[0]
    exact = sorted((-float(question @ vector) for vector in model.encode([texts[a] for a in stocked])))
    found = find(db, question, limit=10)
    assert [-row[4] for row in found] == pytest.approx(exact[:10], abs=0.01)
    assert {row[0] for row in found} <= stocked


def test_similar_articles_match_an_exact_calculation(embedded, db):
    rows = db.execute("SELECT article_id, product_id, stock_on_hand > 0 FROM articles").fetchall()
    product, stocked = {a: p for a, p, _ in rows}, {a for a, _, ok in rows if ok}
    texts = article_texts(db)
    vectors = dict(zip(texts, SharedWords().encode(list(texts.values()))))
    for article in in_stock(embedded, 5):
        closeness = {}  # the best colour of every other product
        for other in stocked:
            if product[other] != product[article]:
                value = float(vectors[article] @ vectors[other])
                closeness[product[other]] = max(value, closeness.get(product[other], -1))
        similar = [a["article_id"] for a in embedded.get(f"/api/articles/{article}/similar").json()]
        assert set(similar) <= stocked and len({product[a] for a in similar}) == 6
        got = [float(vectors[article] @ vectors[a]) for a in similar]
        assert got == pytest.approx(sorted(closeness.values(), reverse=True)[:6], abs=0.002)


def test_similar_is_empty_before_embedding(shop):  # noqa: F811
    assert shop.get(f"/api/articles/{in_stock(shop)[0]}/similar").json() == []
    assert shop.get("/api/articles/999999999/similar").json() == []
