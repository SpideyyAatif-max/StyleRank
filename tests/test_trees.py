"""The model reader without LightGBM must give LightGBM's own scores."""
import json
import re
import sys

import numpy as np
import pytest

from stylerank.ranking import Ranker
from stylerank.trees import Trees
from stylerank.vercel import MODEL

TEXT = (MODEL / "ranker.txt").read_text(encoding="utf-8")


def tricky_rows(trees: Trees, rows: int = 5000) -> np.ndarray:
    """Values on, just above and just below every split, with gaps, zeros and extremes mixed in."""
    rng = np.random.default_rng(1)
    feature = np.concatenate([tree["feature"] for tree in trees.trees])
    limit = np.concatenate([tree["limit"] for tree in trees.trees])
    columns = [rng.choice(np.r_[limit[feature == number], 0, np.nan, 1e9, -1e9], rows) for number in range(len(trees.features))]
    return np.column_stack(columns) + rng.choice([0, 1e-7, -1e-7], (rows, len(columns)))


def test_same_scores_as_lightgbm():
    lightgbm = pytest.importorskip("lightgbm")
    booster, trees = lightgbm.Booster(model_str=TEXT), Trees(TEXT)
    rows = tricky_rows(trees)
    assert trees.feature_name() == booster.feature_name()
    np.testing.assert_allclose(trees.predict(rows), booster.predict(rows), rtol=0, atol=1e-12)


def test_unknown_kinds_of_tree_are_refused():
    with pytest.raises(ValueError):
        Trees(re.sub(r"decision_type=\d+", "decision_type=1", TEXT, count=1))


def test_ranker_works_without_lightgbm(monkeypatch):
    monkeypatch.setitem(sys.modules, "lightgbm", None)  # makes "import lightgbm" fail
    assert isinstance(Ranker.load(MODEL).booster, Trees)


def test_public_model_was_trained_on_invented_data():
    assert json.loads((MODEL / "ranker.json").read_text(encoding="utf-8"))["data"]["made_up"] is True
