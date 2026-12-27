"""Commands: python -m stylerank {init,demo,prepare,setup,load,check,refresh,add-user,embed,find,train,evaluate,picks,add-key,ask,chats,experiments,request-test,build-public,online,serve}"""
import argparse
import getpass
import os
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from . import config
from .database import connect, create_schema, load, refresh_views, summary
from .demo_data import write_demo
from .prepare import prepare


def show(values: dict) -> None:
    for name, value in values.items():
        label = name.replace("_", " ").capitalize()
        print(f"  {label:<30}{value:,}" if isinstance(value, int) else f"  {label:<30}{value}")


def add_user(conn, email: str, role: str) -> None:
    from .api.security import check_new_account, hash_password
    password = getpass.getpass("Password (10 characters or more): ")
    if password != getpass.getpass("Same password again: "):
        raise SystemExit("The passwords do not match.")
    try:
        email = check_new_account(email, password)
    except ValueError as error:
        raise SystemExit(str(error))
    made = conn.execute("""INSERT INTO users (email, password_hash, role) VALUES (%s, %s, %s)
                           ON CONFLICT (email) DO NOTHING RETURNING user_id""",
                        (email, hash_password(password), role)).fetchone()
    if not made:
        raise SystemExit(f"{email} already has an account.")
    print(f"Created {role} account for {email}.")


def train_ranker(conn) -> None:
    from .evaluation import WEEKS, activate
    from .ranking import train
    model = train(config.PROCESSED_DIR, WEEKS["tuning"][0])
    model.save(config.MODEL_DIR)
    activate(conn, "ranking", model.name, model.settings, model.trained_through)
    print("What the model uses most:")
    for name, share in model.importance()[:10]:
        print(f"  {name:<22}{share:.0%}")
    print("The ranking model is trained and live. Restart the shop to use it, and run evaluate to score it.")


def show_picks(conn, customer: int) -> None:
    from .api.picks import PickService
    service = PickService(config.PROCESSED_DIR, config.MODEL_DIR)
    if not service.load():
        raise SystemExit("There is no trained model for this data yet. Run the train step first.")
    describe = """SELECT p.name || ', ' || c.name FROM articles a JOIN products p USING (product_id)
                  JOIN colours c USING (colour_id) WHERE a.article_id = %s"""
    bought = conn.execute("""SELECT i.article_id, o.placed_at, i.quantity, i.unit_price::float8 FROM orders o
        JOIN order_items i USING (order_id) WHERE o.user_id = %s AND o.status <> 'cancelled'
        ORDER BY o.placed_at DESC, i.article_id""", (customer,)).fetchall()
    if not bought:
        raise SystemExit(f"Customer {customer} has bought nothing, or does not exist.")
    print("Bought most recently:")
    for article_id, when, *_ in bought[:8]:
        print(f"  {when:%d %b %Y}  {conn.execute(describe, (article_id,)).fetchone()[0]}")
    print("\nPicks:")
    for article_id, reason in service.picks(customer, bought)[:12]:
        print(f"  {conn.execute(describe, (article_id,)).fetchone()[0]:<45}{reason}")


def add_key() -> None:
    """Save a Gemini key and try it. The key is never shown."""
    from .language import Gemini, LanguageModel, LanguageProblem
    print("Paste your Gemini API key, then press Enter. Nothing appears while you paste. That is normal.")
    key = getpass.getpass("Key: ").strip()
    if not 20 <= len(key) <= 200 or not key.isascii() or any(c.isspace() for c in key):
        raise SystemExit("That does not look like a key. Copy it again from https://aistudio.google.com/apikey")
    os.environ["GEMINI_API_KEY"] = key
    model = Gemini()
    model._client.timeout = 20
    try:
        reading, _ = LanguageModel(model, may_see_products=False).read(["something smart for a summer wedding, not too expensive"])
    except LanguageProblem as problem:
        raise SystemExit(f"The key was not saved, because the test did not work.\n{problem}")
    config.save_settings({"LLM": "gemini", "GEMINI_API_KEY": key})
    print(f"It works. The model read the test request as: {reading.style}")
    print("The key is saved in .env. Restart the shop to use it.")


