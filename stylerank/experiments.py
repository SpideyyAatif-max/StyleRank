"""What is each database design choice worth? Four speed experiments and a test with 200 shoppers buying at once.

The speed experiments run on the loaded shop. They read only: the one index that has to go for a comparison is dropped
inside a transaction that is always rolled back. The shopper test uses a scratch database that is removed afterwards.
"""
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import psycopg
from psycopg import errors, sql

from . import config
from .database import create_schema

SCRATCH = "stylerank_scratch"
TOP = 50


@dataclass
class Row:
    """One way of doing it: how long it took, in milliseconds, and what came back."""
    way: str
    times: list[float]
    notes: dict[str, str] = field(default_factory=dict)
    plan: str = ""

    @property
    def typical(self) -> float:
        return float(np.median(self.times))

    @property
    def slowest(self) -> float:
        """1 in 20 took longer than this."""
        return float(np.percentile(self.times, 95))


@dataclass
class Experiment:
    title: str
    question: str
    rows: list[Row]
    remarks: list[str] = field(default_factory=list)


def _tidy(plan: str) -> str:
    """Vectors and customer numbers come from the shop's data, so they stay out of the report."""
    plan = re.sub(r"'\[[^']*\]'(::vector)?", "[query]", plan)
    return re.sub(r"(user_id = )'?\d+'?(::bigint)?", r"\1[customer]", plan)


def _plan(conn, query: str, values) -> str:
    lines = [row[0] for row in conn.execute("EXPLAIN (ANALYZE, BUFFERS OFF, TIMING OFF, SUMMARY OFF) " + query, values).fetchall()]
    return _tidy("\n".join(lines))


def _measure(conn, way: str, query: str, inputs: list, settings: dict[str, str] | None = None) -> tuple[Row, list]:
    """Run the query for every input: once to warm up the memory, then once against the clock."""
    if not conn.autocommit:
        raise RuntimeError("Without autocommit, settings would leak from one experiment into the next.")
    with conn.transaction():
        for name, value in ({"jit": "off"} | (settings or {})).items():
            conn.execute(sql.SQL("SET LOCAL {} = {}").format(sql.SQL(name), sql.Literal(value)))
        for values in inputs:
            conn.execute(query, values).fetchall()
        times, results = [], []
        for values in inputs:
            began = time.perf_counter()
            found = conn.execute(query, values).fetchall()
            times.append((time.perf_counter() - began) * 1000)
            results.append(found)
        return Row(way, times, plan=_plan(conn, query, inputs[0])), results


def kept(found: list[tuple], best: list[tuple]) -> float:
    """The share of the true nearest that was found. Equally near articles count too, since many texts are the same."""
    if not best:
        return 1.0
    limit = best[-1][1] + 1e-6
    return min(sum(distance <= limit for _, distance in found) / len(best), 1.0)


NEAREST = """SELECT e.article_id, e.embedding <=> %(vector)s::vector AS distance FROM article_embeddings e
             WHERE e.source = 'text' ORDER BY e.embedding <=> %(vector)s::vector LIMIT 50"""
NEAREST_OF_TYPE = """SELECT e.article_id, e.embedding <=> %(vector)s::vector AS distance
             FROM article_embeddings e JOIN articles a USING (article_id) JOIN products p USING (product_id)
             WHERE e.source = 'text' AND p.product_type_id = %(type)s
             ORDER BY e.embedding <=> %(vector)s::vector LIMIT 50"""
# Adding 0 gives the same order, but the vector index cannot be used for it. Everything else stays free to choose.
_exact = lambda query: query.replace("::vector LIMIT", "::vector + 0 LIMIT").replace("ORDER BY e.embedding <=> %(vector)s::vector + 0",
                                                                                   "ORDER BY (e.embedding <=> %(vector)s::vector) + 0")
FORCED = {"enable_sort": "off"}  # the vector index is then the only way to get the articles in order
VECTOR_INDEX = "embeddings_text_hnsw_idx"


def _query_vectors(conn, count: int, seed: int) -> list[str]:
    """Stand-ins for requests: the vectors of random articles."""
    ids = [r[0] for r in conn.execute("SELECT article_id FROM article_embeddings WHERE source = 'text' ORDER BY article_id").fetchall()]
    chosen = np.random.default_rng(seed).choice(ids, size=min(count, len(ids)), replace=False).tolist()
    return [r[0] for r in conn.execute("SELECT embedding::text FROM article_embeddings WHERE source = 'text' AND article_id = ANY (%s) "
                                       "ORDER BY article_id", (chosen,)).fetchall()]


