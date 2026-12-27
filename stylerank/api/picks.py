"""Personal picks: the ranking model at work in the shop."""
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock, Thread
from typing import Literal

import duckdb
from fastapi import APIRouter, HTTPException, Request
from psycopg import errors
from pydantic import BaseModel

from ..candidates import SOURCES
from ..history import History, data_info
from ..ranking import Ranker
from .access import SignedIn, database
from .catalogue import ARTICLE, ARTICLE_TABLES, ID

log = logging.getLogger("stylerank")
router = APIRouter(prefix="/picks", tags=["picks"])
SHOWN = 12
REASONS = {
    "own": "You bought this before", "colours": "Another colour of something you bought",
    "together": "Often bought with something you own", "taste": "Popular in departments you shop in",
    "age": "Popular with your age group", "popular": "Popular this week",
}


class PickService:
    """
    Holds the sales history in memory and answers for one customer at a time.

    The H&M data ends in September 2020. The shop therefore behaves as if today were the day after its last sale,
    and an order placed in the shop yesterday counts as bought on the last day but one.
    """

    def __init__(self, processed_dir: Path, model_dir: Path):
        self.processed_dir, self.model_dir = Path(processed_dir), Path(model_dir)
        self.ranker: Ranker | None = None
        self._history: History | None = None
        self._lock = Lock()

    def load(self) -> bool:
        if not (self.processed_dir / "info.json").exists():
            return False
        ranker = Ranker.load(self.model_dir)
        if not ranker or ranker.data != data_info(self.processed_dir):
            return False
        last = duckdb.connect().execute("SELECT max(day) FROM read_parquet($file)",
                                        {"file": str(self.processed_dir / "daily_sales.parquet")}).fetchone()[0]
        self._history = History(self.processed_dir, today=last + timedelta(days=1))
        self.ranker = ranker
        return True

    def try_to_load(self) -> None:
        try:
            log.info("Personal picks are %s", "ready" if self.load() else "off: there is no trained model for this data")
        except (Exception, SystemExit):
            log.exception("Personal picks could not start")

    def load_in_background(self) -> None:
        Thread(target=self.try_to_load, daemon=True).start()

    @staticmethod
    def orders_of(db) -> list[tuple]:
        """The signed-in customer's own purchases: article, time, units, price."""
        return [tuple(row.values()) for row in db.execute(
            """SELECT i.article_id, o.placed_at, i.quantity, i.unit_price::float8 AS price
               FROM orders o JOIN order_items i USING (order_id) WHERE o.status <> 'cancelled'""").fetchall()]

    def example_orders(self, least: int = 6, most: int = 25) -> dict:
        """The purchases of a random shopper from the files, by day: article, units, price. Empty until the history is loaded."""
        if not self._history:
            return {}
        rows = self._history.db.cursor().execute("""
            WITH someone AS (SELECT user_id FROM purchases GROUP BY user_id HAVING count(*) >= ? ORDER BY random() LIMIT 1)
            SELECT day, article_id, sum(quantity)::INT, max(price) FROM purchases JOIN someone USING (user_id)
            GROUP BY day, article_id ORDER BY day DESC, article_id LIMIT ?""", [least, most]).fetchall()
        orders = {}
        for day, *line in rows:
            orders.setdefault(datetime.combine(day, datetime.min.time(), timezone.utc), []).append(line)
        return orders

    def _use_orders(self, user_id: int, bought: list[tuple]) -> None:
        """The database knows this customer's newest orders, so its version replaces the one from the files."""
        history, now = self._history, datetime.now(timezone.utc)
        rows = []
        for article_id, when, quantity, price in bought:
            day = when.astimezone(timezone.utc).date()
            if day >= history.today:
                day = history.last_day - timedelta(days=max((now - when).days, 0))
            rows.append((user_id, article_id, day, quantity, price))
        history.db.execute("DELETE FROM purchases WHERE user_id = ?", [user_id])
        if rows:
            history.db.executemany("INSERT INTO purchases (user_id, article_id, day, quantity, price) VALUES (?, ?, ?, ?, ?)", rows)

    def score(self, user_id: int, bought: list[tuple], extra: list[int] = ()) -> dict[int, tuple[float, str | None]]:
        """
        How likely this customer is to buy an article: their own candidates, plus the articles in `extra`.
        Each comes with the source that found it, or None for an extra one.
        """
        with self._lock:
            self._use_orders(user_id, bought)
            articles, scores = self.ranker.score_one(self._history, user_id, extra)
            found = self._history.db.execute(
                f"SELECT article_id, {', '.join(s + '_place' for s in SOURCES)} FROM candidates").fetchall()
        source = {article: next((name for name, place in zip(SOURCES, places) if place is not None), None)
                  for article, *places in found}
        return {article: (score, source[article]) for article, score in zip(articles.tolist(), scores.tolist())}

    def picks(self, user_id: int, bought: list[tuple], k: int = 60) -> list[tuple[int, str]]:
        """Article ids, best first, each with the reason it was considered."""
        scored = self.score(user_id, bought)
        best = sorted(scored, key=lambda article: (-scored[article][0], article))[:k]
        return [(article, REASONS[scored[article][1]]) for article in best]


