"""Settings shared by every part of StyleRank."""
import os
import secrets
from datetime import date
from pathlib import Path

from psycopg.conninfo import conninfo_to_dict
from dotenv import dotenv_values, load_dotenv

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DEMO_DIR = ROOT / "data" / "demo"
PROCESSED_DIR = ROOT / "data" / "processed"
VECTOR_DIR = ROOT / "data" / "vectors"
MODEL_DIR = ROOT / "data" / "models"
SQL_DIR = ROOT / "database"

# The date split from the proposal. A model being scored on a week sees only the days before that week:
# up to 8 September for tuning, and up to 15 September for the final test, with the settings chosen by then.
TUNE_START, TUNE_END = date(2020, 9, 9), date(2020, 9, 15)
TEST_START, TEST_END = date(2020, 9, 16), date(2020, 9, 22)

# Customer age groups, used for trending articles and for reporting. The upper age is not included.
AGE_GROUPS = (("16-24", 0, 25), ("25-34", 25, 35), ("35-49", 35, 50), ("50 and over", 50, 200))


def age_group_sql(age: str) -> str:
    cases = " ".join(f"WHEN {age} >= {low} AND {age} < {high} THEN '{name}'" for name, low, high in AGE_GROUPS)
    return f"CASE {cases} ELSE 'unknown' END"


# Below this many test-week customers, the proposal says to enlarge the sample.
MIN_TEST_CUSTOMERS = 3000


# The API signs in to PostgreSQL as this limited account, never as the owner.
API_DB_USER = "stylerank_api"
API_ROLES = ("shop_app", "login_app", "merchandiser_app", "admin_app", "analyst_app", "assistant_ro")


def setting(name: str, default: str | None = None) -> str:
    load_dotenv(ROOT / ".env")
    value = os.getenv(name) or default
    if value is None:
        raise SystemExit(f"{name} is not set. Run: python -m stylerank init")
    return value


def db_settings() -> dict:
    address = setting("DATABASE_URL", "")
    if address:  # what a hosting company gives you, in one line
        settings = conninfo_to_dict(address)
        # Neon's pooled address does not accept the options that the shop sends when it connects.
        settings["host"] = settings["host"].replace("-pooler.", ".")
        return {"sslmode": "require", **settings}
    return {
        "host": setting("DB_HOST", "127.0.0.1"),
        "port": int(setting("DB_PORT", "5433")),
        "dbname": setting("DB_NAME", "stylerank"),
        "user": setting("DB_USER", "stylerank"),
        "password": setting("DB_PASSWORD"),
        "sslmode": setting("DB_SSLMODE", "prefer"),
    }


def api_db_settings() -> dict:
    return {**db_settings(), "user": API_DB_USER, "password": setting("API_DB_PASSWORD")}


def write_env_file() -> list[str]:
    """Create .env with random passwords, or add only the settings an older .env lacks."""
    path = ROOT / ".env"
    existing = dotenv_values(path) if path.exists() else {}
    wanted = {
        "DB_HOST": "127.0.0.1", "DB_PORT": "5433", "DB_NAME": "stylerank", "DB_USER": "stylerank",
        "DB_PASSWORD": secrets.token_urlsafe(24),
        "API_DB_PASSWORD": secrets.token_urlsafe(24),
        "APP_SECRET": secrets.token_urlsafe(48),
    }
    added = [name for name in wanted if not existing.get(name)]
    if added:
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        if old and not old.endswith("\n"):
            old += "\n"
        path.write_text(old + "".join(f"{name}={wanted[name]}\n" for name in added), encoding="utf-8")
    return added


def save_settings(values: dict[str, str]) -> None:
    """Add or change lines in .env and leave the others alone."""
    path = ROOT / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    kept = [line for line in lines if line.split("=", 1)[0].strip() not in values]
    path.write_text("\n".join([*kept, *(f"{name}={value}" for name, value in values.items())]) + "\n", encoding="utf-8")
