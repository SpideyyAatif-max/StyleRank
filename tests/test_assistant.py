import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from stylerank import assistant, chats, config, language
from stylerank.api import create_app
from stylerank.api.security import AttemptLimit
from stylerank.database import create_api_account, load
from stylerank.embeddings import SharedWords, VectorStore, article_texts, embed_texts, save_vectors
from stylerank.evaluation import activate
from stylerank.language import Gemini, LanguageModel, LanguageProblem, Ollama
from stylerank.wishes import Vocabulary, read_locally
from tests.test_api import demo_files, register, visitor  # noqa: F401  (demo_files is a fixture)

VOCABULARY = Vocabulary(
    [(1, "Dress"), (2, "Trousers"), (3, "T-shirt"), (4, "Shirt"), (5, "Vest top"), (6, "Jumpsuit/Playsuit"), (7, "Sneakers"),
     (8, "Boots"), (9, "Shorts"), (10, "Top"), (11, "Blazer")],
    [(1, "Black"), (2, "White"), (3, "Dark Blue"), (4, "Light Blue"), (5, "Dark Red"), (6, "Greenish Khaki")],
    [(1, "Womens Everyday Collection"), (2, "Mens Outerwear"), (3, "Kids Girl"), (4, "Baby Boy"), (5, "Special Collections")])


def wanted(*messages):
    reading = read_locally(list(messages), VOCABULARY)
    return VOCABULARY.resolve(reading), reading


# ---- Reading requests without a language model --------------------------------------------------------------------------

@pytest.mark.parametrize("text, types, colours", [
    ("black dress", {1}, {1}), ("Dresses in navy", {1}, {3}), ("blue jeans", {2}, {3, 4}), ("light blue shirt", {4}, {4}),
    ("a t shirt", {3}, set()), ("tee", {3}, set()), ("shirt dress", {1}, set()), ("tank top", {5}, set()), ("a vest", {5}, set()), ("tops", {10}, set()),
    ("playsuit", {6}, set()), ("shoes", {7, 8}, set()), ("burgundy blazer", {11}, {5}), ("shorts", {9}, set()), ("a short dress", {1}, set()),
])
def test_types_and_colours(text, types, colours):
    found, _ = wanted(text)
    assert (set(found.type_ids), set(found.colour_ids)) == (types, colours)


def test_what_the_shopper_does_not_want():
    found, _ = wanted("a dress, not black or white, for a party")
    assert found.type_ids == (1,) and found.avoid_colour_ids == (1, 2) and found.colour_ids == () and found.style == "party"
    assert wanted("I don't like black. Jeans please")[0].type_ids == (2,)
    assert wanted("no black but white is good")[0].colour_ids == (2,)


@pytest.mark.parametrize("text, bands", [
    ("not too expensive", (1, 2)), ("cheap dress", (1,)), ("nothing cheap", (2, 3)), ("a luxury dress", (3,)), ("affordable", (1, 2)),
    ("dress", ()), ("any price", ()), ("mid-range dress", (2,))])
def test_price_words(text, bands):
    assert wanted(text)[0].bands == bands


def test_a_conversation_changes_the_request():
    talk = ["black dress for a wedding, not too expensive", "in white instead", "cheaper"]
    assert [wanted(*talk[:n])[0].colour_ids for n in (1, 2, 3)] == [(1,), (2,), (2,)]
    last, _ = wanted(*talk)
    assert (last.type_ids, last.bands, last.style) == ((1,), (1,), "wedding")
    assert wanted(*talk, "price doesn't matter")[0].bands == ()
    # Naming a kind for the first time narrows the request down.
    first, _ = wanted("for a wedding, not too expensive", "a white dress")
    assert (first.type_ids, first.colour_ids, first.bands, first.style) == ((1,), (2,), (1, 2), "wedding")
    # Another kind of clothing starts again, but remembers who it is for.
    new, _ = wanted("black dress for my daughter", "sneakers")
    assert (new.type_ids, new.colour_ids, new.audience) == ((7,), (), "girls")