def ask(conn, messages: list[str]) -> None:
    """Try the assistant without signing in. Nothing is saved."""
    from psycopg.rows import dict_row

    from . import assistant, language
    from .embeddings import live_model_name
    encoder = assistant.Encoder()
    encoder.load(live_model_name(conn))
    conn.row_factory = dict_row

    @contextmanager
    def open_db():
        with conn.transaction():
            yield conn
    vocabulary = assistant.load_vocabulary(conn)
    understood = assistant.understand(messages, vocabulary, language.from_settings())
    answer, _ = assistant.find(open_db, messages, understood, vocabulary, encoder, None, [], False)
    print(f"Read by {understood.reader}: {understood.wanted.as_dict()}\n\n{answer.text}")
    for a in answer.articles:
        print(f"  {a['name']}, {a['colour']}, {a['price'] * 1000:.1f} pts\n      {a['reason']}")


def check_chats(conn) -> None:
    from .chats import check_assistant
    prepare_server(conn)
    report = check_assistant(conn)
    print(f"Chats                            {report.chats}, read by {', '.join(f'{k} ({n})' for k, n in report.readers.items())}")
    print(f"Articles shown                   {report.articles:,}")
    print(f"Invented products or claims      {len(report.invented)}   (pass mark: 0)")
    share = report.limits_kept / max(report.limits_checked, 1)
    print(f"Picks that respect every limit   {share:.1%}   (pass mark: 95%)")
    print(f"Slowest 5% took longer than      {report.slowest:.2f} s   (pass mark: 1 s without a language model, 5 s with one)")
    for line in (report.invented + report.broken)[:20]:
        print(f"  {line}")
    if report.invented:
        raise SystemExit("The assistant did not pass.")


def run_request_test(conn, raters: int, anyway: bool) -> None:
    """Do whatever comes next: make the first answers, choose the weight, make the final answers, or score."""
    from psycopg.rows import dict_row

    from . import assistant, language, request_test
    from .api.picks import PickService
    from .embeddings import live_model_name
    folder = request_test.Folder()
    model = live_model_name(conn)
    conn.commit()
    conn.autocommit, conn.row_factory = True, dict_row

    @contextmanager
    def open_db():
        with conn.transaction():
            yield conn

    def make(split: str, weight: float | None) -> None:
        encoder, picks = assistant.Encoder(), PickService(config.PROCESSED_DIR, config.MODEL_DIR)
        encoder.load(model)
        if not picks.load():
            raise SystemExit("Train the ranking model first.")
        if not encoder.knows_meaning and not anyway:
            raise SystemExit("The shop still uses the simple word matching. Rating it would waste your time, so run better_matching.bat first.\n"
                             "To go on without it, add --anyway.")
        made = request_test.make(open_db, split, encoder, language.from_settings(), picks, weight)
        folder.write(split, made)
        print(f"{len(made['requests'])} requests are ready, with {len(request_test.pairs(made))} articles to rate.")
        print("Open the shop, sign in as an analyst or admin, and open the Rate page.")

    if not folder.stage:
        return make("tuning", None)
    done = request_test.finished(folder)
    if len(done) < raters:
        print(f"Finished so far: {len(done)} of {raters} people, for the {folder.stage} requests.")
        print("Everybody needs an account of their own. Open the Rate page to go on, then run this again.")
        return
    if folder.stage == "tuning":
        weight, means = request_test.best_weight(folder, done[:raters])
        print("NDCG@5 on the tuning requests, by how much the request counts:")
        for w, mean in means.items():
            print(f"  {w:.0%}  {mean:.3f}{'   chosen' if w == weight else ''}")
        return make("test", weight)
    text = request_test.report(folder, conn, done[:raters])
    path = config.ROOT / "docs" / "REQUEST_TEST.md"
    path.write_text(text, encoding="utf-8")
    print(text + f"Saved in docs/{path.name}.")


def prepare_server(conn) -> None:
    """Bring the API's database account and the list of assistant models up to date."""
    from . import language
    from .database import create_api_account, has_tables
    from .evaluation import activate
    if not has_tables(conn):
        raise SystemExit("The database is empty. Run start_here.bat, or the setup and load steps.")
    create_api_account(conn)
    conn.commit()
    llm = language.from_settings()
    activate(conn, "assistant", "words", {"method": "word matching"}, None)
    if llm:
        activate(conn, "assistant", llm.name, {"may_see_products": llm.may_see_products}, None)
    print(f"The assistant reads requests with {llm.name if llm else 'word matching. No language model is set'}.")


