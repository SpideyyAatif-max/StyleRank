"""The chat: one conversation per shopper, each answer saved with the articles it showed."""
import json
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from .. import assistant
from .access import SignedIn, database
from .catalogue import ARTICLE, ARTICLE_TABLES, ID
from .picks import record_shown

router = APIRouter(prefix="/chat", tags=["assistant"])


class Message(BaseModel):
    text: str = Field(max_length=500)
    conversation_id: ID | None = None

    @field_validator("text")
    @classmethod
    def tidy(cls, text: str) -> str:
        text = " ".join(text.replace("\x00", "").split())
        if not text:
            raise ValueError("Write what you are looking for.")
        return text


def _conversation(db, conversation_id: int) -> list[dict]:
    """Row-level security hides other people's conversations, so those look as if they do not exist."""
    if not db.execute("SELECT 1 FROM conversations WHERE conversation_id = %s", (conversation_id,)).fetchone():
        raise HTTPException(404, "This conversation does not exist.")
    return db.execute("""SELECT message_id, sender, body, parsed_request FROM messages
                         WHERE conversation_id = %s ORDER BY message_id""", (conversation_id,)).fetchall()


@router.post("")
def ask(message: Message, request: Request, user: SignedIn):
    state = request.app.state
    if not state.limits["chat"].allow(str(user.user_id)):
        raise HTTPException(429, "That is a lot of questions. Wait a few minutes, then go on.")
    began = time.monotonic()
    with database(request, "shop_app", user.user_id) as db:
        past = _conversation(db, message.conversation_id) if message.conversation_id else []
        shown = [row["product_id"] for row in db.execute(
            """SELECT DISTINCT a.product_id FROM recommendation_items i JOIN recommendation_requests r USING (request_id)
               JOIN articles a USING (article_id) WHERE r.message_id = ANY (%s)""", ([m["message_id"] for m in past],)).fetchall()]
        bought = state.picks.orders_of(db) if user.personalise and state.picks.ranker else []
    # The assistant looks things up as a role that can read the catalogue and nothing else.
    open_db = lambda: database(request, "assistant_ro")
    with open_db() as db:
        vocabulary = assistant.load_vocabulary(db)
    typed = [m["body"] for m in past if m["sender"] == "shopper"] + [message.text]
    asked = bool(past) and bool((past[-1]["parsed_request"] or {}).get("question"))

    understood = assistant.understand(typed, vocabulary, state.llm)
    score = (lambda articles: state.picks.score(user.user_id, bought, articles)) if bought else None
    answer, used = assistant.find(open_db, typed, understood, vocabulary, state.encoder, score, shown, asked)
    cost = understood.cost_usd + assistant.word_reasons(state.llm, typed, answer.articles, vocabulary)

    with database(request, "shop_app", user.user_id) as db:
        conversation_id = message.conversation_id or db.execute(
            "INSERT INTO conversations (user_id) VALUES (%s) RETURNING conversation_id", (user.user_id,)).fetchone()["conversation_id"]
        add = lambda sender, body, parsed: db.execute(
            "INSERT INTO messages (conversation_id, sender, body, parsed_request) VALUES (%s, %s, %s, %s) RETURNING message_id",
            (conversation_id, sender, body, json.dumps(parsed))).fetchone()["message_id"]
        add("shopper", message.text, {"reader": understood.reader, **understood.wanted.as_dict()})
        message_id = add("assistant", answer.text, {"question": answer.is_question, "used": used.as_dict()})
        request_id = record_shown(db, user.user_id, "assistant", understood.reader, answer.articles, began, message_id, cost)
    return {"conversation_id": conversation_id, "reply": _reply(answer.text, answer.is_question, request_id, answer.articles)}


def _reply(text: str, is_question: bool, request_id: int | None, articles: list[dict]) -> dict:
    hidden = ("description", "section", "trend_rank", "request_id")
    return {"sender": "assistant", "text": text, "is_question": is_question, "request_id": request_id,
            "articles": [{k: v for k, v in a.items() if k not in hidden} for a in articles]}


@router.get("/{conversation_id}")
def conversation(conversation_id: ID, request: Request, user: SignedIn):
    """A whole conversation, with today's prices and stock."""
    with database(request, "shop_app", user.user_id) as db:
        messages = _conversation(db, conversation_id)
        requests = {r["message_id"]: r["request_id"] for r in db.execute(
            "SELECT message_id, request_id FROM recommendation_requests WHERE message_id = ANY (%s)",
            ([m["message_id"] for m in messages],)).fetchall()}
        items = db.execute(f"""SELECT i.request_id, {ARTICLE}, i.reason FROM recommendation_items i
                               JOIN {ARTICLE_TABLES} ON a.article_id = i.article_id
                               WHERE i.request_id = ANY (%s) ORDER BY i.request_id, i.position""", (list(requests.values()),)).fetchall()
    return [{"sender": "shopper", "text": m["body"]} if m["sender"] == "shopper" else
            _reply(m["body"], bool((m["parsed_request"] or {}).get("question")), requests.get(m["message_id"]),
                   [i for i in items if i["request_id"] == requests.get(m["message_id"])]) for m in messages]
