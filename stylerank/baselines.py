"""The two simple recommenders that every later model has to beat.

A recommender takes the history, the customers to serve and a list length k. It returns one row of article ids per
customer, best first, with -1 in any place it could not fill.
"""
from dataclasses import dataclass

import numpy as np

from .history import History

EMPTY = -1


def popular_articles(history: History, days: int, k: int) -> list[int]:
    """The best sellers among all customers over the last `days` days."""
    rows = history.db.execute(
        """SELECT article_id FROM sales WHERE day >= $today::DATE - $days::INTEGER
           GROUP BY article_id ORDER BY sum(units) DESC, article_id LIMIT $k""",
        {"today": history.today, "days": days, "k": k}).fetchall()
    return [row[0] for row in rows]


@dataclass(frozen=True)
class Popular:
    """Everyone gets the same list."""
    days: int = 7

    @property
    def name(self) -> str:
        return f"popular-{self.days}d"

    @property
    def settings(self) -> dict:
        return {"method": "popular", "popular_days": self.days}

    def recommend(self, history: History, users: np.ndarray, k: int) -> np.ndarray:
        top = popular_articles(history, self.days, k)
        return np.tile(np.array(top + [EMPTY] * (k - len(top)), dtype=np.int64), (len(users), 1))


@dataclass(frozen=True)
class BuyAgain:
    """What the customer bought lately, newest first, topped up with popular articles."""
    own_days: int = 30
    popular_days: int = 7

    @property
    def name(self) -> str:
        return f"buy-again-{self.own_days}d"

    @property
    def settings(self) -> dict:
        return {"method": "buy-again", "own_days": self.own_days, "popular_days": self.popular_days}

    def recommend(self, history: History, users: np.ndarray, k: int) -> np.ndarray:
        # Up to k popular articles can repeat a customer's own, so fetch twice as many.
        top = np.array(popular_articles(history, self.popular_days, 2 * k), dtype=np.int64)
        history.db.register("asked", {"user_id": np.asarray(users, dtype=np.int64),
                                      "row": np.arange(len(users), dtype=np.int64)})
        history.db.register("top", {"article_id": top, "place": np.arange(len(top), dtype=np.int64)})
        found = history.db.execute(
            """WITH own AS (
                   SELECT a.row, p.article_id,
                          row_number() OVER (PARTITION BY a.row
                              ORDER BY max(p.day) DESC, sum(p.quantity) DESC, p.article_id) AS place
                   FROM asked a JOIN purchases p USING (user_id)
                   WHERE p.day >= $today::DATE - $days::INTEGER
                   GROUP BY a.row, p.article_id),
               fill AS (
                   SELECT a.row, t.article_id, t.place FROM asked a CROSS JOIN top t
                   ANTI JOIN own ON own.row = a.row AND own.article_id = t.article_id),
               both_lists AS (SELECT row, article_id, 0 AS part, place FROM own
                              UNION ALL SELECT row, article_id, 1, place FROM fill)
               SELECT row, row_number() OVER (PARTITION BY row ORDER BY part, place) - 1 AS slot, article_id
               FROM both_lists QUALIFY slot < $k""",
            {"today": history.today, "days": self.own_days, "k": k}).fetchnumpy()
        history.db.unregister("asked")
        history.db.unregister("top")
        picks = np.full((len(users), k), EMPTY, dtype=np.int64)
        picks[found["row"], found["slot"]] = found["article_id"]
        return picks


# The strongest of these on real data. The ranking model is measured against it.
BEST_BASELINE = "buy-again-90d"
BASELINES = (Popular(7), BuyAgain(14), BuyAgain(30), BuyAgain(90))
