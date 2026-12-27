"""Cart and orders. Row-level security keeps every query to the signed-in person's own rows."""
import psycopg
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .access import SignedIn, database
from .catalogue import ARTICLE, ARTICLE_TABLES, ID
from .picks import record_purchases

router = APIRouter(tags=["shopping"])


class Quantity(BaseModel):
    quantity: int = Field(ge=1, le=20)


def _cart(db: psycopg.Connection) -> dict:
    items = db.execute(f"""SELECT {ARTICLE}, i.quantity, a.stock_on_hand >= i.quantity AS available
                           FROM cart_items i JOIN {ARTICLE_TABLES} ON a.article_id = i.article_id
                           ORDER BY p.name, a.article_id""").fetchall()
    return {"items": items, "total": sum(i["price"] * i["quantity"] for i in items),
            "can_order": bool(items) and all(i["available"] for i in items)}


@router.get("/cart")
def show_cart(request: Request, user: SignedIn):
    with database(request, "shop_app", user.user_id) as db:
        return _cart(db)


@router.put("/cart/{article_id}")
def set_quantity(article_id: ID, body: Quantity, request: Request, user: SignedIn):
    with database(request, "shop_app", user.user_id) as db:
        article = db.execute("SELECT stock_on_hand FROM articles WHERE article_id = %s", (article_id,)).fetchone()
        if not article:
            raise HTTPException(404, "This article does not exist.")
        if article["stock_on_hand"] < body.quantity:
            left = article["stock_on_hand"]
            raise HTTPException(409, f"Only {left} left in stock." if left else "This article is sold out.")
        db.execute("""INSERT INTO cart_items (user_id, article_id, quantity) VALUES (%s, %s, %s)
                      ON CONFLICT (user_id, article_id) DO UPDATE SET quantity = EXCLUDED.quantity""",
                   (user.user_id, article_id, body.quantity))
        return _cart(db)


@router.delete("/cart/{article_id}")
def remove_from_cart(article_id: ID, request: Request, user: SignedIn):
    with database(request, "shop_app", user.user_id) as db:
        db.execute("DELETE FROM cart_items WHERE article_id = %s", (article_id,))
        return _cart(db)


ORDERS = """
    SELECT o.order_id, o.status, o.placed_at, sum(i.quantity * i.unit_price)::float8 AS total,
           json_agg(json_build_object('article_id', a.article_id, 'name', p.name, 'colour', c.name,
                    'quantity', i.quantity, 'price', i.unit_price::float8) ORDER BY p.name, a.article_id) AS items
    FROM orders o JOIN order_items i USING (order_id) JOIN articles a USING (article_id)
    JOIN products p USING (product_id) JOIN colours c USING (colour_id)
"""


@router.post("/orders", status_code=201)
def place_order(request: Request, user: SignedIn):
    try:
        with database(request, "shop_app", user.user_id) as db:
            order_id = db.execute("SELECT place_order(%s) AS id", (user.user_id,)).fetchone()["id"]
            order = db.execute(f"{ORDERS} WHERE o.order_id = %s GROUP BY o.order_id", (order_id,)).fetchone()
            record_purchases(db, [item["article_id"] for item in order["items"]])
            return order
    except psycopg.DatabaseError as error:
        if error.sqlstate == "SR001":
            raise HTTPException(409, "Your cart is empty.")
        if error.sqlstate == "SR002":
            raise HTTPException(409, "An article in your cart just sold out. Nothing was ordered. Check your cart.")
        raise


@router.get("/orders")
def my_orders(request: Request, user: SignedIn):
    with database(request, "shop_app", user.user_id) as db:
        return db.execute(f"{ORDERS} GROUP BY o.order_id ORDER BY o.placed_at DESC, o.order_id DESC LIMIT 50").fetchall()
