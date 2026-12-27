import math

import numpy as np
import pytest

from stylerank.scoring import LIST_LENGTH, average_with_interval, score


def lists(*rows):
    return np.array([list(r) + [-1] * (LIST_LENGTH - len(r)) for r in rows])


def test_scores_worked_out_by_hand():
    # Bought 10, 20 and 30. The list has 10 first, a miss, then 20. Article 30 was never picked.
    result = score(lists([10, 99, 20]), np.array([0, 0, 0]), np.array([10, 20, 30]))
    assert result["MAP@12"][0] == pytest.approx((1 / 1 + 2 / 3) / 3)
    assert result["Recall@10"][0] == pytest.approx(2 / 3)
    ideal = 1 + 1 / math.log2(3) + 1 / math.log2(4)
    assert result["NDCG@10"][0] == pytest.approx((1 + 1 / math.log2(4)) / ideal)


def test_perfect_and_empty_lists():
    truth = np.array([0, 0, 1]), np.array([1, 2, 3])
    perfect, empty = score(lists([1, 2], [3]), *truth), score(lists([], []), *truth)
    for metric in perfect:
        assert perfect[metric].tolist() == pytest.approx([1, 1])
        assert empty[metric].tolist() == [0, 0]


def test_places_past_the_cut_do_not_count():
    result = score(np.arange(1, 13)[None, :], np.array([0]), np.array([11]))
    assert result["Recall@10"][0] == result["NDCG@10"][0] == 0
    assert result["MAP@12"][0] == pytest.approx(1 / 11)


def test_one_customers_purchase_is_not_anothers_hit():
    result = score(lists([5], [6]), np.array([0, 1]), np.array([6, 5]))
    assert result["Recall@10"].tolist() == [0, 0]


def test_buying_an_article_twice_counts_once():
    result = score(lists([5]), np.array([0, 0]), np.array([5, 5]))
    assert result["Recall@10"][0] == result["MAP@12"][0] == 1


def plain_scores(picks, bought):
    """The same formulas as slow, plain Python, following their textbook definitions."""
    hits, precision_sum = 0, 0.0
    for place, article in enumerate(picks[:12], start=1):
        if article in bought:
            hits += 1
            precision_sum += hits / place
    gain = sum(1 / math.log2(p + 1) for p, a in enumerate(picks[:10], start=1) if a in bought)
    ideal = sum(1 / math.log2(p + 1) for p in range(1, min(len(bought), 10) + 1))
    return precision_sum / min(len(bought), 12), len(bought & set(picks[:10])) / len(bought), gain / ideal


def test_fast_scores_match_plain_python():
    rng = np.random.default_rng(1)
    picks, bought = [], []
    for _ in range(400):
        filled = rng.integers(0, 13)
        picks.append(np.r_[rng.choice(40, filled, replace=False), [-1] * (12 - filled)])
        bought.append(set(rng.choice(40, rng.integers(1, 30), replace=False).tolist()))
    pairs = [(row, article) for row, articles in enumerate(bought) for article in articles]
    fast = score(np.array(picks), *map(np.array, zip(*pairs)))
    slow = [plain_scores([a for a in p.tolist()], b) for p, b in zip(picks, bought)]
    for column, metric in enumerate(("MAP@12", "Recall@10", "NDCG@10")):
        assert fast[metric] == pytest.approx([s[column] for s in slow]), metric


def test_mistakes_are_refused():
    one = np.array([0]), np.array([1])
    with pytest.raises(ValueError, match="twice"):
        score(lists([1, 1]), *one)
    with pytest.raises(ValueError, match="at least one purchase"):
        score(lists([1], [2]), *one)
    with pytest.raises(ValueError, match="12 places"):
        score(np.array([[1, 2]]), *one)


def test_interval_is_about_right():
    values = np.random.default_rng(3).normal(5, 2, 4000)
    mean, low, high = average_with_interval(values)
    margin = 1.96 * values.std() / math.sqrt(len(values))
    assert mean == pytest.approx(values.mean())
    assert (mean - low, high - mean) == (pytest.approx(margin, rel=0.1), pytest.approx(margin, rel=0.1))
    assert average_with_interval(np.array([0.5])) == (0.5, 0.5, 0.5)