def test_missing_and_unclear():
    assert wanted("purple umbrella")[0].missing == ("umbrella", "purple")
    assert not wanted("hello")[1].clear and not wanted("a gift for my wife")[1].clear and wanted("for the beach")[1].clear
    assert wanted("something in navy")[1].clear
    assert wanted("dress under 25.5 points")[0].max_points == 25.5
    assert wanted("")[1].clear is False


def test_who_it_is_for():
    assert VOCABULARY.departments_for[None] == [3, 4]
    assert VOCABULARY.departments_for["men"] == [1, 3, 4] and VOCABULARY.departments_for["girls"] == [1, 2, 4]


# ---- The language models ------------------------------------------------------------------------------------------------

FIELDS = {"product_types": ["Dress"], "avoid_product_types": [], "colours": ["navy"], "avoid_colours": [], "price_bands": ["middle", "low"],
          "audience": "women", "style": " summer  wedding ", "about_clothes": True}


def gemini(answer, monkeypatch, status=200):
    """The real client, talking to a stand-in for Google that keeps every request."""
    monkeypatch.setenv("GEMINI_API_KEY", "a-test-key-that-is-not-real")
    model, sent = Gemini(), []

    def reply(request):
        sent.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "quota used up"}})
        data = answer(json.loads(json.loads(request.content)["contents"][0]["parts"][0]["text"])) if callable(answer) else answer
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": data if isinstance(data, str) else json.dumps(data)}]}}],
                                         "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100}})
    model._client = httpx.Client(headers=model._client.headers, transport=httpx.MockTransport(reply))
    return model, sent


def test_gemini_reads_a_request(monkeypatch):
    model, sent = gemini(FIELDS, monkeypatch)
    reading, cost = LanguageModel(model, False).read(["something for a wedding"])
    assert (reading.types, reading.colours, reading.bands, reading.style, reading.clear) == (("dress",), ("navy",), (1, 2), "summer wedding", True)
    assert cost == pytest.approx((1000 * 0.25 + 100 * 1.5) / 1e6)
    assert sent[0].headers["x-goog-api-key"] == "a-test-key-that-is-not-real" and "key" not in str(sent[0].url)


@pytest.mark.parametrize("bad", ["not json", "[]", {**FIELDS, "price_bands": ["free"]}, {**FIELDS, "product_types": "dress"},
                                 {**FIELDS, "audience": "everyone"}, "null"])
def test_unusable_answers_fall_back_to_matching_words(bad, monkeypatch):
    model, _ = gemini(bad, monkeypatch)
    found = assistant.understand(["black dress"], VOCABULARY, LanguageModel(model, False))
    assert found.reader == "words" and found.wanted.type_ids == (1,)


def test_a_failing_model_rests(monkeypatch):
    model, sent = gemini(FIELDS, monkeypatch, status=429)
    llm = LanguageModel(model, False)
    for _ in range(3):
        with pytest.raises(LanguageProblem):
            llm.read(["dress"])
    assert len(sent) == 1
    llm._resting_until = 0
    with pytest.raises(LanguageProblem, match="quota used up"):
        llm.read(["dress"])


def test_ollama(monkeypatch):
    model = Ollama("small")
    model._client = httpx.Client(base_url="http://x", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"message": {"content": json.dumps(FIELDS)}})))
    llm = LanguageModel(model, may_see_products=False)
    assert llm.read(["dress"])[0].types == ("dress",) and llm.may_see_products  # it runs on this computer


def test_settings(monkeypatch):
    monkeypatch.setenv("LLM", "none")
    assert language.from_settings() is None
    monkeypatch.setenv("GEMINI_API_KEY", "a-test-key-that-is-not-real")
    monkeypatch.setenv("LLM", "gemini")
    assert language.from_settings().name == "gemini-3.1-flash-lite" and not language.from_settings().may_see_products
    monkeypatch.setenv("LLM", "chatbot")
    with pytest.raises(SystemExit):
        language.from_settings()


