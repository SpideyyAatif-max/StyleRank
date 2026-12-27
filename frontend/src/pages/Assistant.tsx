import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { api, message, type ChatReply, type Said } from "../api";
import { ArticleCard } from "../ArticleCard";

const EXAMPLES = ["Something smart for a summer wedding, not too expensive", "A black dress for work", "Warm sweaters for men, not grey"];
const FOLLOW_UPS = ["Show me something else", "Cheaper", "In black instead"];

export function Assistant() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [said, setSaid] = useState<Said[]>([]);
  const [text, setText] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [problem, setProblem] = useState("");
  // The conversation on the screen. The address changes after the first answer, and must not load it again.
  const current = useRef<string | undefined | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (id === current.current) return;
    current.current = id;
    setSaid([]);
    setProblem("");
    if (!id) return;
    const stop = new AbortController();
    api<Said[]>(`/chat/${id}`, "GET", undefined, stop.signal)
      .then(setSaid)
      .catch((reason) => stop.signal.aborted || setProblem(message(reason)));
    return () => {
      stop.abort();
      current.current = null;
    };
  }, [id]);
  useEffect(() => {
    if (said.length) end.current?.scrollIntoView({ block: "nearest" });
  }, [said, waiting]);

  async function ask(words: string) {
    const question = words.trim();
    if (!question || waiting) return;
    const asked = current.current;
    setText("");
    setProblem("");
    setWaiting(true);
    setSaid((before) => [...before, { sender: "shopper", text: question }]);
    try {
      const answer = await api<ChatReply>("/chat", "POST", { text: question, conversation_id: asked ? Number(asked) : null });
      if (current.current === asked) {
        setSaid((before) => [...before, answer.reply]);
        current.current = String(answer.conversation_id);
        if (!asked) navigate(`/assistant/${answer.conversation_id}`, { replace: true });
      }
    } catch (reason) {
      if (current.current === asked) {
        setSaid((before) => before.slice(0, -1));
        setText(question);
        setProblem(message(reason));
      }
    }
    setWaiting(false);
  }
  // The home page sends its question along in the address. It is asked once, and then leaves the address.
  const asked = useRef(false);
  useEffect(() => {
    const words = params.get("ask");
    if (!words || id || asked.current) return;
    asked.current = true;
    setParams({}, { replace: true });
    ask(words.slice(0, 500));
  });
  const last = said.at(-1);
  const ideas = said.length === 0 && !id ? EXAMPLES : last?.sender === "assistant" && last.articles.length ? FOLLOW_UPS : [];

  return (
    <div className="chat">
      <header>
        <h1>{said.length || id ? "Assistant" : "What are you looking for?"}</h1>
        {said.length > 0 && <button className="plain" onClick={() => navigate("/assistant")}>Start again</button>}
      </header>
      {said.length === 0 && !id && (
        <p className="lead">Say it the way you would to a shop assistant: the occasion, the colour, the budget, what you do not want. You get up to five pieces that are in stock, each with a reason.</p>
      )}
      <ol aria-live="polite">
        {said.map((one, n) => one.sender === "shopper"
          ? <li key={n} className="asked"><span className="unseen">You: </span>{one.text}</li>
          : <Answer key={n} answer={one} />)}
        {waiting && <li className="waiting">Looking through the shop</li>}
      </ol>
      <div ref={end} />
      {problem && <p className="bad" role="alert">{problem}</p>}
      <div className="ask">
      {ideas.length > 0 && !waiting && (
        <p className="ideas">{ideas.map((idea) => <button key={idea} className="quiet" onClick={() => ask(idea)}>{idea}</button>)}</p>
      )}
      <form className="search" onSubmit={(event: FormEvent) => { event.preventDefault(); ask(text); }}>
        <input value={text} maxLength={500} aria-label="Your message" placeholder={said.length ? "Change or add something" : "Something warm for a rainy trip"}
               autoFocus onChange={(event) => setText(event.target.value)} />
        <button disabled={waiting || !text.trim()}>Ask</button>
      </form>
      </div>
    </div>
  );
}

function Answer({ answer }: { answer: Extract<Said, { sender: "assistant" }> }) {
  const [liked, setLiked] = useState<Record<number, "like" | "dislike">>({});
  const send = (article_id: number, event_type: "click" | "like" | "dislike") => {
    if (answer.request_id) api(`/picks/${answer.request_id}/events`, "POST", { article_id, event_type }).catch(() => {});
  };
  return (
    <li className="answer">
      <p><span className="unseen">Assistant: </span>{answer.text}</p>
      {answer.articles.length > 0 && (
        <ul className="grid">
          {answer.articles.map((article, n) => (
            <ArticleCard key={article.article_id} article={article} place={n + 1} reason={article.reason} onOpen={() => send(article.article_id, "click")}>
              <div className="verdict" role="group" aria-label={`Is ${article.name} a good pick?`}>
                {(["like", "dislike"] as const).map((verdict) => (
                  <button key={verdict} className="plain" aria-pressed={liked[article.article_id] === verdict}
                          onClick={() => {
                            if (liked[article.article_id] === verdict) return;
                            setLiked({ ...liked, [article.article_id]: verdict });
                            send(article.article_id, verdict);
                          }}>
                    {verdict === "like" ? "Good pick" : "Not for me"}
                  </button>
                ))}
              </div>
            </ArticleCard>
          ))}
        </ul>
      )}
    </li>
  );
}
