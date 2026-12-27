"""The shopping assistant: a typed request in, up to five real articles with reasons out.

The language model, if there is one, reads the request and may word the reasons. Everything else is plain code: the
database picks from real, in-stock articles, the ranking model says what this customer tends to buy, and every sentence
the shopper sees is either written here or checked against the article's own record.
"""
import logging
import re
import time
from dataclasses import dataclass, field, replace
from threading import Lock, Thread

import numpy as np

from .language import LanguageModel, LanguageProblem
from .wishes import MONEY, MORE, Reading, Vocabulary, Wanted, phrase, read_locally

log = logging.getLogger("stylerank")
SHOWN = 5
SHORTLIST = 200
# How much the request counts against what the customer tends to buy. A first guess, to be tuned on 20 requests.
REQUEST_WEIGHT = 0.7
MESSAGES_READ = 6

QUESTION = "What are you looking for? A kind of clothing, an occasion or a style is enough, such as “a linen shirt for summer”."
NOTHING = "Nothing in stock fits all of that. Try leaving something out."
BAND_NAMES = {1: "lower", 2: "middle", 3: "higher"}
FOR_WHOM = {"women": "for women", "men": "for men", "girls": "for girls", "boys": "for boys", "kids": "for children", "baby": "for babies"}
PERSONAL = {"own": "You bought this before.", "colours": "You bought this in another colour.",
            "together": "It is often bought with something you own."}


@dataclass
class Understood:
    reading: Reading
    wanted: Wanted
    reader: str  # which model read the request, or "words"
    cost_usd: float = 0.0


@dataclass
class Answer:
    text: str
    articles: list[dict] = field(default_factory=list)
    is_question: bool = False


class Encoder:
    """The live embedding model, loaded in the background because the trained one takes a while."""

    def __init__(self):
        self.model = None
        self._lock = Lock()

    @property
    def knows_meaning(self) -> bool:
        """The stand-in and keyword search only see shared words. To them, a gown has nothing to do with a wedding."""
        return self.model is not None and self.model.knows_meaning

    def load(self, name: str | None) -> None:
        from .embeddings import MODELS
        try:
            self.model = MODELS[name]() if name in MODELS else None
        except (Exception, SystemExit) as problem:
            log.warning("Requests are matched by keyword only, because the embedding model did not load: %s", problem)

    def load_in_background(self, name: str | None) -> None:
        Thread(target=self.load, args=(name,), daemon=True).start()

    def encode(self, text: str) -> np.ndarray | None:
        if not self.model or not text:
            return None
        with self._lock:
            return self.model.encode([text])[0]


def understand(messages: list[str], vocabulary: Vocabulary, llm: LanguageModel | None) -> Understood:
    messages = messages[-MESSAGES_READ:]
    local = read_locally(messages, vocabulary)
    if llm:
        try:
            reading, cost = llm.read(messages)
            # An amount in points is a plain number, so it is always read here.
            reading = replace(reading, max_points=local.max_points)
            return Understood(reading, vocabulary.resolve(reading), llm.name, cost)
        except LanguageProblem:
            pass
    return Understood(local, vocabulary.resolve(local), "words")


# ---- Finding articles -------------------------------------------------------------------------------------------------

def _filters(wanted: Wanted, vocabulary: Vocabulary, skip_products: list[int]) -> tuple[str, dict]:
    where, values = ["a.stock_on_hand > 0"], {}

    def add(condition: str, name: str, value) -> None:
        where.append(condition)
        values[name] = value
    if wanted.type_ids:
        add("p.product_type_id = ANY (%(types)s)", "types", list(wanted.type_ids))
    if wanted.avoid_type_ids:
        add("p.product_type_id <> ALL (%(not_types)s)", "not_types", list(wanted.avoid_type_ids))
    if wanted.colour_ids:
        add("a.colour_id = ANY (%(colours)s)", "colours", list(wanted.colour_ids))
    if wanted.avoid_colour_ids:
        add("a.colour_id <> ALL (%(not_colours)s)", "not_colours", list(wanted.avoid_colour_ids))
    if wanted.bands:
        add("b.price_band = ANY (%(bands)s)", "bands", list(wanted.bands))
    if wanted.max_points is not None:
        add("a.current_price <= %(max_price)s", "max_price", wanted.max_points / 1000)
    if vocabulary.departments_for[wanted.audience]:
        add("p.department_id <> ALL (%(not_departments)s)", "not_departments", vocabulary.departments_for[wanted.audience])
    if skip_products:
        add("a.product_id <> ALL (%(skip)s)", "skip", skip_products)
    return " AND ".join(where), values