def _note(row: Row, results: list, exact: list) -> Row:
    row.notes["True top 50 kept"] = f"{np.mean([kept(f, b) for f, b in zip(results, exact)]):.1%}"
    row.notes["Fewest results"] = str(min(len(f) for f in results))
    row.notes["Used the vector index"] = "yes" if VECTOR_INDEX in row.plan else "no"
    return row


def vector_search(conn, queries: int) -> Experiment:
    inputs = [{"vector": v} for v in _query_vectors(conn, queries, seed=1)]
    row, exact = _measure(conn, "Exact: compare with every article", _exact(NEAREST), inputs)
    rows = [_note(row, exact, exact)]
    for effort in (40, 100, 200):
        row, found = _measure(conn, f"HNSW index, search effort {effort}", NEAREST, inputs,
                              {**FORCED, "hnsw.iterative_scan": "strict_order", "hnsw.ef_search": str(effort)})
        rows.append(_note(row, found, exact))
    return Experiment("Vector search", "How much faster is the HNSW index than comparing with every article, and what does it miss?", rows,
                      [f"{len(inputs)} searches for the {TOP} nearest articles. pgvector's default search effort is 40."])


def filtered_vector_search(conn, queries: int) -> Experiment:
    type_id, name, share = conn.execute("""
        SELECT p.product_type_id, t.name, count(*)::float8 / sum(count(*)) OVER () AS share
        FROM article_embeddings e JOIN articles a USING (article_id) JOIN products p USING (product_id) JOIN product_types t USING (product_type_id)
        WHERE e.source = 'text' GROUP BY 1, 2 ORDER BY abs(count(*)::float8 / sum(count(*)) OVER () - 0.02), 1 LIMIT 1""").fetchone()
    inputs = [{"vector": v, "type": type_id} for v in _query_vectors(conn, queries, seed=2)]
    row, exact = _measure(conn, "Exact: compare with every article of the type", _exact(NEAREST_OF_TYPE), inputs)
    rows = [_note(row, exact, exact)]
    ways = (("Index, iterative scan off", {"hnsw.iterative_scan": "off"}),
            ("Index, iterative scan on", {"hnsw.iterative_scan": "strict_order"}),
            ("Index, iterative scan on, longer limit (the assistant's setting)",
             {"hnsw.iterative_scan": "strict_order", "hnsw.max_scan_tuples": "200000"}))
    for way, settings in ways:
        row, found = _measure(conn, way, NEAREST_OF_TYPE, inputs, {**FORCED, **settings})
        rows.append(_note(row, found, exact))
    row, found = _measure(conn, "PostgreSQL chooses the plan", NEAREST_OF_TYPE, inputs,
                          {"hnsw.iterative_scan": "strict_order", "hnsw.max_scan_tuples": "200000"})
    rows.append(_note(row, found, exact))
    return Experiment("Filtered vector search", "Does a narrow filter still return enough articles?", rows,
                      [f"The filter keeps one product type, {name}, which is {share:.1%} of all articles. {len(inputs)} searches."])


LIVE_TRENDING = """SELECT oi.article_id, sum(oi.quantity) AS units_7d, rank() OVER (ORDER BY sum(oi.quantity) DESC) AS trend_rank
    FROM order_items oi JOIN orders o USING (order_id)
    WHERE o.status <> 'cancelled' AND o.placed_at < %(end)s
      AND o.placed_at > (SELECT max(placed_at) FROM orders WHERE placed_at < %(end)s) - interval '7 days'
    GROUP BY oi.article_id ORDER BY trend_rank, oi.article_id LIMIT 24"""
STORED_TRENDING = "SELECT article_id, units_7d, trend_rank FROM trending_articles ORDER BY trend_rank, article_id LIMIT 24"


