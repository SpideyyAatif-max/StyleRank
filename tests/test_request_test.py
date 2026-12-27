import json

import numpy as np
import pytest
from psycopg.rows import dict_row, tuple_row

from stylerank import assistant, request_test
from stylerank.wishes import BANDS
from tests.test_api import staff
from tests.test_assistant import demo_files, make_shop  # noqa: F401  (fixtures)


class AnyLikelihood:
    """A ranking model that prefers high article numbers."""

    def score(self, user_id, bought, extra=()):
        return {a: (float(a), None) for a in extra}


def test_requests_are_well_formed():
    asked = request_test.requests()
    assert (len(asked["tuning"]), len(asked["test"])) == (20, 60)
    everything = asked["tuning"] + asked["test"]
    assert len({r["id"] for r in everything}) == len({r["text"] for r in everything}) == 80
    assert all(set(r["bands"]) <= set(BANDS.values()) for r in everything)


def test_ndcg_by_hand():
    value = {1: 2.0, 2: 1.0, 3: 0.0}
    assert request_test.ndcg([1, 2, 3], value) == 1.0
    assert request_test.ndcg([], value) == 0.0 and request_test.ndcg([3], {3: 0.0}) == 0.0
    d = 1 / np.log2([2, 3])
    assert request_test.ndcg([2, 1], value) == pytest.approx((1 * d[0] + 2 * d[1]) / (2 * d[0] + 1 * d[1]))


def test_kappa_by_hand():
    assert request_test.kappa([0, 1, 2, 2], [0, 1, 2, 2]) == 1.0
    assert request_test.kappa([0, 0, 2, 2], [0, 2, 0, 2]) == pytest.approx(0.0)
    assert request_test.kappa([1, 1], [1, 1]) == 1.0


def test_the_whole_test_from_first_answers_to_report(make_shop, db, tmp_path, monkeypatch):  # noqa: F811
    from contextlib import contextmanager
    folder = request_test.Folder(tmp_path / "test")
    monkeypatch.setattr(request_test, "Folder", lambda: folder)
    asked = request_test.requests()
    monkeypatch.setattr(request_test, "requests", lambda: {"tuning": asked["tuning"][:3], "test": asked["test"][:4]})
    shop = make_shop()
    ana, max_ = staff(shop, db, "analyst"), staff(shop, db, "admin")
    assert ana.get("/api/staff/request-test").json() == {"stage": None}

    @contextmanager
    def open_db():
        with db.transaction():
            yield db
    db.row_factory = dict_row
    make = lambda split, weight: folder.write(split, request_test.make(open_db, split, shop.app.state.encoder, None, AnyLikelihood(), weight))
    make("tuning", None)

    def rate_everything(person, opinion):
        while True:
            page = person.get("/api/staff/request-test").json()
            if not page["request"]:
                return page
            # Nothing on the page may give a system away.
            assert not any(system in json.dumps(page["request"]["articles"]) for system in ("keyword", "blended", "assistant"))
            given = {a["article_id"]: opinion(a) for a in page["request"]["articles"]}
            assert person.post("/api/staff/request-test", json={"request_id": page["request"]["id"], "ratings": given}).status_code == 204
    linen = lambda a: 2 if "linen" in a["description"].lower() else 0
    rate_everything(ana, linen)
    assert request_test.finished(folder) == [ana.user_id]
    rate_everything(max_, lambda a: min(linen(a), 1))
    raters = request_test.finished(folder)
    weight, means = request_test.best_weight(folder, raters)
    assert set(means) == set(request_test.WEIGHTS) and means[weight] == max(means.values())

    make("test", weight)
    made = folder.read("test")
    assert set(next(iter(made["lists"].values()))) == set(request_test.SYSTEMS)
    assert request_test.finished(folder) == []  # the first round does not count for the second
    assert ana.post("/api/staff/request-test", json={"request_id": "test-01", "ratings": {1: 2}}).status_code == 409
    rate_everything(ana, linen)
    rate_everything(max_, lambda a: min(linen(a), 1))
    text = request_test.report(folder, db, request_test.finished(folder))
    assert "| assistant |" in text and "Cohen's kappa" in text and "4 written requests" in text
    db.row_factory = tuple_row
    shopper = staff(shop, db, "merchandiser")
    assert shopper.get("/api/staff/request-test").status_code == 403


def test_limits_kept(make_shop, db):  # noqa: F811
    make_shop()
    db.row_factory = dict_row
    vocabulary = assistant.load_vocabulary(db)
    dress = next(iter(vocabulary.types("dress")))
    rows = db.execute("SELECT a.article_id, p.product_type_id FROM articles a JOIN products p USING (product_id)").fetchall()
    good = next(r["article_id"] for r in rows if r["product_type_id"] == dress)
    bad = next(r["article_id"] for r in rows if r["product_type_id"] != dress)
    made = {"requests": [{"id": "x", "kinds": ["dress"], "colours": [], "bands": []}, {"id": "y", "kinds": [], "colours": [], "bands": []}],
            "lists": {k: {s: [good, bad] for s in request_test.SYSTEMS} for k in ("x", "y")}}
    assert request_test.limits_kept(db, made)["assistant"] == (1, 2)
