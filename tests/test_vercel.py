"""What the public site on Vercel works out from the database address."""
import json
import os

import pytest

from stylerank import config

NAMES = ("DATABASE_URL", "APP_SECRET", "API_DB_PASSWORD", "DEMO_ACCOUNTS", "COOKIE_SECURE", "CLIENT_ADDRESS_HEADER")


@pytest.fixture
def settings(monkeypatch):
    for name in NAMES:
        monkeypatch.setenv(name, "x")  # so that monkeypatch puts back whatever was there
        monkeypatch.delenv(name)
    from stylerank.vercel import settings
    return settings


def test_one_setting_is_enough(settings, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", " postgresql://a:b@host/db ")
    settings()
    first = {name: os.environ[name] for name in NAMES}
    assert first["APP_SECRET"] != first["API_DB_PASSWORD"] and len(first["APP_SECRET"]) == 64
    assert first["DEMO_ACCOUNTS"] == first["COOKIE_SECURE"] == "true"
    settings()
    assert first == {name: os.environ[name] for name in NAMES}


def test_own_settings_win(settings, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://a:b@host/db")
    monkeypatch.setenv("APP_SECRET", "mine")
    settings()
    assert os.environ["APP_SECRET"] == "mine"


def test_missing_address_is_explained(settings):
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        settings()


def test_pages_get_the_same_protection_from_vercel_as_from_the_app():
    from stylerank.api import PAGE_HEADERS
    rules = json.loads((config.ROOT / "vercel.json").read_text(encoding="utf-8"))["headers"][0]["headers"]
    assert {**{rule["key"]: rule["value"] for rule in rules}, **PAGE_HEADERS} == {rule["key"]: rule["value"] for rule in rules}