def evaluate(conn, final: bool) -> None:
    from datetime import timedelta

    from .baselines import BASELINES, BEST_BASELINE
    from .candidates import Candidates
    from .evaluation import WEEKS, already_scored, compare, compare_candidates, store, test_set_name
    from .history import data_info
    from .ranking import Ranker, train
    week = "final" if final else "tuning"
    test_set = test_set_name(config.PROCESSED_DIR, week)
    if final and already_scored(conn, test_set):
        raise SystemExit("The final week is already scored. Scoring it again and again would make it a second tuning week.")
    last_day = WEEKS[week][0] - timedelta(days=1)
    models = list(BASELINES)
    ranker = Ranker.load(config.MODEL_DIR)
    if ranker and ranker.data != data_info(config.PROCESSED_DIR):
        print("The saved ranking model was trained on other data, so it is left out. Run the train step to update it.\n")
        ranker = None
    if final:
        if not ranker:
            raise SystemExit("Train the ranking model first. The final week can be scored only once.")
        # Settings stay as chosen on earlier weeks. Only the training data moves forward to 15 September.
        ranker = train(config.PROCESSED_DIR, WEEKS[week][0], ranker.rounds, candidates=ranker.candidates)
    if ranker:
        models.append(ranker)
    results = compare(models, config.PROCESSED_DIR, week, BEST_BASELINE)
    candidates = ranker.candidates if ranker else Candidates()
    found = compare_candidates(candidates, config.PROCESSED_DIR, week)
    with conn.transaction():
        store(conn, "ranking", {m.name: m.settings for m in models}, results, test_set, last_day)
        store(conn, "retrieval", {r.model: candidates.settings for r in found}, found, test_set, last_day)
    conn.commit()
    results += found
    everyone = [r for r in results if r.group == "all"]
    print(f"{test_set}\n{everyone[0].customers:,} of them bought something that week.\n")
    for metric in dict.fromkeys(r.metric for r in everyone):
        print(metric)
        for r in sorted((r for r in everyone if r.metric == metric), key=lambda r: -r.value):
            print(f"  {r.model:<16}{r.value:>9.5f}   95% interval {r.low:.5f} to {r.high:.5f}")
    if test_set.startswith("MADE-UP"):
        print("\nThis is made-up data. It only shows that the scoring runs. Never report these numbers.")


def embed(conn, quick: bool) -> None:
    from .embeddings import FashionSigLIP, SharedWords, VectorStore, article_texts, embed_texts, save_vectors
    texts = article_texts(conn)
    conn.commit()  # nothing stays locked during the long part
    if not texts:
        raise SystemExit("There are no articles yet. Run the load step first.")
    model = SharedWords() if quick else FashionSigLIP()
    store = VectorStore(config.VECTOR_DIR, model.name)
    embed_texts(model, list(texts.values()), store)
    print("Saving to the database and building the index ...")
    save_vectors(conn, model.name, texts, store)
    print(f"{len(texts):,} articles can now be found by meaning, using {model.name}.")


def find_by_meaning(conn, words: str) -> None:
    from .embeddings import MODELS, find, live_model_name
    model = MODELS[live_model_name(conn)]()
    print(f"Using {model.name}")
    for article_id, name, colour, section, similarity in find(conn, model.encode([words])[0]):
        print(f"  {similarity:.3f}  {article_id}  {name}, {colour} ({section})")


