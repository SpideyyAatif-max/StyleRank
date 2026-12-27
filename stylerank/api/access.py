"""Who is asking, and which database role answers them."""
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from psycopg import Connection, sql

from . import security


@dataclass(frozen=True)
class User:
    user_id: int
    email: str
    role: str
    personalise: bool


@contextmanager
def database(request: Request, role: str, user_id: int | None = None) -> Iterator[Connection]:
    """One transaction as one role. PostgreSQL itself then limits what the code inside can do."""
    with request.app.state.pool.connection() as conn, conn.transaction():
        conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
        # Always set, so nothing can be left over from the previous person on this connection.
        conn.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id or 0),))
        yield conn


def signed_in_user(request: Request) -> User:
    token = request.cookies.get(security.COOKIE)
    user_id = security.read_token(token, request.app.state.secret) if token else None
    if user_id:
        # Read the role every time, so a role change works at once.
        with database(request, "login_app") as db:
            row = db.execute("SELECT user_id, email, role, personalise FROM users WHERE user_id = %s", (user_id,)).fetchone()
        if row:
            return User(**row)
    raise HTTPException(401, "Sign in to continue.")


SignedIn = Annotated[User, Depends(signed_in_user)]


def needs(*roles: str):
    def check(user: SignedIn) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Your account does not have access to this.")
        return user
    return Depends(check)
