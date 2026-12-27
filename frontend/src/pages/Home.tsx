import { useMemo, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";
import { api, message, type Article, type ArticlePage, type FilterChoices, type Picks, type User } from "../api";
import { ArticleCard } from "../ArticleCard";
import { Tile, type Look } from "../Garment";
import { Rail } from "../Rail";
import { useSession } from "../session";
import { useLoad } from "../useLoad";

// Each occasion is a search in the product texts. "or" is part of the search language.
const OCCASIONS: [string, string][] = [
  ["Summer wedding", "wedding or satin or chiffon"], ["Office", "office or tailored or blazer"], ["Beach", "beach or swimsuit or bikini"],
  ["Winter", "winter or wool or padded"], ["Sport", "sport or yoga or running"],
];
const KINDS: [string, Look][] = [
  ["Dress", { name: "Wrap dress", type: "Dress", colour: "Dark Red", pattern: "Solid" }], ["Blazer", { name: "Blazer", type: "Blazer", colour: "Dark Blue", pattern: "Solid" }],
  ["Sweater", { name: "Roll-neck sweater", type: "Sweater", colour: "Beige", pattern: "Solid" }], ["Shirt", { name: "Shirt", type: "Shirt", colour: "Light Blue", pattern: "Stripe" }],
  ["Trousers", { name: "Wide-leg trousers", type: "Trousers", colour: "Greenish Khaki", pattern: "Solid" }], ["Coat", { name: "Belted coat", type: "Coat", colour: "Brown", pattern: "Solid" }],
  ["Sneakers", { name: "Low-top sneakers", type: "Sneakers", colour: "Green", pattern: "Solid" }], ["Bag", { name: "Tote", type: "Bag", colour: "Black", pattern: "Solid" }],
];
const ASKS = ["Something smart for a summer wedding, not too expensive", "A black dress for work", "Warm sweaters for men, not grey"];
const ON_RAIL = 8;

export function Home() {
  const { user, ready } = useSession();
  const { search } = useLocation();
  // Searches used to live at this address, and people may have kept a link.
  if (search) return <Navigate to={`/shop${search}`} replace />;
  return (
    <>
      <section className="hero">{!ready ? <div className="hero-wait" /> : user ? <Personal key={`${user.user_id} ${user.personalise}`} user={user} /> : <Welcome />}</section>
      <Ask />
      <Kinds />
      <Popular />
      <section className="inside-story">
        <div>
          <h2>What happens before you see a single shirt</h2>
          <p>A shortlist, a trained ranking model and a stock check, in that order. On real purchases it was 45% more accurate than suggesting what people bought before.</p>
        </div>
        <Link className="button" to="/how-it-works">See how it works</Link>
      </section>
    </>
  );
}

/** For visitors: pick an occasion and watch the rail change. */
function Welcome() {
  const { site, setUser } = useSession();
  const [occasion, setOccasion] = useState(OCCASIONS[0]);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const { data, loading } = useLoad<ArticlePage>(`/articles?in_stock=true&page_size=60&sort=popular&q=${encodeURIComponent(occasion[1])}`);
  // One of each kind, or the rail would hold eight nearly equal dresses.
  const shown = useMemo(() => {
    const kinds = new Set<string>(), found: Article[] = [];
    for (const article of data?.articles ?? []) {
      if (!kinds.has(article.type) && found.length < ON_RAIL) found.push(article);
      kinds.add(article.type);
    }
    return found;
  }, [data]);

  async function demo() {
    setBusy(true);
    setProblem("");
    try {
      setUser(await api<User>("/demo", "POST"));
    } catch (reason) {
      setProblem(message(reason));
      setBusy(false);
    }
  }
  return (
    <>
      <div className="hero-words">
        <h1>Clothes in the order you’d pick them</h1>
        <div>
          <p>StyleRank learns from what people buy, then hangs the pieces you are most likely to want at the front of the rail.</p>
          <p className="actions">
            {site.demo_accounts ? <button onClick={demo} disabled={busy}>{busy ? "Hanging your clothes" : "See a personal rail"}</button> : <Link className="button" to="/sign-in">Sign in for your rail</Link>}
            <Link to="/how-it-works">How it works</Link>
          </p>
          {site.demo_accounts && <p className="hint">You borrow an invented shopper’s history. No email needed.</p>}
          <p className="bad" role="alert">{problem}</p>
        </div>
      </div>
      <div className="chips" role="group" aria-label="Hang clothes for">
        {OCCASIONS.map((one) => <button key={one[0]} aria-pressed={one === occasion} onClick={() => setOccasion(one)}>{one[0]}</button>)}
      </div>
      <div aria-busy={loading} className="rail-space">{shown.length > 0 && <Rail articles={shown} label={`Clothes for: ${occasion[0]}`} />}</div>
    </>
  );
}

/** For someone who is signed in: the ranking model's own order. */
function Personal({ user }: { user: User }) {
  const { setUser } = useSession();
  const { data, error } = useLoad<Picks>("/picks");
  const [problem, setProblem] = useState("");
  const [on, setOn] = useState(user.personalise);
  async function change(personalise: boolean) {
    setOn(personalise); // at once, so the tick does not wait for the server
    try {
      setUser(await api<User>("/me", "PATCH", { personalise }));
    } catch (reason) {
      setOn(!personalise);
      setProblem(message(reason));
    }
  }
  const clicked = (article_id: number) => {
    if (data?.request_id) api(`/picks/${data.request_id}/events`, "POST", { article_id, event_type: "click" }).catch(() => {});
  };
  return (
    <>
      <div className="hero-words">
        <h1>{!data || data.personal ? "Your rail, best guess first" : "What everyone is buying this week"}</h1>
        <div>
          <p>{!data ? "Ranking the shop for you." : data.personal ? "The ranking model compared 200 pieces with your past orders. These came out on top."
            : user.personalise ? "Your own rail starts after your first order." : "Your orders are not used. Switch them on to get your own rail."}</p>
          <label className="tick">
            <input type="checkbox" checked={on} onChange={(event) => change(event.target.checked)} />
            Use my orders to rank clothes
          </label>
          <p className="bad" role="alert">{problem || error}</p>
        </div>
      </div>
      <div className="rail-space">
        {data && data.articles.length > 0 && (
          <Rail articles={data.personal ? data.articles : data.articles.map((a) => ({ ...a, reason: undefined }))} ranked label="Ranked clothes" onOpen={clicked} />
        )}
      </div>
    </>
  );
}

function Ask() {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const ask = (words: string) => words.trim() && navigate(`/assistant?ask=${encodeURIComponent(words.trim())}`);
  return (
    <section className="ask-band">
      <div>
        <h2>Or say it in your own words</h2>
        <form className="search" onSubmit={(event: FormEvent) => { event.preventDefault(); ask(text); }}>
          <input value={text} maxLength={500} aria-label="What are you looking for?" placeholder="Something warm for a rainy trip" onChange={(event) => setText(event.target.value)} />
          <button>Ask</button>
        </form>
        <p className="ideas">{ASKS.map((one) => <button key={one} onClick={() => ask(one)}>{one}</button>)}</p>
      </div>
      <p>The assistant answers with up to five pieces that are really in the shop and really in stock, each with a reason. It cannot make up a product or a price.</p>
    </section>
  );
}

function Kinds() {
  const { data } = useLoad<FilterChoices>("/filters");
  const found = KINDS.flatMap(([name, look]) => {
    const type = data?.types.find((t) => t.name === name);
    return type ? [{ id: type.id, name, look }] : [];
  });
  if (!found.length) return null;
  return (
    <section>
      <h2>Go straight to</h2>
      <ul className="kinds">
        {found.map(({ id, name, look }) => <li key={id}><Link to={`/shop?type=${id}`}><Tile look={look} />{name}</Link></li>)}
      </ul>
    </section>
  );
}

function Popular() {
  const { data, error } = useLoad<ArticlePage>("/articles?page_size=12");
  return (
    <section>
      <header className="row-head"><h2>Selling well this week</h2><Link to="/shop">See the whole shop</Link></header>
      {error && <p className="notice" role="alert">{error}</p>}
      <ul className="grid">{data?.articles.map((article) => <ArticleCard key={article.article_id} article={article} />)}</ul>
    </section>
  );
}
