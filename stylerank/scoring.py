"""Ranking scores for each customer, and how sure we can be about their average."""
import numpy as np

METRICS = ("MAP@12", "Recall@10", "NDCG@10")
LIST_LENGTH = 12
FOUND = "Found in 200"


def _hits(picks: np.ndarray, truth_rows: np.ndarray, truth_articles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Which picks were really bought, and how many different articles each customer bought."""
    ordered = np.sort(picks, axis=1)
    if ((ordered[:, 1:] == ordered[:, :-1]) & (ordered[:, 1:] >= 0)).any():
        raise ValueError("A list contains the same article twice")
    pairs = np.unique(np.stack([truth_rows, truth_articles], axis=1).astype(np.int64), axis=0)
    bought = np.bincount(pairs[:, 0], minlength=len(picks))
    if len(bought) != len(picks) or (bought == 0).any():
        raise ValueError("Every scored customer needs at least one purchase")

    # One number per (customer, article) pair turns the comparison into a single fast lookup.
    span = int(max(picks.max(initial=0), pairs[:, 1].max())) + 2
    rows = np.arange(len(picks))[:, None]
    hits = np.isin(rows * span + picks + 1, pairs[:, 0] * span + pairs[:, 1] + 1) & (picks >= 0)
    return hits, bought


def found_share(picks: np.ndarray, truth_rows: np.ndarray, truth_articles: np.ndarray) -> np.ndarray:
    """For each customer, the share of their purchases that is anywhere in the list, whatever its length."""
    hits, bought = _hits(picks, truth_rows, truth_articles)
    return hits.sum(axis=1) / bought


def score(picks: np.ndarray, truth_rows: np.ndarray, truth_articles: np.ndarray) -> dict[str, np.ndarray]:
    """
    picks: one row per customer, best article first, -1 for an empty place.
    truth: each article a customer really bought, as pairs (row in picks, article id).
    Every customer must have bought at least one article.

    Scores cover the full catalogue: a bought article that was not picked counts as a miss.
    """
    if picks.shape[1] < LIST_LENGTH:
        raise ValueError(f"Lists must have {LIST_LENGTH} places")
    hits, bought = _hits(picks, truth_rows, truth_articles)
    places = np.arange(1, LIST_LENGTH + 1)
    first12 = hits[:, :12]
    average_precision = (first12 * first12.cumsum(axis=1) / places).sum(axis=1) / np.minimum(bought, 12)
    discount = 1 / np.log2(places[:10] + 1)
    best = np.concatenate([[0], discount.cumsum()])[np.minimum(bought, 10)]
    return {
        "MAP@12": average_precision,
        "Recall@10": hits[:, :10].sum(axis=1) / bought,
        "NDCG@10": (hits[:, :10] * discount).sum(axis=1) / best,
    }


def average_with_interval(values: np.ndarray, rounds: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """The mean and its 95% interval, from redrawing the customers at random many times (a bootstrap)."""
    values = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    # Customers with equal scores are interchangeable. Grouping them makes each redraw far smaller.
    levels, counts = np.unique(values, return_counts=True)
    means = rng.multinomial(len(values), counts / len(values), size=rounds) @ levels / len(values)
    low, high = np.quantile(means, [0.025, 0.975])
    return float(values.mean()), float(low), float(high)