def trending(conn, queries: int) -> Experiment:
    live, a = _measure(conn, "Live: add up the last 7 days each time", LIVE_TRENDING, [{"end": config.TEST_END + timedelta(days=1)}] * queries)
    stored, b = _measure(conn, "Stored: read the materialized view", STORED_TRENDING, [None] * queries)
    with conn.transaction(force_rollback=True):
        began = time.perf_counter()
        conn.execute("REFRESH MATERIALIZED VIEW trending_articles")
        refresh = (time.perf_counter() - began) * 1000
    same = a[0] == b[0]
    return Experiment("Trending items", "What does the materialized view save?", [live, stored],
                      [f"Refreshing the view takes {refresh:,.0f} ms. It is needed only when new sales data arrives.",
                       "Both ways gave the same list." if same else "The lists differ. That should not happen, so check the view."])


HISTORY = "SELECT order_id, placed_at FROM orders WHERE user_id = %s ORDER BY placed_at DESC LIMIT 50"


def purchase_history(conn, queries: int) -> Experiment:
    customers = [r[0] for r in conn.execute("SELECT DISTINCT user_id FROM orders ORDER BY user_id").fetchall()]
    inputs = [(int(c),) for c in np.random.default_rng(3).choice(customers, size=min(queries, len(customers)), replace=False)]
    with_index, a = _measure(conn, "With the index on customer and date", HISTORY, inputs)
    with conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL lock_timeout = '10s'")
        conn.execute("DROP INDEX orders_user_time_idx")
        without, b = _measure(conn, "Without it", HISTORY, inputs)
    if not conn.execute("SELECT to_regclass('orders_user_time_idx') IS NOT NULL").fetchone()[0]:
        raise RuntimeError("The index did not come back.")
    if [sorted(r) for r in a] != [sorted(r) for r in b]:
        raise RuntimeError("The two ways returned different orders.")
    return Experiment("Purchase history", "What is the index on customer and date worth?", [without, with_index],
                      [f"The newest orders of {len(inputs)} random customers."])


# ---- 200 shoppers at once ---------------------------------------------------------------------------------------------

# What a beginner would write: look first, then write back what was seen, with nothing between two shoppers.
CARELESS_ORDER = """
CREATE FUNCTION careless_order(p_user bigint) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE v_order bigint; v_article bigint; v_stock int; v_price numeric(12,8);
BEGIN
  SELECT article_id INTO v_article FROM cart_items WHERE user_id = p_user;
  SELECT stock_on_hand, current_price INTO v_stock, v_price FROM articles WHERE article_id = v_article;
  IF v_stock < 1 THEN RAISE EXCEPTION 'out of stock' USING ERRCODE = 'SR002'; END IF;
  INSERT INTO orders (user_id) VALUES (p_user) RETURNING order_id INTO v_order;
  INSERT INTO order_items VALUES (v_order, v_article, 1, v_price);
  UPDATE articles SET stock_on_hand = v_stock - 1 WHERE article_id = v_article;
  DELETE FROM cart_items WHERE user_id = p_user;
  RETURN v_order;
END $$"""


@dataclass
class Rush:
    title: str
    rounds: int
    bought: list[int]
    refused: list[int]
    oversold: int
    deadlocks: int
    other_errors: int
    seconds: list[float]


def _fill(conn, shoppers: int, articles: int, stock: int) -> None:
    conn.execute("TRUNCATE orders, order_items, cart_items, price_history, articles, products, product_types, departments, colours, users RESTART IDENTITY CASCADE")
    conn.execute("INSERT INTO departments VALUES (1, 'D', 'S')")
    conn.execute("INSERT INTO product_types VALUES (1, 'T', 'G')")
    conn.execute("INSERT INTO colours VALUES (1, 'C')")
    conn.execute("INSERT INTO products SELECT n, 'P', 1, 1 FROM generate_series(1, %s) n", (articles,))
    conn.execute("INSERT INTO articles (article_id, product_id, colour_id, pattern, current_price, stock_on_hand) "
                 "SELECT n, n, 1, 'Solid', 0.05, %s FROM generate_series(1, %s) n", (stock, articles))
    conn.execute("INSERT INTO users (email, password_hash) SELECT 'u' || n, 'x' FROM generate_series(1, %s) n", (shoppers,))
    conn.execute("INSERT INTO cart_items SELECT u, a, 1 FROM generate_series(1, %s) u, generate_series(1, %s) a ORDER BY random()",
                 (shoppers, articles))


