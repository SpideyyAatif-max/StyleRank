"""The public site on Vercel: the same shop, started for each batch of visitors instead of running all the time.

Runs while Vercel builds: makes the website and the invented data, and fills an empty database once. Then vercel_app.py
is what visitors reach. DATABASE_URL is the only setting that both need.
"""
import hashlib
import hmac
import os
import shutil
import subprocess

from . import config

MODEL = config.ROOT / "evaluation" / "public_model"  # trained on the invented shop, so the build does not need LightGBM


def settings() -> None:
    """Everything else follows from the database address, which is itself a secret. A setting made by hand comes first."""
    address = os.environ.get("DATABASE_URL", "").strip()
    if not address:
        raise SystemExit("Add DATABASE_URL, the address from Neon, under Settings > Environment Variables. Then deploy again.")
    os.environ["DATABASE_URL"] = address
    for name in ("APP_SECRET", "API_DB_PASSWORD"):
        os.environ.setdefault(name, hmac.new(address.encode(), name.encode(), hashlib.sha256).hexdigest())
    os.environ.setdefault("DEMO_ACCOUNTS", "true")
    os.environ.setdefault("COOKIE_SECURE", "true")
    os.environ.setdefault("CLIENT_ADDRESS_HEADER", "x-real-ip")  # Vercel sets this itself, so a visitor cannot fake it


def build() -> None:
    settings()
    from .database import connect
    from .online import public_data, start_public
    site = config.ROOT / "frontend"
    subprocess.run(["npm", "ci", "--no-fund", "--no-audit"], cwd=site, check=True)
    subprocess.run(["npm", "run", "build"], cwd=site, check=True)
    shutil.rmtree(config.ROOT / "public", ignore_errors=True)
    shutil.copytree(site / "dist", config.ROOT / "public")  # Vercel serves these files itself, close to the visitor
    public_data()
    shutil.rmtree(config.MODEL_DIR, ignore_errors=True)
    shutil.copytree(MODEL, config.MODEL_DIR)
    start_public()
    from .__main__ import prepare_server
    with connect() as conn:
        prepare_server(conn)


if __name__ == "__main__":
    build()
