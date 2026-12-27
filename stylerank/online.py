"""Run the shop on the internet, with the invented catalogue. The Docker image uses only these two steps.

  build_public   while the image is built: write the catalogue, prepare it and train the ranking model
  start_public   when the container starts: fill an empty database once, then keep it tidy
"""
import logging
import time
from threading import Thread

from . import config
from .database import connect, create_api_account, create_schema, has_tables, load, refresh_views

log = logging.getLogger("stylerank")
DEMO_EMAIL = "@demo.invalid"  # a reserved ending, so these can never be somebody's address
KEEP_DEMO_DAYS = 2


def public_data() -> None:
    from .open_catalogue import write_open_catalogue
    from .prepare import prepare
    raw = config.ROOT / "data" / "open"
    write_open_catalogue(raw)
    prepare(raw, config.PROCESSED_DIR)


def build_public() -> None:
    from .evaluation import WEEKS
    from .ranking import train
    public_data()
    train(config.PROCESSED_DIR, WEEKS["tuning"][0]).save(config.MODEL_DIR)


def start_public() -> None:
    """Safe to run at every start, and by two containers at once."""
    from .embeddings import SharedWords, VectorStore, article_texts, embed_texts, save_vectors
    from .evaluation import activate
    from .history import data_info
    from .ranking import Ranker
    if not data_info(config.PROCESSED_DIR).made_up:
        raise SystemExit("This image holds data that may not be published. Only the invented catalogue can go online.")
    with connect() as conn:
        conn.execute("SELECT pg_advisory_lock(7015)")
        conn.commit()
        if has_tables(conn) and conn.execute("SELECT EXISTS (SELECT 1 FROM model_versions WHERE stage = 'ranking' AND is_active)").fetchone()[0]:
            create_api_account(conn)
            conn.commit()
            log.info("The database is ready.")
            return
        print("First start: filling the database. This takes a minute or two.", flush=True)
        create_schema(conn, reset=has_tables(conn))
        load(conn, config.PROCESSED_DIR)
        texts, store = article_texts(conn), VectorStore(config.VECTOR_DIR, SharedWords.name)
        conn.commit()
        embed_texts(SharedWords(), list(texts.values()), store, say=lambda *_: None)
        save_vectors(conn, SharedWords.name, texts, store)
        ranker = Ranker.load(config.MODEL_DIR)
        activate(conn, "ranking", "popular-7d", {"method": "popular", "days": 7}, None)
        # Last, because this row tells the next start that everything before it worked.
        activate(conn, "ranking", ranker.name, ranker.settings, ranker.trained_through)
        print("The database is filled.", flush=True)


def tidy_if_needed() -> int:
    """For hosts that call an address once a day. Anybody may call it: with nothing old to forget, it only looks."""
    with connect() as conn:
        old = conn.execute("SELECT EXISTS (SELECT 1 FROM users WHERE email LIKE %s AND created_at < now() - make_interval(days => %s))",
                           (f"%{DEMO_EMAIL}", KEEP_DEMO_DAYS)).fetchone()[0]
        conn.commit()
        return tidy(conn) if old else 0


def tidy(conn) -> int:
    """Forget old demo accounts with everything they did, and bring price bands and search up to date."""
    with conn.transaction():
        old = [r[0] for r in conn.execute("SELECT user_id FROM users WHERE email LIKE %s AND created_at < now() - make_interval(days => %s)",
                                          (f"%{DEMO_EMAIL}", KEEP_DEMO_DAYS)).fetchall()]
        conn.execute("DELETE FROM orders WHERE user_id = ANY (%s)", (old,))
        conn.execute("DELETE FROM users WHERE user_id = ANY (%s)", (old,))
        refresh_views(conn, trending=False)
    conn.commit()
    return len(old)


def tidy_every_day() -> None:
    def work():
        while True:
            try:
                with connect() as conn:
                    log.info("Removed %s old demo accounts", tidy(conn))
            except (Exception, SystemExit):
                log.exception("The daily tidying did not work. It tries again tomorrow.")
            time.sleep(24 * 3600)
    Thread(target=work, daemon=True).start()