def rush(conn, settings: dict, title: str, articles: int, stock: int, function: str = "place_order", shoppers: int = 200,
         rounds: int = 10) -> Rush:
    """Every shopper has a connection of their own, waits at the same gate, and then orders."""
    result = Rush(title, rounds, [], [], 0, 0, 0, [])
    order = sql.SQL("SELECT {}(%s)").format(sql.Identifier(function))
    for _ in range(rounds):
        _fill(conn, shoppers, articles, stock)
        gate, outcomes, lock = threading.Barrier(shoppers + 1, timeout=60), Counter(), threading.Lock()

        def shopper(user: int) -> None:
            outcome = "other"
            try:
                with psycopg.connect(**settings, connect_timeout=30) as mine:
                    gate.wait()
                    try:
                        mine.execute(order, (user,))
                        mine.commit()
                        outcome = "bought"
                    except errors.DeadlockDetected:
                        outcome = "deadlock"
                    except psycopg.DatabaseError as problem:
                        outcome = "refused" if problem.sqlstate == "SR002" else "other"
            except (psycopg.OperationalError, threading.BrokenBarrierError):
                gate.abort()
            with lock:
                outcomes[outcome] += 1
        people = [threading.Thread(target=shopper, args=(n,)) for n in range(1, shoppers + 1)]
        for person in people:
            person.start()
        try:
            gate.wait()
        except threading.BrokenBarrierError:
            pass
        began = time.perf_counter()
        for person in people:
            person.join()
        result.seconds.append(time.perf_counter() - began)
        result.bought.append(outcomes["bought"])
        result.refused.append(outcomes["refused"])
        result.deadlocks += outcomes["deadlock"]
        result.other_errors += outcomes["other"]
        # Counted from the orders themselves, not from the stock column, which could be wrong too.
        result.oversold += conn.execute("""SELECT coalesce(sum(greatest(sold - %s, 0)), 0)::int FROM (
            SELECT sum(quantity) AS sold FROM order_items GROUP BY article_id) s""", (stock,)).fetchone()[0]
        wrong = conn.execute("""SELECT count(*) FROM articles a WHERE stock_on_hand <> %s - (
            SELECT coalesce(sum(quantity), 0) FROM order_items i WHERE i.article_id = a.article_id)""", (stock,)).fetchone()[0]
        if function == "place_order" and wrong:
            raise RuntimeError(f"Stock and orders disagree for {wrong} articles.")
    return result


def shopper_rush(rounds: int = 10, shoppers: int = 200) -> list[Rush]:
    settings = config.db_settings()
    with psycopg.connect(**settings, autocommit=True) as admin:
        free = admin.execute("SELECT current_setting('max_connections')::int - (SELECT count(*) FROM pg_stat_activity)").fetchone()[0]
        if free < shoppers + 10:
            raise SystemExit(f"{shoppers} shoppers need {shoppers + 10} free database connections, but there are {free}. Close the shop, then try again.")
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(SCRATCH)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(SCRATCH)))
    settings = {**settings, "dbname": SCRATCH}
    try:
        with psycopg.connect(**settings) as conn:
            create_schema(conn)
            conn.autocommit = True
            conn.execute(CARELESS_ORDER)
            half = shoppers // 2
            return [rush(conn, settings, f"{shoppers} shoppers want 1 article with 5 units left", 1, 5, shoppers=shoppers, rounds=rounds),
                    rush(conn, settings, f"{shoppers} carts with the same 8 articles, {half} units of each", 8, half, shoppers=shoppers, rounds=rounds),
                    rush(conn, settings, "For comparison: the first test with careless code", 1, 5, "careless_order", shoppers, rounds)]
    finally:
        with psycopg.connect(**{**settings, "dbname": config.db_settings()["dbname"]}, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(SCRATCH)))


# ---- Report -------------------------------------------------------------------------------------------------------------

def _ms(value: float) -> str:
    return f"{value:,.0f} ms" if value >= 100 else f"{value:.1f} ms" if value >= 1 else f"{value:.2f} ms"


