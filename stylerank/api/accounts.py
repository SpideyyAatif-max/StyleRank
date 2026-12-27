"""Register, sign in, sign out."""
import secrets

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg import errors
from pydantic import BaseModel, Field

from ..online import DEMO_EMAIL
from . import security
from .access import SignedIn, database

router = APIRouter(tags=["accounts"])


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


def _start_session(request: Request, response: Response, user: dict) -> dict:
    response.set_cookie(security.COOKIE, security.make_token(user["user_id"], request.app.state.secret),
                        max_age=security.SESSION_SECONDS, httponly=True, samesite="lax",
                        secure=request.app.state.secure_cookies)
    return {name: user[name] for name in ("user_id", "email", "role", "personalise")}


def _limit(request: Request, name: str, key: str) -> None:
    if not request.app.state.limits[name].allow(key):
        raise HTTPException(429, "Too many attempts. Wait 15 minutes, then try again.")


def _address(request: Request) -> str:
    """
    Whose attempts to count. Behind a host's proxy every visitor seems to come from the proxy, so there the host's own
    header has the real address. It is used only if CLIENT_ADDRESS_HEADER names it, because anyone can send a header.
    """
    header = request.app.state.address_header
    return (header and request.headers.get(header)) or (request.client.host if request.client else "unknown")


@router.post("/register", status_code=201)
def register(details: Credentials, request: Request, response: Response):
    if request.app.state.demo_accounts:
        raise HTTPException(403, "This public demo keeps no personal accounts. Use a demo account.")
    try:
        email = security.check_new_account(details.email, details.password)
    except ValueError as error:
        raise HTTPException(422, str(error))
    _limit(request, "register", _address(request))
    try:
        with database(request, "login_app") as db:
            user = db.execute("INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING user_id, email, role, personalise",
                              (email, security.hash_password(details.password))).fetchone()
    except errors.UniqueViolation:
        raise HTTPException(409, "This email already has an account. Sign in instead.")
    return _start_session(request, response, user)


@router.get("/site")
def site(request: Request):
    """What the pages need to know about this installation."""
    state = request.app.state
    return {"demo_accounts": state.demo_accounts, "invented": state.demo_accounts, "online_model": bool(state.llm and not state.llm.model.local)}


@router.post("/demo", status_code=201)
def demo_account(request: Request, response: Response):
    """A throwaway account with the purchases of an invented shopper, so personal picks work at once."""
    if not request.app.state.demo_accounts:
        raise HTTPException(404, "Not found")
    _limit(request, "register", _address(request))
    with database(request, "login_app") as db:
        # No password, so nobody can sign in to it again later.
        user = db.execute("INSERT INTO users (email, password_hash) VALUES (%s, 'none') RETURNING user_id, email, role, personalise",
                          (f"visitor-{secrets.token_hex(6)}{DEMO_EMAIL}",)).fetchone()
    orders = request.app.state.picks.example_orders()
    with database(request, "shop_app", user["user_id"]) as db:
        for day, lines in orders.items():
            order_id = db.execute("INSERT INTO orders (user_id, status, placed_at) VALUES (%s, 'completed', %s) RETURNING order_id",
                                  (user["user_id"], day)).fetchone()["order_id"]
            with db.cursor() as cursor:
                cursor.executemany("INSERT INTO order_items VALUES (%s, %s, %s, %s)", [(order_id, *line) for line in lines])
    return _start_session(request, response, user)


@router.post("/login")
def login(details: Credentials, request: Request, response: Response):
    email = details.email.strip().lower()
    key = f"{_address(request)}|{email}"
    _limit(request, "login_address", _address(request))
    _limit(request, "login", key)
    with database(request, "login_app") as db:
        user = db.execute("SELECT user_id, email, role, personalise, password_hash FROM users WHERE email = %s", (email,)).fetchone()
    if not security.password_matches(details.password, user and user["password_hash"]):
        raise HTTPException(401, "The email or password is wrong.")
    request.app.state.limits["login"].clear(key)
    return _start_session(request, response, user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    response.delete_cookie(security.COOKIE, httponly=True, samesite="lax", secure=request.app.state.secure_cookies)


@router.get("/me")
def me(user: SignedIn):
    return user


class Choice(BaseModel):
    personalise: bool


@router.patch("/me")
def change_personalise(choice: Choice, request: Request, user: SignedIn):
    """Turn picks based on past orders on or off."""
    with database(request, "login_app") as db:
        return db.execute("UPDATE users SET personalise = %s WHERE user_id = %s RETURNING user_id, email, role, personalise",
                          (choice.personalise, user.user_id)).fetchone()
