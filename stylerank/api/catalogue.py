"""Browse and search. Open to everyone, signed in or not."""
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .access import database

router = APIRouter(tags=["catalogue"])

ID = Annotated[int, Field(ge=1, le=2**53)]

# One article as every page shows it. Prices are H&M's disguised units, not money.
ARTICLE = """
    a.article_id, p.name, t.name AS type, c.name AS colour, a.pattern, a.current_price::float8 AS price,
    b.price_band, a.stock_on_hand > 0 AS in_stock,
    CASE WHEN a.stock_on_hand BETWEEN 1 AND 5 THEN a.stock_on_hand END AS only_left
"""
ARTICLE_TABLES = """
    articles a
    JOIN products p USING (product_id)
    JOIN product_types t USING (product_type_id)
    JOIN colours c USING (colour_id)
    LEFT JOIN article_price_bands b USING (article_id)
"""
SORTS = {
    "popular": "tr.trend_rank NULLS LAST, a.article_id",
    "price_low": "a.current_price, a.article_id",
    "price_high": "a.current_price DESC, a.article_id",
}


class Filters(BaseModel):
    model_config = {"extra": "forbid"}
    q: str = Field("", max_length=200)
    type: ID | None = None
    section: str | None = Field(None, max_length=100)
    colour: ID | None = None
    price_band: Literal["1", "2", "3"] | None = None
    in_stock: bool = False
    sort: Literal["popular", "price_low", "price_high", "match"] | None = None
    page: int = Field(1, ge=1, le=500)
    page_size: int = Field(24, ge=1, le=60)


@router.get("/articles")
def list_articles(request: Request, f: Annotated[Filters, Query()]):
    tables, where, order, values = ARTICLE_TABLES, [], [], f.model_dump()
    words = f.q.replace("\x00", "").strip()
    if words:
        values["q"] = words
        tables += " JOIN article_search s USING (article_id) CROSS JOIN websearch_to_tsquery('english', %(q)s) wanted"
        where.append("s.document @@ wanted")
    if f.type:
        where.append("p.product_type_id = %(type)s")
    if f.section:
        where.append("p.department_id IN (SELECT department_id FROM departments WHERE section = %(section)s)")
    if f.colour:
        where.append("a.colour_id = %(colour)s")
    if f.price_band:
        where.append("b.price_band = %(price_band)s::int")
    if f.in_stock:
        where.append("a.stock_on_hand > 0")
    sort = f.sort or ("match" if words else "popular")
    if sort == "match" and words:
        order.append("ts_rank(s.document, wanted) DESC")
    order.append(SORTS.get(sort, SORTS["popular"]))
    if "tr." in order[-1]:
        tables += " LEFT JOIN trending_articles tr USING (article_id)"
    # One extra row shows whether there is a next page, which is far cheaper than counting everything.
    values.update(limit=f.page_size + 1, offset=(f.page - 1) * f.page_size)
    with database(request, "shop_app") as db:
        rows = db.execute(f"""SELECT {ARTICLE} FROM {tables} WHERE {' AND '.join(where) or 'true'}
                              ORDER BY {', '.join(order)} LIMIT %(limit)s OFFSET %(offset)s""", values).fetchall()
    return {"articles": rows[:f.page_size], "page": f.page, "has_more": len(rows) > f.page_size}


@router.get("/articles/{article_id}")
def one_article(article_id: ID, request: Request):
    with database(request, "shop_app") as db:
        article = db.execute(f"""SELECT {ARTICLE}, a.description, d.name AS department, d.section, a.product_id
                                 FROM {ARTICLE_TABLES} JOIN departments d USING (department_id)
                                 WHERE a.article_id = %s""", (article_id,)).fetchone()
        if not article:
            raise HTTPException(404, "This article does not exist.")
        article["other_colours"] = db.execute(
            """SELECT a.article_id, c.name AS colour, a.stock_on_hand > 0 AS in_stock
               FROM articles a JOIN colours c USING (colour_id)
               WHERE a.product_id = %s AND a.article_id <> %s ORDER BY c.name, a.article_id""",
            (article.pop("product_id"), article_id)).fetchall()
    return article


@router.get("/articles/{article_id}/similar")
def similar_articles(article_id: ID, request: Request):
    """In-stock articles closest in meaning, one per product. Empty until the embed step has run."""
    with database(request, "shop_app") as db:
        me = db.execute("""SELECT e.embedding::text AS vector, a.product_id
                           FROM article_embeddings e JOIN articles a USING (article_id)
                           WHERE e.article_id = %s AND e.source = 'text' LIMIT 1""", (article_id,)).fetchone()
        if not me:
            return []
        db.execute("SET LOCAL hnsw.iterative_scan = strict_order")
        # 60 neighbours, because many are other colours of the same product.
        return db.execute(f"""
            WITH near AS MATERIALIZED (
                SELECT e.article_id, e.embedding <=> %(vector)s::vector AS distance
                FROM article_embeddings e JOIN articles a USING (article_id)
                WHERE e.source = 'text' AND a.stock_on_hand > 0 AND a.product_id <> %(product_id)s
                ORDER BY e.embedding <=> %(vector)s::vector LIMIT 60),
            best AS (
                SELECT DISTINCT ON (a.product_id) near.* FROM near JOIN articles a USING (article_id)
                ORDER BY a.product_id, distance, article_id)
            SELECT {ARTICLE} FROM best JOIN {ARTICLE_TABLES} ON a.article_id = best.article_id
            ORDER BY best.distance, a.article_id LIMIT 6""", me).fetchall()


@router.get("/filters")
def filters(request: Request):
    """Only choices that lead to at least one article."""
    with database(request, "shop_app") as db:
        return {
            "types": db.execute("""SELECT product_type_id AS id, name FROM product_types t
                WHERE EXISTS (SELECT 1 FROM products p WHERE p.product_type_id = t.product_type_id)
                ORDER BY name, id""").fetchall(),
            "colours": db.execute("""SELECT colour_id AS id, name FROM colours c
                WHERE EXISTS (SELECT 1 FROM articles a WHERE a.colour_id = c.colour_id)
                ORDER BY name""").fetchall(),
            "sections": [r["section"] for r in db.execute(
                "SELECT DISTINCT section FROM departments ORDER BY section").fetchall()],
        }
