"""Runs a saved LightGBM model with NumPy alone.

Some hosts lack a system library that LightGBM needs (libgomp). The model file is plain text, so its trees can be followed
without LightGBM. The scores are the same to the last digit that matters; tests/test_trees.py compares the two.
"""
import numpy as np

ZERO = 1e-35  # LightGBM treats anything smaller as zero


class Trees:
    """The two methods of lightgbm.Booster that the shop uses."""

    def __init__(self, text: str):
        head, *rest = text.split("\nTree=")
        self.features = _fields(head)["feature_names"].split()
        self.trees = [_tree(_fields(part.split("\nend of trees")[0])) for part in rest]

    def feature_name(self) -> list[str]:
        return self.features

    def predict(self, matrix: np.ndarray) -> np.ndarray:
        matrix = np.asarray(matrix, dtype=np.float64)
        total = np.zeros(len(matrix))
        for tree in self.trees:
            total += tree["values"][_leaves(tree, matrix)]
        return total


def _fields(part: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in part.splitlines() if "=" in line)


def _tree(fields: dict[str, str]) -> dict:
    numbers = lambda name, kind: np.array(fields.get(name, "").split(), dtype=kind)
    kinds = numbers("decision_type", np.int64)
    if (kinds & 1).any() or fields.get("is_linear", "0") != "0":
        raise ValueError("This model uses categories or linear leaves, which this reader does not know.")
    return {"feature": numbers("split_feature", np.int64), "limit": numbers("threshold", np.float64),
            "missing_left": (kinds & 2) > 0, "missing": (kinds >> 2) & 3,  # 0: none, 1: zero, 2: not a number
            "left": numbers("left_child", np.int64), "right": numbers("right_child", np.int64),
            "values": numbers("leaf_value", np.float64)}


def _leaves(tree: dict, matrix: np.ndarray) -> np.ndarray:
    """The leaf each row ends in. A negative child is a leaf: -1 is leaf 0, -2 is leaf 1."""
    if not len(tree["feature"]):
        return np.zeros(len(matrix), dtype=np.int64)
    at, rows = np.zeros(len(matrix), dtype=np.int64), np.arange(len(matrix))
    while len(rows):
        node = at[rows]
        value, missing = matrix[rows, tree["feature"][node]], tree["missing"][node]
        absent = np.isnan(value)
        value = np.where(absent & (missing != 2), 0.0, value)
        skip = ((missing == 2) & absent) | ((missing == 1) & (np.abs(value) <= ZERO))
        goes_left = np.where(skip, tree["missing_left"][node], value <= tree["limit"][node])
        at[rows] = np.where(goes_left, tree["left"][node], tree["right"][node])
        rows = rows[at[rows] >= 0]
    return ~at
