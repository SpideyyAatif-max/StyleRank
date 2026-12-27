"""The StyleRank web API. Start it with: python -m stylerank serve"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from .. import config, language
from ..assistant import Encoder
from . import accounts, catalogue, chat, picks, shopping, staff
from .security import AttemptLimit

log = logging.getLogger("stylerank")
SITE = config.ROOT / "frontend" / "dist"
PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'",
    "Referrer-Policy": "same-origin",
}


def create_app(db_settings: dict | None = None, site: Path = SITE, pick_service: picks.PickService | None = None,
               llm: language.LanguageModel | None = None, wait_for_models: bool = False) -> FastAPI:
    """`wait_for_models` is for hosts that stop the server between requests, where work in the background never finishes."""
    secret = config.setting("APP_SECRET")
    if len(secret) < 32:
        raise SystemExit("APP_SECRET must have at least 32 characters. Run: python -m stylerank init")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = {**(db_settings or config.api_db_settings()), "row_factory": dict_row,
                    "connect_timeout": 10, "options": "-c timezone=UTC -c statement_timeout=10000"}
        with ConnectionPool(kwargs=settings, min_size=1, max_size=10, timeout=10, open=False,
                            check=ConnectionPool.check_connection) as pool:  # a hosted database closes connections when it sleeps
            app.state.pool = pool
            if not app.state.picks.ranker:
                (app.state.picks.try_to_load if wait_for_models else app.state.picks.load_in_background)()
            try:
                with pool.connection() as conn, conn.transaction():
                    conn.execute("SET LOCAL ROLE shop_app")
                    live = conn.execute("SELECT name FROM model_versions WHERE stage = 'embedding' AND is_active").fetchone()
                encoder = app.state.encoder
                (encoder.load if wait_for_models else encoder.load_in_background)(live["name"] if live else None)
            except (PoolTimeout, psycopg.Error):
                log.warning("The database did not answer at the start, so the assistant matches requests by keyword.")
            yield

    app = FastAPI(title="StyleRank", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json",
                  redoc_url=None)
    app.state.secret = secret
    app.state.picks = pick_service or picks.PickService(config.PROCESSED_DIR, config.MODEL_DIR)
    app.state.demo_accounts = config.setting("DEMO_ACCOUNTS", "false").lower() == "true"
    app.state.address_header = config.setting("CLIENT_ADDRESS_HEADER", "")
    app.state.llm = llm or language.from_settings()
    app.state.encoder = Encoder()
    app.state.secure_cookies = config.setting("COOKIE_SECURE", "false").lower() == "true"
    window = 15 * 60
    app.state.limits = {"login": AttemptLimit(10, window), "login_address": AttemptLimit(100, window),
                        "register": AttemptLimit(20, window), "chat": AttemptLimit(60, window)}

    @app.exception_handler(PoolTimeout)
    def database_away(request, error):
        return JSONResponse({"detail": "The shop is busy or its database is offline. Try again in a minute."}, 503)

    @app.middleware("http")
    async def add_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    for part in (accounts, catalogue, chat, picks, shopping, staff):
        app.include_router(part.router, prefix="/api")

    if app.state.demo_accounts:
        @app.get("/api/tidy", include_in_schema=False)
        def tidy():
            from ..online import tidy_if_needed
            return {"removed": tidy_if_needed()}

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        """The built React site. Unknown paths get the start page, because React does the routing."""
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found")
        file = (site / path).resolve()
        if path and file.is_relative_to(site.resolve()) and file.is_file():
            return FileResponse(file, headers=PAGE_HEADERS)
        if not (site / "index.html").is_file():
            raise HTTPException(404, "The website is not built yet. Run npm run build in the frontend folder.")
        return FileResponse(site / "index.html", headers={**PAGE_HEADERS, "Cache-Control": "no-cache"})

    return app
