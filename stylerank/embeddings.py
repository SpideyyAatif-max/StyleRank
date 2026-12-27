"""Turn product text into vectors, so articles can be found by meaning and not only by matching words."""
import hashlib
import re
import time
from pathlib import Path

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg import sql

from . import config

SIZE = 768  # must match article_embeddings.embedding in the database


class FashionSigLIP:
    """The trained fashion model. The first use downloads it from Hugging Face."""
    name = "marqo-fashionSigLIP"
    knows_meaning = True
    batch = 64

    def __init__(self):
        try:
            import open_clip
            import torch
        except ImportError:
            raise SystemExit("The model libraries are missing. Run: pip install -r requirements-models.txt")
        self._torch = torch
        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        self._model, self._tokenizer = self._load(open_clip)
        self._model.eval().to(self._device)

    @staticmethod
    def _load(open_clip):
        source = "hf-hub:Marqo/marqo-fashionSigLIP"
        return open_clip.create_model(source), open_clip.get_tokenizer(source)

    def encode(self, texts: list[str]) -> np.ndarray:
        with self._torch.inference_mode():
            vectors = self._model.encode_text(self._tokenizer(texts).to(self._device), normalize=True)
        return vectors.float().cpu().numpy()


class SharedWords:
    """A stand-in that needs no download. It only sees shared words, so 'gown' and 'dress' are unrelated to it."""
    name = "shared-words (test only)"
    knows_meaning = False
    batch = 4096

    def encode(self, texts: list[str]) -> np.ndarray:
        vectors = np.zeros((len(texts), SIZE), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in set(re.findall(r"[a-z0-9]+", text.lower())):
                code = int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big")
                vectors[row, code % SIZE] += 1 if code >> 63 else -1
        lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors[lengths[:, 0] == 0, 0] = 1  # text without any words still needs a direction
        return vectors / np.where(lengths == 0, 1, lengths)


MODELS = {model.name: model for model in (FashionSigLIP, SharedWords)}


def article_texts(conn: psycopg.Connection) -> dict[int, str]:
    """The key facts come first, because the model reads only about the first 64 word pieces."""
    rows = conn.execute("""
        SELECT a.article_id, p.name, t.name, c.name, a.pattern, d.section, a.description
        FROM articles a JOIN products p USING (product_id) JOIN product_types t USING (product_type_id)
        JOIN colours c USING (colour_id) JOIN departments d USING (department_id) ORDER BY a.article_id""").fetchall()
    return {article_id: f"{name}. {colour} {kind.lower()}, {pattern.lower()}, {section}. {description}".strip()
            for article_id, name, kind, colour, pattern, section, description in rows}


class VectorStore:
    """Finished vectors on disk, by text. A stopped run continues, and a database reset costs no recomputing."""

    def __init__(self, folder: Path, model_name: str):
        self.folder = Path(folder) / re.sub(r"[^A-Za-z0-9]+", "-", model_name).strip("-")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.known: dict[str, np.ndarray] = {}
        for path in sorted(self.folder.glob("*.npz")):
            with np.load(path) as part:
                self.known.update(zip(part["keys"].tolist(), part["vectors"]))

    @staticmethod
    def key(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    def add(self, texts: list[str], vectors: np.ndarray) -> None:
        keys = [self.key(text) for text in texts]
        small = vectors.astype(np.float16)
        # Written under another name first, so a power cut cannot leave half a file behind.
        final = self.folder / f"{keys[0]}.npz"
        with (self.folder / "unfinished.tmp").open("wb") as file:
            np.savez(file, keys=np.array(keys), vectors=small)
        (self.folder / "unfinished.tmp").replace(final)
        self.known.update(zip(keys, small))


def embed_texts(model, texts: list[str], store: VectorStore, say=print, part_size: int = 1024) -> None:
    todo = [text for text in dict.fromkeys(texts) if store.key(text) not in store.known]
    if len(todo) < len(set(texts)):
        say(f"{len(set(texts)) - len(todo):,} texts are already done.")
    began = time.monotonic()
    for start in range(0, len(todo), part_size):
        part = todo[start:start + part_size]
        vectors = np.concatenate([model.encode(part[i:i + model.batch]) for i in range(0, len(part), model.batch)])
        if vectors.shape != (len(part), SIZE) or not np.isfinite(vectors).all():
            raise SystemExit(f"{model.name} gave vectors of shape {vectors.shape}, but the database expects {SIZE} numbers each.")
        store.add(part, vectors)
        done = start + len(part)
        left = (time.monotonic() - began) / done * (len(todo) - done) / 60
        say(f"{done:,} of {len(todo):,} texts, about {left:.0f} minutes left")


def save_vectors(conn: psycopg.Connection, model_name: str, texts: dict[int, str], store: VectorStore) -> None:
    """Replace this model's text vectors and make it the live embedding model, all or nothing."""
    register_vector(conn)
    with conn.transaction():
        conn.execute("UPDATE model_versions SET is_active = false WHERE stage = 'embedding' AND is_active")
        version = conn.execute(
            """INSERT INTO model_versions (stage, name, is_active) VALUES ('embedding', %s, true)
               ON CONFLICT (stage, name) DO UPDATE SET is_active = true RETURNING model_version_id""",
            (model_name,)).fetchone()[0]
        # Filling the table first and building the index once is much faster than updating it row by row.
        index = conn.execute("SELECT pg_get_indexdef('embeddings_text_hnsw_idx'::regclass)").fetchone()[0]
        conn.execute("DROP INDEX embeddings_text_hnsw_idx")
        # Only the live model's vectors stay. Older ones would crowd the index and can be reloaded from disk.
        conn.execute("DELETE FROM article_embeddings WHERE source = 'text'")
        with conn.cursor() as cursor, cursor.copy(
                "COPY article_embeddings (article_id, model_version_id, source, embedding) FROM STDIN (FORMAT binary)") as copy:
            copy.set_types(["int8", "int4", "text", "vector"])
            for article_id, text in texts.items():
                copy.write_row((article_id, version, "text", store.known[store.key(text)].astype(np.float32)))
        conn.execute("SET LOCAL maintenance_work_mem = '512MB'")
        conn.execute(index)
    conn.commit()
    conn.execute("ANALYZE article_embeddings")
    conn.commit()


def live_model_name(conn: psycopg.Connection) -> str:
    row = conn.execute("SELECT name FROM model_versions WHERE stage = 'embedding' AND is_active").fetchone()
    if not row:
        raise SystemExit("There are no vectors yet. Run the embed step first.")
    return row[0]


# The nearest articles by meaning. pgvector keeps searching until enough of them pass the filters.
NEAREST = """
    SELECT e.article_id, 1 - (e.embedding <=> %(vector)s::vector) AS similarity
    FROM article_embeddings e JOIN articles a USING (article_id)
    WHERE e.source = 'text' AND a.stock_on_hand > 0
    ORDER BY e.embedding <=> %(vector)s::vector LIMIT %(limit)s
"""


def find(conn: psycopg.Connection, vector: np.ndarray, limit: int = 10) -> list[tuple]:
    register_vector(conn)
    with conn.transaction():
        conn.execute("SET LOCAL hnsw.iterative_scan = strict_order")
        return conn.execute(sql.SQL("""
            SELECT n.article_id, p.name, c.name, d.section, n.similarity FROM ({}) n
            JOIN articles a USING (article_id) JOIN products p USING (product_id)
            JOIN colours c USING (colour_id) JOIN departments d USING (department_id)
            ORDER BY n.similarity DESC""").format(sql.SQL(NEAREST)), {"vector": vector, "limit": limit}).fetchall()