def report(facts: dict[str, str], experiments: list[Experiment], rushes: list[Rush]) -> str:
    lines = ["# Database experiments", "",
             "Written by `python -m stylerank experiments`. Running it again replaces this file.", ""]
    lines += [f"- {name}: {value}" for name, value in facts.items()]
    lines += ["", "Times are measured from Python, so they include the trip to the database and back. Every query ran once before the clock",
              "started, so the data was already in memory, and PostgreSQL's JIT compiler was off. \"Slowest 5%\" means that 1 in 20 took longer.", ""]
    for number, e in enumerate(experiments, start=1):
        names = list(dict.fromkeys(name for row in e.rows for name in row.notes))
        lines += [f"## {number}. {e.title}", "", e.question, "", "| " + " | ".join(["Way", "Typical", "Slowest 5%", *names]) + " |",
                  "|" + " --- |" * (3 + len(names))]
        lines += ["| " + " | ".join([row.way, _ms(row.typical), _ms(row.slowest), *(row.notes.get(n, "") for n in names)]) + " |" for row in e.rows]
        lines += ["", *[f"- {remark}" for remark in e.remarks], ""]
        lines += ["<details><summary>Query plans</summary>", ""]
        for row in e.rows:
            lines += [f"{row.way}:", "", "```", row.plan, "```", ""]
        lines += ["</details>", ""]
    span = lambda values: f"{min(values)}" if min(values) == max(values) else f"{min(values)} to {max(values)}"
    lines += [f"## {len(experiments) + 1}. Many shoppers at once", "",
              f"Each test ran {rushes[0].rounds} times. Every shopper had a database connection of their own, and all ordered at the same moment.", "",
              "| Test | Orders per run | Refused per run | Units oversold in all runs | Deadlocks | Other errors | Typical run |", "|" + " --- |" * 7]
    lines += [f"| {r.title} | {span(r.bought)} | {span(r.refused)} | {r.oversold} | {r.deadlocks} | {r.other_errors} | {np.median(r.seconds):.2f} s |" for r in rushes]
    lines += ["", "The careless version reads the stock, then writes back the number it saw. The shop's `place_order` lowers the stock in one step,",
              "and only if enough is left.", ""]
    return "\n".join(lines)


def run(conn: psycopg.Connection, folder: Path, queries: int = 200, rounds: int = 10, say=print) -> Path:
    from .database import summary
    from .embeddings import live_model_name
    # The same plan for every run: no switch to a shared plan halfway.
    conn.prepare_threshold = None
    model = live_model_name(conn)
    counts = summary(conn)
    if not counts["Orders"]:
        raise SystemExit("The shop has no orders yet. Load the data first.")
    lines = conn.execute("SELECT count(*) FROM order_items").fetchone()[0]
    version, vector = conn.execute("SELECT current_setting('server_version'), (SELECT extversion FROM pg_extension WHERE extname = 'vector')").fetchone()
    conn.commit()
    conn.autocommit = True
    facts = {"Date": f"{datetime.now():%d %B %Y}", "Database": f"PostgreSQL {version.split()[0]}, pgvector {vector}",
             "Shop": f"{counts['Articles']:,} articles, {counts['Orders']:,} orders, {lines:,} order lines", "Vectors": model}
    if (config.PROCESSED_DIR / "info.json").exists():
        from .history import data_info
        if data_info(config.PROCESSED_DIR).made_up:
            facts["Warning"] = "**made-up data**, so these numbers only show that the experiments run"
    experiments = []
    for name, step, count in (("Vector search", vector_search, queries), ("Filtered vector search", filtered_vector_search, queries),
                              ("Trending items", trending, min(queries, 50)), ("Purchase history", purchase_history, queries)):
        say(f"{name} ...")
        experiments.append(step(conn, count))
        if conn.execute("SHOW enable_sort").fetchone()[0] != "on":
            raise RuntimeError("A setting leaked out of its experiment.")
        for row in experiments[-1].rows:
            extra = "".join(f", {n.lower()} {v}" for n, v in row.notes.items())
            say(f"  {row.way}: {_ms(row.typical)}, slowest 5% {_ms(row.slowest)}{extra}")
    say("Many shoppers at once ...")
    rushes = shopper_rush(rounds)
    for r in rushes:
        say(f"  {r.title}: {r.oversold} oversold, {r.deadlocks} deadlocks, {r.other_errors} other errors")
    path = Path(folder) / "DATABASE_EXPERIMENTS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report(facts, experiments, rushes), encoding="utf-8")
    passed = all(r.oversold == r.deadlocks == r.other_errors == 0 for r in rushes[:2])
    say(f"The full report is in {path.parent.name}/{path.name}.")
    if not passed:
        raise SystemExit("The 200-shopper test did not pass.")
    say("The 200-shopper test passed: nothing oversold, no deadlocks.")
    return path