def request_text(wanted: Wanted, vocabulary: Vocabulary) -> str:
    """What the embedding model compares with the product texts, which use the same order of facts."""
    if not wanted.style:
        return ""
    names = [vocabulary.colour_names[c] for c in wanted.colour_ids[:3]] + [vocabulary.type_names[t] for t in wanted.type_ids[:3]]
    return " ".join([wanted.style, *names]).lower()


def matching_articles(db, wanted: Wanted, vocabulary: Vocabulary, vector: np.ndarray | None, skip: list[int],
                      among: list[int] | None = None) -> dict[int, dict]:
    """In-stock articles that respect every limit, with how well they match the request. Best 200, or those in `among`."""
    where, values = _filters(wanted, vocabulary, skip)
    values["limit"] = SHORTLIST
    if among is not None:
        where += " AND a.article_id = ANY (%(among)s)"
        values["among"] = among
    tables = """articles a JOIN products p USING (product_id) LEFT JOIN article_price_bands b USING (article_id)
                LEFT JOIN trending_articles tr USING (article_id)"""
    if vector is not None:
        values["vector"] = "[" + ",".join(f"{x:.6g}" for x in vector.tolist()) + "]"
        tables += " JOIN article_embeddings e ON e.article_id = a.article_id AND e.source = 'text'"
        match, order = "1 - (e.embedding <=> %(vector)s::vector)", "e.embedding <=> %(vector)s::vector"
        db.execute("SET LOCAL hnsw.iterative_scan = strict_order")
        db.execute("SET LOCAL hnsw.max_scan_tuples = 200000")  # keep going when a narrow filter rejects most neighbours
    elif wanted.style:
        values["words"] = " or ".join(wanted.style.split())
        tables += " JOIN article_search s ON s.article_id = a.article_id CROSS JOIN websearch_to_tsquery('english', %(words)s) q"
        match, order = "ts_rank(s.document, q)", "ts_rank(s.document, q) DESC, tr.trend_rank NULLS LAST, a.article_id"
    else:
        match, order = "0", "tr.trend_rank NULLS LAST, a.article_id"
    rows = db.execute(f"""SELECT a.article_id, a.product_id, p.name, ({match})::float8 AS match, tr.trend_rank
                          FROM {tables} WHERE {where} ORDER BY {order} LIMIT %(limit)s""", values).fetchall()
    return {row["article_id"]: row for row in rows}


def words_exist(db, style: str) -> bool:
    """Does any product text use one of these words?"""
    return bool(style) and db.execute(
        "SELECT EXISTS (SELECT 1 FROM article_search WHERE document @@ websearch_to_tsquery('english', %s)) AS found",
        (" or ".join(style.split()),)).fetchone()["found"]


def places(values: dict[int, float]) -> dict[int, float]:
    """Turn any scores into places from 0 (worst) to 1 (best), so that two kinds of score can be added. Ties share a place."""
    levels = {value: n for n, value in enumerate(sorted(set(values.values())))}
    return {key: levels[value] / max(len(levels) - 1, 1) for key, value in values.items()}


def blend(found: dict[int, dict], likelihood: dict[int, float], weight: float) -> list[int]:
    match = places({a: row["match"] for a, row in found.items()})
    likely = places({a: likelihood.get(a, -np.inf) for a in found})
    return sorted(found, key=lambda a: (-(weight * match[a] + (1 - weight) * likely[a]), a))


def varied(ranked: list[int], found: dict[int, dict], count: int = SHOWN) -> list[int]:
    """One article per product and, while there is a choice, no two with the same name."""
    chosen, spare, products, names = [], [], set(), set()
    for article in ranked:
        row = found[article]
        if row["product_id"] in products:
            continue
        products.add(row["product_id"])
        (spare if row["name"] in names else chosen).append(article)
        names.add(row["name"])
        if len(chosen) == count:
            break
    return (chosen + spare)[:count]


# ---- Wording ----------------------------------------------------------------------------------------------------------

def join(words: list[str], last: str = "and") -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} {last} {words[-1]}" if words else ""


