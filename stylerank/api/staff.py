"""Prices and stock for merchandisers, scores for analysts, roles for admins."""
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import request_test
from .access import User, database, needs
from .catalogue import ARTICLE, ARTICLE_TABLES, ID

router = APIRouter(prefix="/staff", tags=["staff"])
Merchandiser = Annotated[User, needs("merchandiser", "admin")]
Analyst = Annotated[User, needs("analyst", "admin")]
Admin = Annotated[User, needs("admin")]


class ArticleChange(BaseModel):
    price: Decimal | None = Field(None, gt=0, lt=10_000, decimal_places=8)
    stock: int | None = Field(None, ge=0, le=1_000_000)


class RoleChange(BaseModel):
    role: Literal["shopper", "merchandiser", "analyst", "admin"]


def _article(db, article_id: int) -> dict:
    row = db.execute("""SELECT article_id, current_price::float8 AS price, stock_on_hand AS stock
                        FROM articles WHERE article_id = %s""", (article_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This article does not exist.")
    row["price_history"] = db.execute("""SELECT valid_from, price::float8 AS price FROM price_history
        WHERE article_id = %s ORDER BY valid_from DESC LIMIT 20""", (article_id,)).fetchall()
    return row


@router.get("/articles/{article_id}")
def stock_details(article_id: ID, request: Request, user: Merchandiser):
    with database(request, "merchandiser_app", user.user_id) as db:
        return _article(db, article_id)


@router.patch("/articles/{article_id}")
def change_article(article_id: ID, change: ArticleChange, request: Request, user: Merchandiser):
    with database(request, "merchandiser_app", user.user_id) as db:
        db.execute("""UPDATE articles SET current_price = coalesce(%s, current_price),
                      stock_on_hand = coalesce(%s, stock_on_hand) WHERE article_id = %s""",
                   (change.price, change.stock, article_id))
        return _article(db, article_id)


@router.get("/evaluations")
def evaluations(request: Request, user: Analyst):
    """The latest score of every model, for each test set, metric and customer group."""
    with database(request, "analyst_app", user.user_id) as db:
        return db.execute("""
            SELECT test_set, model, metric, customer_group, value, low, high, customers, run_at
            FROM (SELECT DISTINCT ON (r.test_set, r.model_version_id, r.metric, r.customer_group)
                         r.*, m.name AS model
                  FROM evaluation_results r JOIN model_versions m USING (model_version_id)
                  ORDER BY r.test_set, r.model_version_id, r.metric, r.customer_group, r.run_at DESC) latest
            ORDER BY max(run_at) OVER (PARTITION BY test_set) DESC, test_set, metric, customer_group,
                     value DESC, model""").fetchall()


@router.get("/users")
def find_users(request: Request, user: Admin, q: Annotated[str, Query(max_length=254)] = ""):
    text = q.replace("\x00", "").strip().lower()
    with database(request, "admin_app", user.user_id) as db:
        # Staff first, then newest. strpos treats % and _ as ordinary letters.
        return db.execute("""SELECT user_id, email, role, created_at FROM users
                             WHERE strpos(email, %s) > 0 OR %s = ''
                             ORDER BY role = 'shopper', user_id DESC LIMIT 50""", (text, text)).fetchall()


@router.patch("/users/{user_id}")
def change_role(user_id: ID, change: RoleChange, request: Request, user: Admin):
    if user_id == user.user_id:
        raise HTTPException(409, "You cannot change your own role. Ask another admin.")
    with database(request, "admin_app", user.user_id) as db:
        row = db.execute("UPDATE users SET role = %s WHERE user_id = %s RETURNING user_id, email, role",
                         (change.role, user_id)).fetchone()
    if not row:
        raise HTTPException(404, "This account does not exist.")
    return row


# ---- The request test: rating answers without knowing which system gave them ---------------------------------------------

class Ratings(BaseModel):
    request_id: str = Field(max_length=20)
    ratings: dict[ID, Literal[0, 1, 2]] = Field(max_length=60)


@router.get("/request-test")
def next_request(request: Request, user: Analyst):
    """The next request that this person has not finished, with the articles to rate."""
    found = request_test.next_to_rate(request_test.Folder(), user.user_id)
    if found.get("request"):
        ids = found["request"]["articles"]
        with database(request, "shop_app") as db:
            rows = db.execute(f"SELECT {ARTICLE}, a.description, d.section FROM {ARTICLE_TABLES} JOIN departments d USING (department_id) "
                              "WHERE a.article_id = ANY (%s)", (ids,)).fetchall()
        found["request"]["articles"] = sorted(rows, key=lambda row: ids.index(row["article_id"]))
    return found


@router.post("/request-test", status_code=204)
def save_ratings(given: Ratings, user: Analyst):
    try:
        request_test.rate(request_test.Folder(), user.user_id, given.request_id, given.ratings)
    except ValueError as error:
        raise HTTPException(409, str(error))
