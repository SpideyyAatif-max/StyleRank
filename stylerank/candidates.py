"""Narrow the catalogue to about 200 articles per customer. The ranking model then orders only those.

An article missing here can never be recommended, so this step is measured by itself: what share of the articles
that customers went on to buy is among their 200?
"""
from dataclasses import asdict, dataclass

import numpy as np

from .baselines import EMPTY, popular_articles
from .history import History

SOURCES = ("own", "colours", "together", "taste", "age", "popular")


@dataclass(frozen=True)
class Candidates:
    """
    Takes each customer's lists in this order, skips repeats, and stops at `size`:
      1. own       what they bought lately, newest first
      2. colours   other colours of what they bought, if still selling this week
      3. together  what other customers bought along with those articles
      4. taste     this week's best sellers in the departments they buy from
      5. age       this week's best sellers in their age group
      6. popular   this week's best sellers overall, which fill the remaining places

    The limits were chosen on real H&M data from 26 August to 8 September 2020, before the tuning week.
    """
    size: int = 200
    own_days: int = 365
    own_limit: int = 10
    colours_limit: int = 20
    together_days: int = 21
    together_limit: int = 10
    taste_limit: int = 100
    taste_half_life: int = 365
    age_limit: int = 30
    popular_days: int = 7

    name = "mixed-200"

    @property
    def settings(self) -> dict:
        return {"method": "candidates", **asdict(self)}

    def build(self, history: History, users: np.ndarray) -> None:
        """Create the table `candidates`: row, article_id, slot, and the article's place in each source (or null)."""
        db = history.db
        values = {"today": history.today, **asdict(self)}
        db.execute("DROP TABLE IF EXISTS candidates")
        db.register("asked_rows", {"user_id": np.asarray(users, dtype=np.int64), "row": np.arange(len(users), dtype=np.int64)})
        db.execute("CREATE OR REPLACE TEMP TABLE asked AS SELECT * FROM asked_rows")
        db.unregister("asked_rows")

        db.execute("""
            CREATE OR REPLACE TEMP TABLE own AS
            SELECT a.row, p.article_id, row_number() OVER (PARTITION BY a.row
                       ORDER BY max(p.day) DESC, sum(p.quantity) DESC, p.article_id) AS place
            FROM asked a JOIN purchases p USING (user_id)
            WHERE p.day >= $today::DATE - $own_days::INTEGER
            GROUP BY a.row, p.article_id
            QUALIFY place <= $own_limit""", _only(values, "today", "own_days", "own_limit"))

        db.execute("""
            CREATE OR REPLACE TEMP TABLE selling AS
            SELECT s.article_id, sum(s.units) AS units, any_value(a.product_id) AS product_id,
                   any_value(a.department_id) AS department_id
            FROM sales s JOIN articles a USING (article_id) WHERE s.day >= $today::DATE - $popular_days::INTEGER
            GROUP BY s.article_id""", _only(values, "today", "popular_days"))
        db.execute("""
            CREATE OR REPLACE TEMP TABLE colours AS
            SELECT row, article_id, row_number() OVER (PARTITION BY row ORDER BY latest DESC, units DESC, article_id) AS place
            FROM (SELECT a.row, s.article_id, max(p.day) AS latest, any_value(s.units) AS units
                  FROM asked a JOIN purchases p USING (user_id) JOIN articles mine ON mine.article_id = p.article_id
                  JOIN selling s ON s.product_id = mine.product_id
                  WHERE p.day >= $today::DATE - $own_days::INTEGER GROUP BY a.row, s.article_id)
            QUALIFY place <= $colours_limit""", _only(values, "today", "own_days", "colours_limit"))
        self._build_taste(db, values)
        self._build_pairs(db, values)
        db.execute("""
            CREATE OR REPLACE TEMP TABLE together AS
            SELECT row, article_id, row_number() OVER (PARTITION BY row ORDER BY strength DESC, article_id) AS place
            FROM (SELECT own.row, pairs.other AS article_id, sum(pairs.strength) AS strength
                  FROM own JOIN pairs USING (article_id) GROUP BY own.row, pairs.other)
            QUALIFY place <= $together_limit""", _only(values, "together_limit"))

        db.execute("""
            CREATE OR REPLACE TEMP TABLE age AS
            SELECT a.row, t.article_id, t.place
            FROM asked a JOIN people USING (user_id) JOIN (
                SELECT age_group, article_id,
                       row_number() OVER (PARTITION BY age_group ORDER BY sum(units) DESC, article_id) AS place
                FROM age_sales WHERE day >= $today::DATE - $popular_days::INTEGER
                GROUP BY age_group, article_id QUALIFY place <= $age_limit) t USING (age_group)""",
                   _only(values, "today", "popular_days", "age_limit"))

        # `size` best sellers always suffice: every place still empty is filled by one the customer does not have yet.
        top = np.array(popular_articles(history, self.popular_days, self.size), dtype=np.int64)
        db.register("top_rows", {"article_id": top, "place": np.arange(1, len(top) + 1, dtype=np.int64)})
        db.execute("CREATE OR REPLACE TEMP TABLE popular AS SELECT row, article_id, place FROM asked CROSS JOIN top_rows")
        db.unregister("top_rows")

        every_source = " UNION ALL ".join(
            f"SELECT row, article_id, {n} AS part, place FROM {source}" for n, source in enumerate(SOURCES))
        places = ", ".join(f"min(place) FILTER (WHERE part = {n}) AS {source}_place" for n, source in enumerate(SOURCES))
        db.execute(f"""
            CREATE TABLE candidates AS
            SELECT row, article_id, {places},
                   row_number() OVER (PARTITION BY row ORDER BY min(part), arg_min(place, part), article_id) AS slot
            FROM ({every_source}) GROUP BY row, article_id QUALIFY slot <= $size""", _only(values, "size"))

    @staticmethod
    def _build_taste(db, values: dict) -> None:
        """Best sellers, scaled by how much more than average this customer buys from the department."""
        db.execute("""
            CREATE OR REPLACE TEMP TABLE taste AS
            WITH bought AS (
                SELECT a.row, mine.department_id,
                       -- Older purchases count for less: half as much after `taste_half_life` days.
                       sum(p.quantity * pow(0.5, ($today::DATE - p.day) / $taste_half_life::DOUBLE)) AS weight
                FROM asked a JOIN purchases p USING (user_id) JOIN articles mine ON mine.article_id = p.article_id
                GROUP BY a.row, mine.department_id),
            shop AS (SELECT department_id, sum(units) / sum(sum(units)) OVER () AS share FROM selling GROUP BY 1),
            top AS (SELECT * FROM selling QUALIFY row_number() OVER (
                        PARTITION BY department_id ORDER BY units DESC, article_id) <= $taste_limit),
            lift AS (
                SELECT row, department_id, weight / sum(weight) OVER (PARTITION BY row) / share AS times_average
                FROM bought JOIN shop USING (department_id))
            SELECT row, article_id, row_number() OVER (
                       PARTITION BY row ORDER BY units * (0.5 + times_average) DESC, article_id) AS place
            FROM lift JOIN top USING (department_id) QUALIFY place <= $taste_limit""",
                   _only(values, "today", "taste_half_life", "taste_limit"))

    @staticmethod
    def _build_pairs(db, values: dict) -> None:
        """Which articles do the same customers buy within a few weeks?"""
        db.execute("""
            CREATE OR REPLACE TEMP TABLE pairs AS
            WITH recent AS (
                -- The 50 newest per customer: one huge buyer would otherwise add millions of pairs.
                SELECT user_id, article_id FROM purchases WHERE day >= $today::DATE - $together_days::INTEGER
                GROUP BY user_id, article_id
                QUALIFY row_number() OVER (PARTITION BY user_id ORDER BY max(day) DESC, article_id) <= 50),
            buyers AS (SELECT article_id, count(*) AS n FROM recent GROUP BY article_id)
            SELECT a.article_id, b.article_id AS other,
                   -- Shared buyers, scaled down for articles that everyone buys anyway.
                   count(*) / sqrt(any_value(na.n) * any_value(nb.n)) AS strength
            FROM recent a JOIN recent b ON a.user_id = b.user_id AND a.article_id <> b.article_id
            JOIN buyers na ON na.article_id = a.article_id JOIN buyers nb ON nb.article_id = b.article_id
            GROUP BY a.article_id, b.article_id
            HAVING count(*) >= 2  -- one shared buyer is chance
            QUALIFY row_number() OVER (PARTITION BY a.article_id ORDER BY strength DESC, b.article_id) <= 30""",
                   _only(values, "today", "together_days"))

    def recommend(self, history: History, users: np.ndarray, k: int) -> np.ndarray:
        self.build(history, users)
        return as_lists(history, "SELECT row, slot, article_id FROM candidates", len(users), k)


def _only(values: dict, *names: str) -> dict:
    return {name: values[name] for name in names}


def as_lists(history: History, query: str, customers: int, k: int) -> np.ndarray:
    found = history.db.execute(f"SELECT * FROM ({query}) WHERE slot <= {int(k)}").fetchnumpy()
    lists = np.full((customers, k), EMPTY, dtype=np.int64)
    lists[found["row"], found["slot"] - 1] = found["article_id"]
    return lists


def source_lists(history: History, customers: int, k: int) -> dict[str, np.ndarray]:
    """After build(): each source by itself, to see what it finds."""
    return {f"{source} only": as_lists(history, f"SELECT row, place AS slot, article_id FROM {source}", customers, k)
            for source in SOURCES}