def template_reason(article: dict, wanted: Wanted, source: str | None) -> str:
    """Only facts from the article's record and the customer's own orders."""
    said = []
    text = set(phrase(f"{article['name']} {article['pattern']} {article['description']}"))
    shared = [word for word in dict.fromkeys(wanted.style.split()) if phrase(word) and phrase(word)[0] in text]
    if shared:
        said.append(f"Its product text mentions {join([f'“{word}”' for word in shared[:3]])}.")
    if source in PERSONAL:
        said.append(PERSONAL[source])
    if wanted.bands and article["price_band"]:
        said.append(f"It is in the {BAND_NAMES[article['price_band']]} price group for its type.")
    if not said:
        said.append("It is one of this week's best sellers." if (article["trend_rank"] or 10**9) <= 100 else
                    f"{article['colour']} {article['type'].lower()} from {article['section']}.")
    return " ".join(said[:2])


PROMISES = re.compile(r"\b(free|coupons?|vouchers?|codes?|discount\w*|sale|offer|deal|guarantee\w*|deliver\w*|shipping|return\w*|refund\w*|stock|cheap\w*|price\w*|"
                      r"cost\w*|review\w*|rat(?:ed|ing)s?|best|bestsell\w*|award\w*|exclusive|limited|only|https?|www)\b|[$€£%<>@]", re.I)


def is_trusted(reason: str, article: dict, vocabulary: Vocabulary) -> bool:
    """A sentence from a language model may be shown only if nothing in it could be invented."""
    record = f"{article['name']} {article['type']} {article['colour']} {article['pattern']} {article['description']}"
    if not 10 <= len(reason) <= 200 or PROMISES.search(reason):
        return False
    if set(re.findall(r"\d+", reason)) - set(re.findall(r"\d+", record)):
        return False
    types, colours = vocabulary.mentions(re.sub(r"\bsuits\b", "", reason, flags=re.I))  # "suits a party" is not about a suit
    own_types, own_colours = vocabulary.mentions(record)
    # Same rule for both: every type and colour in the sentence has to be in the article's own record too.
    return types <= own_types | vocabulary.types(article["type"]) and colours <= own_colours | vocabulary.colours(article["colour"])


def describe(wanted: Wanted, reading: Reading, vocabulary: Vocabulary) -> str:
    colours = [w for w in reading.colours if vocabulary.colours(w)]
    types = [vocabulary.type_names[t].lower() for t in wanted.type_ids]
    parts = [f"kind: {join(types, 'or')}" if len(types) <= 4 else f"kind: {join([w for w in reading.types if vocabulary.types(w)], 'or')}"] if types else []
    if colours:
        parts.append(f"colour: {join(colours, 'or')}")
    if wanted.avoid_colour_ids:
        parts.append(f"not {join([w for w in reading.avoid_colours if vocabulary.colours(w)], 'or')}")
    if wanted.bands:
        parts.append(f"price: {join([BAND_NAMES[b] for b in wanted.bands], 'or')} group")
    if wanted.max_points is not None:
        parts.append(f"at most {wanted.max_points:g} points")
    if wanted.audience:
        parts.append(FOR_WHOM[wanted.audience])
    return ", ".join(parts)


def typed_words(words: tuple[str, ...], messages: list[str]) -> list[str]:
    """Only words that the shopper typed are repeated on the screen. A language model could have made up the others."""
    typed = {word for message in messages for word in phrase(message)}
    return [word for word in words if phrase(word) and set(phrase(word)) <= typed
            and re.fullmatch(r"[a-z][a-z' -]{0,29}", word) and not PROMISES.search(word)]


# ---- The whole answer -------------------------------------------------------------------------------------------------