def main() -> None:
    parser = argparse.ArgumentParser(prog="stylerank")
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("init", help="create .env with random passwords")
    steps.add_parser("demo", help="write small made-up data in the H&M format")
    p = steps.add_parser("prepare", help="sample and clean the raw files")
    p.add_argument("--demo", action="store_true", help="use the made-up data")
    p.add_argument("--raw", type=Path, help="folder with the three H&M files (default data/raw)")
    p.add_argument("--customers", type=int, default=100_000)
    p.add_argument("--seed", type=int, default=42)
    s = steps.add_parser("setup", help="create the tables, triggers, views and access rules")
    s.add_argument("--reset", action="store_true", help="ERASE everything in the database first")
    steps.add_parser("load", help="copy the prepared data into the database")
    steps.add_parser("check", help="show what is in the database")
    steps.add_parser("refresh", help="update price bands and search after changing prices")
    a = steps.add_parser("add-user", help="create an account with any role, such as the first admin")
    a.add_argument("email")
    a.add_argument("--role", default="shopper", choices=["shopper", "merchandiser", "analyst", "admin"])
    b = steps.add_parser("embed", help="turn product text into vectors, for search by meaning")
    b.add_argument("--quick", action="store_true", help="use a simple stand-in that needs no download")
    f = steps.add_parser("find", help="search by meaning, such as: find \"smart summer wedding outfit\"")
    f.add_argument("words")
    steps.add_parser("train", help="train the ranking model on six weeks of purchases")
    k = steps.add_parser("picks", help="show what the model picks for one customer")
    k.add_argument("customer", type=int)
    steps.add_parser("add-key", help="use Google's Gemini to read requests. Asks for your API key")
    q = steps.add_parser("ask", help="try the assistant, such as: ask \"a linen shirt for summer\" \"cheaper\"")
    q.add_argument("messages", nargs="+")
    steps.add_parser("chats", help="run 100 scripted chats that try to make the assistant invent things")
    steps.add_parser("experiments", help="time the database design choices, and let 200 shoppers buy at once")
    e = steps.add_parser("evaluate", help="score the recommenders on the tuning week")
    e.add_argument("--final", action="store_true", help="score the final test week. Do this once, at the very end")
    t = steps.add_parser("request-test", help="the 80-request test: does whatever step comes next")
    t.add_argument("--raters", type=int, default=2, choices=[1, 2])
    t.add_argument("--anyway", action="store_true", help="go on with the simple word matching")
    steps.add_parser("build-public", help="prepare the invented catalogue for the public site")
    steps.add_parser("online", help="run the public site. The Docker image uses this")
    steps.add_parser("serve", help="run the shop at http://127.0.0.1:8000")
    args = parser.parse_args()

    if args.step == "init":
        added = config.write_env_file()
        print(f"Added to .env: {', '.join(added)}" if added else ".env already has every setting.")
    elif args.step == "serve":
        import uvicorn
        with connect() as conn:
            prepare_server(conn)
        uvicorn.run("stylerank.api:create_app", factory=True, host="127.0.0.1", port=8000)
    elif args.step == "build-public":
        from .online import build_public
        build_public()
    elif args.step == "online":
        import uvicorn

        from .online import start_public, tidy_every_day
        start_public()
        with connect() as conn:
            prepare_server(conn)
        tidy_every_day()
        uvicorn.run("stylerank.api:create_app", factory=True, host="0.0.0.0", port=int(os.getenv("PORT", "8000")), server_header=False)
    elif args.step == "add-key":
        add_key()
    elif args.step == "demo":
        write_demo(config.DEMO_DIR)
        print(f"Made-up data written to {config.DEMO_DIR}")
    elif args.step == "prepare":
        raw = args.raw or (config.DEMO_DIR if args.demo else config.RAW_DIR)
        print(f"Reading {raw} ...")
        try:
            report = prepare(raw, config.PROCESSED_DIR, args.customers, args.seed)
        except (FileNotFoundError, ValueError) as error:
            raise SystemExit(str(error))
        show(asdict(report))
        if not args.demo and report.test_week_customers < config.MIN_TEST_CUSTOMERS:
            print(f"  Warning: under {config.MIN_TEST_CUSTOMERS:,} test-week customers. "
                  "Run again with a larger --customers.")
    else:
        with connect() as conn:
            if args.step == "setup":
                create_schema(conn, reset=args.reset)
                print("Database is ready.")
            elif args.step == "load":
                show(load(conn, config.PROCESSED_DIR))
            elif args.step == "refresh":
                refresh_views(conn, trending=False)
                print("Price bands and search are up to date.")
            elif args.step == "embed":
                embed(conn, args.quick)
            elif args.step == "find":
                find_by_meaning(conn, args.words)
            elif args.step == "train":
                train_ranker(conn)
            elif args.step == "picks":
                show_picks(conn, args.customer)
            elif args.step == "ask":
                ask(conn, args.messages)
            elif args.step == "chats":
                check_chats(conn)
            elif args.step == "request-test":
                run_request_test(conn, args.raters, args.anyway)
            elif args.step == "experiments":
                from .experiments import run
                run(conn, config.ROOT / "docs")
            elif args.step == "evaluate":
                evaluate(conn, args.final)
            elif args.step == "add-user":
                add_user(conn, args.email, args.role)
            else:
                show(summary(conn))


if __name__ == "__main__":
    main()