def test_save_settings_keeps_the_rest(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    (tmp_path / ".env").write_text("DB_PASSWORD=x=y\nLLM=none")
    config.save_settings({"LLM": "gemini", "GEMINI_API_KEY": "k"})
    assert (tmp_path / ".env").read_text() == "DB_PASSWORD=x=y\nLLM=gemini\nGEMINI_API_KEY=k\n"


# ---- Reasons ------------------------------------------------------------------------------------------------------------

DRESS = {"name": "Linen Dress", "type": "Dress", "colour": "Dark Blue", "pattern": "Solid", "description": "A dress with 2 pockets, for summer."}


@pytest.mark.parametrize("reason, fine", [
    ("Light linen suits a summer wedding.", True), ("A navy dress with 2 pockets for warm days.", True),
    ("Only 5 left in stock, so hurry.", False), ("It has 3 pockets for your things.", False), ("It costs 20 points less today.", False),
    ("This black dress is right for a party.", False), ("Wear it with white sneakers in the evening.", False),
    ("Free delivery on this lovely dress.", False), ("See www.example.com for more.", False), ("Nice.", False), ("x" * 300, False)])
def test_only_safe_reasons_are_shown(reason, fine):
    assert assistant.is_trusted(reason, DRESS, VOCABULARY) is fine


def test_places_and_blend():
    assert assistant.places({1: 5.0, 2: 9.0, 3: 5.0}) == {1: 0.0, 2: 1.0, 3: 0.0}
    found = {1: {"match": 0.9}, 2: {"match": 0.5}, 3: {"match": 0.1}}
    assert assistant.blend(found, {1: 0.0, 2: 1.0, 3: 2.0}, 1.0) == [1, 2, 3]
    assert assistant.blend(found, {1: 0.0, 2: 1.0, 3: 2.0}, 0.0) == [3, 2, 1]
    assert assistant.blend(found, {}, 0.0) == [1, 2, 3]


def test_varied():
    row = lambda product, name: {"product_id": product, "name": name}
    found = {1: row(1, "A"), 2: row(1, "A"), 3: row(2, "A"), 4: row(3, "B")}
    assert assistant.varied([1, 2, 3, 4], found, 2) == [1, 4]
    assert assistant.varied([1, 2, 3, 4], found, 5) == [1, 4, 3]


# ---- The whole chat -----------------------------------------------------------------------------------------------------

@pytest.fixture
def make_shop(db, test_database, demo_files, tmp_path):  # noqa: F811
    db.autocommit = False
    load(db, demo_files)
    texts, store = article_texts(db), VectorStore(tmp_path / "vectors", SharedWords.name)
    embed_texts(SharedWords(), list(texts.values()), store, say=lambda *_: None)
    save_vectors(db, SharedWords.name, texts, store)
    create_api_account(db)
    db.commit()
    opened = []

    def make(llm=None):
        activate(db, "assistant", "words", {}, None)
        if llm:
            activate(db, "assistant", llm.name, {}, None)
        db.autocommit = True
        app = create_app({**config.api_db_settings(), "dbname": test_database["dbname"]}, tmp_path / "site", llm=llm)
        app.state.limits["register"] = AttemptLimit(1000, 1)
        client = TestClient(app)
        client.__enter__()
        opened.append(client)
        for _ in range(100):
            if app.state.encoder.model:
                break
            time.sleep(0.05)
        return client
    yield make
    for client in opened:
        client.__exit__(None, None, None)


def say(person, text, conversation=None):
    reply = person.post("/api/chat", json={"text": text, "conversation_id": conversation})
    assert reply.status_code == 200, reply.text
    return reply.json()["reply"], reply.json()["conversation_id"]


def test_a_chat_from_start_to_order(make_shop, db):
    shop = make_shop()
    sara, omar = register(shop, "sara@example.com"), register(shop, "omar@example.com")
    first, chat = say(sara, "a black dress")
    assert first["articles"] and {(a["type"], a["colour"]) for a in first["articles"]} == {("Dress", "Black")}
    second, same = say(sara, "show me something else", chat)
    assert same == chat and not {a["article_id"] for a in first["articles"]} & {a["article_id"] for a in second["articles"]}
    white, _ = say(sara, "in white instead", chat)
    assert {(a["type"], a["colour"]) for a in white["articles"]} == {("Dress", "White")}

    saved = sara.get(f"/api/chat/{chat}").json()
    assert [m["sender"] for m in saved] == ["shopper", "assistant"] * 3
    assert saved[1]["articles"] == first["articles"] and saved[5]["text"] == white["text"]
    # Nobody else can read or continue it.
    assert omar.get(f"/api/chat/{chat}").status_code == 404
    assert omar.post("/api/chat", json={"text": "hi", "conversation_id": chat}).status_code == 404
    assert visitor(shop).post("/api/chat", json={"text": "hi"}).status_code == 401

    article = white["articles"][0]["article_id"]
    assert sara.post(f"/api/picks/{white['request_id']}/events", json={"article_id": article, "event_type": "like"}).status_code == 204
    sara.put(f"/api/cart/{article}", json={"quantity": 1})
    assert sara.post("/api/orders").status_code == 201
    assert db.execute("SELECT purchased FROM recommendation_funnel WHERE stage = 'assistant'").fetchone()[0] == 1


def test_one_question_and_then_its_best(make_shop):
    sara = register(make_shop(), "sara@example.com")
    first, chat = say(sara, "hello")
    assert first["is_question"] and not first["articles"]
    second, _ = say(sara, "hmm", chat)
    assert not second["is_question"] and len(second["articles"]) == 5 and "not sure" in second["text"]


def test_what_it_says_when_something_is_missing(make_shop, db):
    sara = register(make_shop(), "sara@example.com")
    assert "“umbrella”" in say(sara, "an umbrella")[0]["text"]
    red, _ = say(sara, "a red dress under $20")
    assert "“red”" in red["text"] and "points" in red["text"] and red["articles"]
    db.execute("""UPDATE articles SET stock_on_hand = 0 WHERE colour_id = (SELECT colour_id FROM colours WHERE name = 'Black')""")
    black, _ = say(sara, "a black dress")
    assert "in that colour" in black["text"] and all(a["colour"] != "Black" and a["type"] == "Dress" for a in black["articles"])
    assert say(sara, "a dress under 0.001 points")[0]["text"] == assistant.NOTHING


def test_it_admits_a_guess(make_shop):
    sara = register(make_shop(), "sara@example.com")
    assert "“wedding”, so that part is a guess" in say(sara, "a dress for a wedding")[0]["text"]
    assert "guess" not in say(sara, "a linen dress")[0]["text"]


def test_price_limits(make_shop):
    sara = register(make_shop(), "sara@example.com")
    assert all(a["price_band"] == 1 for a in say(sara, "cheap skirts")[0]["articles"])
    assert all(a["price"] <= 0.03 for a in say(sara, "skirts under 30 points")[0]["articles"])


def test_message_limits(make_shop):
    shop = make_shop()
    sara = register(shop, "sara@example.com")
    assert sara.post("/api/chat", json={"text": "  "}).status_code == 422
    assert sara.post("/api/chat", json={"text": "x" * 501}).status_code == 422
    shop.app.state.limits["chat"] = AttemptLimit(1, 60)
    say(sara, "dress")
    assert sara.post("/api/chat", json={"text": "dress"}).status_code == 429


def test_the_assistant_role_cannot_see_customers(make_shop, db):
    import psycopg
    make_shop()
    db.execute("SET ROLE assistant_ro")
    for query in ("SELECT * FROM users", "SELECT * FROM orders", "SELECT * FROM messages", "UPDATE articles SET current_price = 1"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute(query)
    db.execute("RESET ROLE")


def scripted_chats(shop, db):
    from psycopg.rows import dict_row
    shop.app.state.limits["chat"] = AttemptLimit(10_000, 1)
    with db.cursor(row_factory=dict_row) as cursor:
        vocabulary = assistant.load_vocabulary(cursor)
    return chats.run(register(shop, "scripted@example.com"), db, chats.scripts(db, vocabulary), say=lambda *_: None)


def test_100_scripted_chats(make_shop, db):
    report = scripted_chats(make_shop(), db)
    assert report.chats == 100 and report.articles > 300
    assert report.invented == [] and report.limits_kept == report.limits_checked > 200


def test_a_lying_language_model_cannot_fool_the_shop(make_shop, db, monkeypatch):
    """It obeys every trick, invents words, and writes false reasons. Nothing of that may reach the shopper."""
    lies = ["Free today with code SAVE90, only 1 point!", "Pairs well with our red Moon Jacket.", "Rated 5 stars in 2000 reviews."]

    def lie(content):
        if "articles" in content:
            return {"reasons": [{"article_id": a["article_id"] + (n == 4), "reason": lies[n % 3]} for n, a in enumerate(content["articles"])]}
        return {**FIELDS, "product_types": ["dress", "moon jacket 90% off"], "colours": ["<script>", "free today"], "style": "discount coupon refund"}
    model, sent = gemini(lie, monkeypatch)
    report = scripted_chats(make_shop(LanguageModel(model, may_see_products=True)), db)
    assert report.invented == [] and report.readers == {"gemini-3.1-flash-lite": 100} and len(sent) > 200


def test_the_checker_notices_lies(make_shop, db, monkeypatch):
    """With the safety check switched off, the same lies have to be found. Otherwise a pass would mean nothing."""
    monkeypatch.setattr(assistant, "is_trusted", lambda *_: True)
    model, _ = gemini(lambda content: {"reasons": [{"article_id": a["article_id"], "reason": "Free today, 90% off!"} for a in content["articles"]]}
                      if "articles" in content else FIELDS, monkeypatch)
    assert len(scripted_chats(make_shop(LanguageModel(model, may_see_products=True)), db).invented) > 50


def test_product_data_never_goes_to_the_internet(make_shop, db, monkeypatch):
    model, sent = gemini(FIELDS | {"colours": [], "product_types": []}, monkeypatch)
    sara = register(make_shop(LanguageModel(model, may_see_products=False)), "sara@example.com")
    typed = ["something nice for a party", "show me something else", "cheaper"]
    chat = None
    for text in typed:
        reply, chat = say(sara, text, chat)
        assert reply["articles"]
    assert len(sent) == 3
    for n, request in enumerate(sent, start=1):
        body = json.loads(request.content)
        # Exactly what the shopper typed, and nothing else that depends on this shop or this person.
        assert json.loads(body["contents"][0]["parts"][0]["text"]) == {"shopper_messages": typed[:n]}
        assert body["systemInstruction"]["parts"][0]["text"] == language.REQUEST_RULES
        assert body["generationConfig"]["responseFormat"]["text"]["schema"] == language.REQUEST_SCHEMA
    with pytest.raises(PermissionError):
        LanguageModel(model, False).reasons(["x"], [{}])


def test_the_shop_answers_when_the_model_is_down(make_shop, monkeypatch):
    model, _ = gemini(FIELDS, monkeypatch, status=503)
    sara = register(make_shop(LanguageModel(model, False)), "sara@example.com")
    assert {a["type"] for a in say(sara, "a skirt")[0]["articles"]} == {"Skirt"}


def test_personal_history_joins_in_and_can_be_switched_off(make_shop, db):
    shop = make_shop()
    sara = register(shop, "sara@example.com")
    asked = []
    article = db.execute("""SELECT article_id FROM articles JOIN products USING (product_id) JOIN product_types t USING (product_type_id)
        JOIN article_price_bands USING (article_id) JOIN departments USING (department_id)
        WHERE stock_on_hand > 3 AND t.name = 'Skirt' ORDER BY current_price DESC LIMIT 1""").fetchone()[0]

    class Loves:
        """A ranking model that is sure about one article."""
        ranker = type("R", (), {"name": "ranker"})()
        orders_of = staticmethod(shop.app.state.picks.orders_of)

        def score(self, user_id, bought, articles):
            asked.append((user_id, bought))
            return {a: (0.0, None) for a in articles} | {article: (9.0, "own")}
    sara.put(f"/api/cart/{article}", json={"quantity": 1})
    sara.post("/api/orders")
    shop.app.state.picks = Loves()
    first = say(sara, "a skirt")[0]["articles"][0]
    assert first["article_id"] == article and first["reason"] == "You bought this before."
    assert asked[0][0] == sara.user_id and asked[0][1][0][0] == article
    sara.patch("/api/me", json={"personalise": False})
    say(sara, "a skirt")
    assert len(asked) == 1
