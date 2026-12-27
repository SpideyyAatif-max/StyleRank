"""Facts about each (customer, article) pair, for the ranking model. All come from before `today`."""
import numpy as np

from .history import History

# Every feature is one SQL expression. A missing value stays empty, which LightGBM handles by itself.
FEATURES = {
    # Where the article came from
    "own_place": "c.own_place", "colours_place": "c.colours_place", "together_place": "c.together_place",
    "taste_place": "c.taste_place", "age_place": "c.age_place", "popular_place": "c.popular_place",
    # How the article sells
    "units_1d": "s.units_1d", "units_7d": "s.units_7d", "units_28d": "s.units_28d",
    "trend": "s.units_7d / (s.units_before_7d + 1.0)",
    "days_on_sale": "s.days_on_sale",
    "price": "s.price", "discount": "s.price / nullif(s.usual_price, 0)",
    "age_share": "g.units / nullif(s.units_7d, 0)",
    # The customer
    "age": "u.age", "purchases": "u.purchases", "purchases_30d": "u.purchases_30d",
    "days_since_purchase": "u.days_since", "usual_price": "u.usual_price",
    # The two together
    "times_bought": "m.times", "days_since_bought": "m.days_since",
    "product_times": "mp.times", "product_days_since": "mp.days_since",
    "department_share": "md.share", "type_share": "mt.share", "colour_share": "mc.share",
    "price_ratio": "s.price / nullif(u.usual_price, 0)",
}


def feature_query(history: History) -> str:
    """After Candidates.build(): prepare the facts, and return a query with row, article_id, slot and every feature."""
    db, day = history.db, {"today": history.today}
    db.execute("""
        CREATE OR REPLACE TEMP TABLE article_facts AS
        SELECT article_id,
               coalesce(sum(units) FILTER (WHERE day >= $today::DATE - 1), 0) AS units_1d,
               coalesce(sum(units) FILTER (WHERE day >= $today::DATE - 7), 0) AS units_7d,
               coalesce(sum(units) FILTER (WHERE day >= $today::DATE - 14 AND day < $today::DATE - 7), 0) AS units_before_7d,
               coalesce(sum(units) FILTER (WHERE day >= $today::DATE - 28), 0) AS units_28d,
               $today::DATE - min(day) AS days_on_sale,
               arg_max(avg_price, day) AS price,
               median(avg_price) AS usual_price
        FROM sales WHERE article_id IN (SELECT DISTINCT article_id FROM candidates) GROUP BY article_id""", day)
    db.execute("""
        CREATE OR REPLACE TEMP TABLE age_facts AS
        SELECT age_group, article_id, sum(units) AS units FROM age_sales
        WHERE day >= $today::DATE - 7 GROUP BY age_group, article_id""", day)
    db.execute("""
        CREATE OR REPLACE TEMP TABLE bought AS
        SELECT a.row, p.article_id, p.day, p.quantity, p.price, mine.product_id, mine.department_id,
               mine.product_type_id, mine.colour_id
        FROM asked a JOIN purchases p USING (user_id) JOIN articles mine ON mine.article_id = p.article_id""")
    db.execute("""
        CREATE OR REPLACE TEMP TABLE customer_facts AS
        SELECT a.row, any_value(people.age) AS age, any_value(people.age_group) AS age_group,
               coalesce(any_value(b.purchases), 0) AS purchases, coalesce(any_value(b.purchases_30d), 0) AS purchases_30d,
               any_value(b.days_since) AS days_since, any_value(b.usual_price) AS usual_price
        FROM asked a LEFT JOIN people USING (user_id) LEFT JOIN (
            SELECT row, sum(quantity) AS purchases, $today::DATE - max(day) AS days_since, avg(price) AS usual_price,
                   sum(quantity) FILTER (WHERE day >= $today::DATE - 30) AS purchases_30d
            FROM bought GROUP BY row) b ON b.row = a.row
        GROUP BY a.row""", day)
    for name, key in (("own_article", "article_id"), ("own_product", "product_id")):
        db.execute(f"""CREATE OR REPLACE TEMP TABLE {name} AS
            SELECT row, {key}, sum(quantity) AS times, $today::DATE - max(day) AS days_since
            FROM bought GROUP BY row, {key}""", day)
    for name, key in (("own_department", "department_id"), ("own_type", "product_type_id"), ("own_colour", "colour_id")):
        db.execute(f"""CREATE OR REPLACE TEMP TABLE {name} AS
            SELECT row, {key}, sum(quantity) / sum(sum(quantity)) OVER (PARTITION BY row) AS share
            FROM bought GROUP BY row, {key}""")
    columns = ", ".join(f"({expression})::FLOAT AS {name}" for name, expression in FEATURES.items())
    return f"""
        SELECT c.row, c.article_id, c.slot, {columns}
        FROM candidates c
        JOIN articles a USING (article_id)
        JOIN customer_facts u ON u.row = c.row
        LEFT JOIN article_facts s ON s.article_id = c.article_id
        LEFT JOIN age_facts g ON g.age_group = u.age_group AND g.article_id = c.article_id
        LEFT JOIN own_article m ON m.row = c.row AND m.article_id = c.article_id
        LEFT JOIN own_product mp ON mp.row = c.row AND mp.product_id = a.product_id
        LEFT JOIN own_department md ON md.row = c.row AND md.department_id = a.department_id
        LEFT JOIN own_type mt ON mt.row = c.row AND mt.product_type_id = a.product_type_id
        LEFT JOIN own_colour mc ON mc.row = c.row AND mc.colour_id = a.colour_id"""


def as_matrix(columns: dict) -> np.ndarray:
    """One row per pair, one column per feature, always in the order of FEATURES."""
    return np.column_stack([np.ma.filled(np.ma.asarray(columns[name], dtype=np.float32), np.nan) for name in FEATURES])