def find(open_db, messages: list[str], understood: Understood, vocabulary: Vocabulary, encoder: Encoder, score, shown: list[int],
         already_asked: bool, weight: float = REQUEST_WEIGHT) -> tuple[Answer, Wanted]:
    """`open_db` opens a read-only transaction. `score` gives the ranking model's view of some articles, or None."""
    reading, wanted = understood.reading, understood.wanted
    if understood.reader == "words" and reading.clear and not (reading.types or wanted.colour_ids):
        with open_db() as db:
            reading = replace(reading, clear=words_exist(db, wanted.style))
    if not reading.clear and not already_asked:
        return Answer(QUESTION, is_question=True), wanted
    if reading.types and not wanted.type_ids:
        names = [w for w in typed_words(wanted.missing, messages) if w in reading.types]
        return Answer(f"This shop has nothing listed as {join([f'“{w}”' for w in names], 'or')}. What else could it be?" if names else QUESTION, is_question=True), wanted

    skip = shown if MORE.search(messages[-1]) else []
    vector = encoder.encode(request_text(wanted, vocabulary))
    notes, tries = [], [(wanted, "")]
    if wanted.bands:
        tries.append((replace(wanted, bands=()), "in that price group"))
    if wanted.colour_ids:
        tries.append((replace(wanted, bands=(), colour_ids=()), "in that colour" + (" and price group" if wanted.bands else "")))
    for used, dropped in tries:
        with open_db() as db:
            found = matching_articles(db, used, vocabulary, vector, skip)
        if found:
            break
    else:
        return Answer("That was everything that fits. Change something to see more." if skip else NOTHING), wanted
    if dropped:
        notes.append(f"Nothing {dropped} is in stock, so these leave that out.")

    likelihood = {a: -float(row["trend_rank"]) if row["trend_rank"] else -np.inf for a, row in found.items()}
    sources: dict[int, str | None] = {}
    personal = score(list(found)) if score else None
    if personal:
        with open_db() as db:
            # The customer's own candidates join in, if they respect the same limits.
            found |= matching_articles(db, used, vocabulary, vector, skip, among=[a for a in personal if a not in found])
        likelihood = {a: personal[a][0] for a in found if a in personal}
        sources = {a: personal[a][1] for a in found if a in personal}
    chosen = varied(blend(found, likelihood, weight if wanted.style else 0.0), found)

    from .api.catalogue import ARTICLE, ARTICLE_TABLES
    with open_db() as db:
        rows = db.execute(f"""SELECT {ARTICLE}, a.description, d.section, tr.trend_rank FROM {ARTICLE_TABLES}
                              JOIN departments d USING (department_id) LEFT JOIN trending_articles tr USING (article_id)
                              WHERE a.article_id = ANY (%s) AND a.stock_on_hand > 0""", (chosen,)).fetchall()
    rows.sort(key=lambda row: chosen.index(row["article_id"]))
    for row in rows:
        row["reason"] = template_reason(row, used, sources.get(row["article_id"]))

    missing = typed_words(wanted.missing, messages)
    if missing:
        notes.append(f"This shop has nothing listed as {join([f'“{w}”' for w in missing], 'or')}.")
    if MONEY.search(messages[-1]):
        notes.append("Prices here are in points and not in real money, so I cannot use that amount. "
                     "You can ask for a lower, middle or higher price, or for “under 30 points”.")
    style = typed_words(tuple(wanted.style.split()), messages)
    if style and reading.clear and not encoder.knows_meaning and not any("product text mentions" in row["reason"] for row in rows):
        notes.append(f"No product text here mentions {join([f'“{w}”' for w in style[:3]], 'or')}, so that part is a guess.")
    if not reading.clear:
        opening = "I am not sure what you want, so these are my best guesses." if personal else \
            "I am not sure what you want, so these are popular this week."
    else:
        about = describe(used, reading, vocabulary)
        count = "This is the only one" if len(rows) == 1 else f"These {len(rows)} fit best" if len(rows) == SHOWN else f"I found {len(rows)}"
        opening = f"{count} ({about})." if about else f"{count}."
    return Answer(" ".join([opening, *notes]), rows), used


def word_reasons(llm: LanguageModel | None, messages: list[str], articles: list[dict], vocabulary: Vocabulary) -> float:
    """Let the language model reword the reasons, where it may see products. Anything doubtful keeps its template."""
    if not llm or not llm.may_see_products or not articles:
        return 0.0
    facts = [{name: a[name] for name in ("article_id", "name", "type", "colour", "pattern", "description")} for a in articles]
    try:
        reasons, cost = llm.reasons(messages[-MESSAGES_READ:], facts)
    except LanguageProblem:
        return 0.0
    for article in articles:
        reason = reasons.get(article["article_id"])
        if reason and is_trusted(reason, article, vocabulary):
            article["reason"] = reason
    return cost


def load_vocabulary(db) -> Vocabulary:
    rows = lambda query: [tuple(row.values()) for row in db.execute(query).fetchall()]
    return Vocabulary(
        rows("SELECT product_type_id, name FROM product_types t WHERE EXISTS (SELECT 1 FROM products p WHERE p.product_type_id = t.product_type_id)"),
        rows("SELECT colour_id, name FROM colours c WHERE EXISTS (SELECT 1 FROM articles a WHERE a.colour_id = c.colour_id)"),
        rows("SELECT department_id, section FROM departments"))