def _best_sellers(db) -> list[tuple[int, str]]:
    rows = db.execute("SELECT article_id FROM trending_articles ORDER BY trend_rank, article_id LIMIT 60").fetchall()
    return [(row["article_id"], REASONS["popular"]) for row in rows]


@router.get("")
def my_picks(request: Request, user: SignedIn):
    began = time.monotonic()
    service: PickService = request.app.state.picks
    with database(request, "shop_app", user.user_id) as db:
        bought = service.orders_of(db)
    personal = bool(service.ranker and user.personalise and bought)
    ranked = service.picks(user.user_id, bought) if personal else None

    with database(request, "shop_app", user.user_id) as db:
        ranked = ranked or _best_sellers(db)
        ids, reasons = [article for article, _ in ranked], dict(ranked)
        # Shop rules: in stock, not in the cart already, and one colour per product.
        found = db.execute(f"""
            WITH wanted AS (SELECT * FROM unnest(%s::bigint[]) WITH ORDINALITY AS w (article_id, place)),
            one_each AS (
                SELECT DISTINCT ON (a.product_id) w.* FROM wanted w JOIN articles a USING (article_id)
                WHERE a.stock_on_hand > 0 AND a.article_id NOT IN (SELECT article_id FROM cart_items)
                ORDER BY a.product_id, w.place)
            SELECT {ARTICLE} FROM one_each w JOIN {ARTICLE_TABLES} ON a.article_id = w.article_id
            ORDER BY w.place LIMIT %s""", (ids, SHOWN)).fetchall()
        for article in found:
            article["reason"] = reasons[article["article_id"]]
        request_id = record_shown(db, user.user_id, "ranking", service.ranker.name if personal else "popular-7d", found, began)
    return {"request_id": request_id, "personal": personal, "articles": found}


def record_shown(db, user_id: int, stage: str, model: str, shown: list[dict], began: float, message_id: int | None = None,
                 cost_usd: float = 0.0) -> int | None:
    """Remember what was shown, so clicks and orders can be traced back to the model behind them."""
    version = db.execute("SELECT model_version_id FROM model_versions WHERE stage = %s AND name = %s", (stage, model)).fetchone()
    if not version or not shown:
        return None
    request_id = db.execute("""INSERT INTO recommendation_requests (user_id, message_id, model_version_id, latency_ms, cost_usd)
                               VALUES (%s, %s, %s, %s, %s) RETURNING request_id""",
                            (user_id, message_id, version["model_version_id"], int((time.monotonic() - began) * 1000),
                             cost_usd)).fetchone()["request_id"]
    with db.cursor() as cursor:
        cursor.executemany("""INSERT INTO recommendation_items (request_id, position, article_id, score, found_by, reason)
                              VALUES (%s, %s, %s, %s, %s, %s)""",
                           [(request_id, place, a["article_id"], 1 / place, model, a["reason"])
                            for place, a in enumerate(shown, start=1)])
    return request_id


class Event(BaseModel):
    article_id: ID
    event_type: Literal["click", "like", "dislike"]


@router.post("/{request_id}/events", status_code=204)
def record_event(request_id: ID, event: Event, request: Request, user: SignedIn):
    try:
        with database(request, "shop_app", user.user_id) as db:
            db.execute("INSERT INTO feedback_events (request_id, article_id, event_type) VALUES (%s, %s, %s)",
                       (request_id, event.article_id, event.event_type))
    except (errors.ForeignKeyViolation, errors.InsufficientPrivilege):
        raise HTTPException(404, "This article was not shown in these picks.")


def record_purchases(db, article_ids: list[int]) -> None:
    """Credit an order to the newest picks of the past week that showed the same article."""
    db.execute("""INSERT INTO feedback_events (request_id, article_id, event_type)
                  SELECT DISTINCT ON (i.article_id) i.request_id, i.article_id, 'purchase'
                  FROM recommendation_items i JOIN recommendation_requests r USING (request_id)
                  WHERE i.article_id = ANY (%s) AND r.created_at > now() - interval '7 days'
                  ORDER BY i.article_id, r.created_at DESC, r.request_id DESC""", (article_ids,))
