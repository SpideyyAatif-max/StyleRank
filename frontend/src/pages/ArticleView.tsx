import { useState } from "react";
import { ArticleCard } from "../ArticleCard";
import { Link, useNavigate, useParams } from "react-router";
import { api, BANDS, message, points, type Article, type ArticleDetails, type Cart } from "../api";
import { useSession } from "../session";
import { colourOf, Swatch } from "../Swatch";
import { useLoad } from "../useLoad";
import { StockEditor } from "./StockEditor";

export function ArticleView() {
  const { id } = useParams();
  // A new key per article clears the quantity and messages of the one before.
  return <Details key={id} id={id!} />;
}

function Details({ id }: { id: string }) {
  const { user, cartChanged } = useSession();
  const navigate = useNavigate();
  const { data: article, error, replace } = useLoad<ArticleDetails>(`/articles/${id}`);
  const similar = useLoad<Article[]>(`/articles/${id}/similar`);
  const [quantity, setQuantity] = useState(1);
  const [note, setNote] = useState<{ good: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (error) return <p className="notice" role="alert">{error} <Link to="/">Go to the shop</Link></p>;
  if (!article) return null;

  async function add() {
    if (!user) return navigate(`/sign-in?next=/articles/${id}`);
    setBusy(true);
    try {
      cartChanged(await api<Cart>(`/cart/${id}`, "PUT", { quantity }));
      setNote({ good: true, text: `Your cart now has ${quantity} of this article.` });
    } catch (problem) {
      setNote({ good: false, text: message(problem) });
    }
    setBusy(false);
  }
  const most = Math.min(article.only_left ?? 20, 20);

  return (
    <>
    <article className="detail">
      <Swatch colour={article.colour} pattern={article.pattern} />
      <div>
        <h1>{article.name}</h1>
        <p className="lead">{article.description || "This article has no description."}</p>
        <p className="big-price">{points(article.price)} {article.price_band && <span>{BANDS[article.price_band]} for this type</span>}</p>
        {article.in_stock ? (
          <div className="buy">
            <label>
              Quantity
              <select value={quantity} onChange={(event) => setQuantity(Number(event.target.value))}>
                {Array.from({ length: most }, (_, n) => <option key={n}>{n + 1}</option>)}
              </select>
            </label>
            <button onClick={add} disabled={busy}>{user ? "Put in cart" : "Sign in to buy"}</button>
            {article.only_left && <em>Only {article.only_left} left</em>}
          </div>
        ) : <p className="notice">This article is sold out.{article.other_colours.some((c) => c.in_stock) && " Another colour is in stock."}</p>}
        <p role="status" className={note ? (note.good ? "good" : "bad") : ""}>
          {note?.text} {note?.good && <Link to="/cart">Go to cart</Link>}
        </p>
        <dl>
          <dt>Type</dt><dd>{article.type}</dd>
          <dt>Colour</dt><dd>{article.colour}</dd>
          <dt>Pattern</dt><dd>{article.pattern}</dd>
          <dt>Section</dt><dd>{article.section}</dd>
        </dl>
        {article.other_colours.length > 0 && (
          <>
            <h2>Other colours</h2>
            <ul className="colours">
              {article.other_colours.map((other) => (
                <li key={other.article_id}>
                  <Link to={`/articles/${other.article_id}`}>
                    <i style={{ background: colourOf(other.colour) }} />{other.colour}{!other.in_stock && ", sold out"}
                  </Link>
                </li>
              ))}
            </ul>
          </>
        )}
        {(user?.role === "merchandiser" || user?.role === "admin") && (
          <StockEditor id={article.article_id}
                       onSaved={() => api<ArticleDetails>(`/articles/${id}`).then(replace).catch(() => {})} />
        )}
      </div>
    </article>
    {similar.data && similar.data.length > 0 && (
      <section className="similar">
        <h2>Similar articles</h2>
        <ul className="grid">{similar.data.map((other) => <ArticleCard key={other.article_id} article={other} />)}</ul>
      </section>
    )}
    </>
  );
}
