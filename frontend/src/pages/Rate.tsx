import { useEffect, useState } from "react";
import { api, message, points, type RateNext } from "../api";
import { Swatch } from "../Swatch";

const CHOICES = ["Does not fit", "Fits partly", "Fits well"];

/** One request at a time. Nothing on this page says which system picked an article. */
export function Rate() {
  const [next, setNext] = useState<RateNext | null>(null);
  const [given, setGiven] = useState<Record<number, number>>({});
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api<RateNext>("/staff/request-test").then((found) => {
    setNext(found);
    setGiven({});
    window.scrollTo(0, 0);
  }).catch((reason) => setProblem(message(reason)));
  useEffect(() => {
    load();
  }, []);

  if (!next) return problem ? <p className="notice" role="alert">{problem}</p> : null;
  if (!next.stage) {
    return <><h1>Rate</h1><p className="notice">There is nothing to rate yet. Close the shop and run <code>request_test.bat</code> to make the first answers.</p></>;
  }
  if (!next.request) {
    return (
      <><h1>Rate</h1><p className="notice">You rated all {next.total} articles of this round. When the other person is done too, run <code>request_test.bat</code> for the next step.</p></>
    );
  }
  const { id, text, articles } = next.request;
  const left = articles.filter((article) => given[article.article_id] === undefined).length;

  async function save() {
    setBusy(true);
    setProblem("");
    try {
      await api("/staff/request-test", "POST", { request_id: id, ratings: given });
      await load();
    } catch (reason) {
      setProblem(message(reason));
    }
    setBusy(false);
  }
  return (
    <div className="rate">
      <h1>Rate</h1>
      <p>A shopper asked:</p>
      <blockquote>{text}</blockquote>
      <p>How well does each article fit that request? Judge the kind, the colour, the price if mentioned, and the occasion. Ignore your own taste.</p>
      <ul className="grid">
        {articles.map((article) => (
          <li key={article.article_id}>
            <Swatch colour={article.colour} pattern={article.pattern} />
            <strong>{article.name}</strong>
            <p>{article.type}, {article.colour}, {article.pattern.toLowerCase()}<br />{article.section}<br />
              {points(article.price)}{article.price_band && `, ${["lower", "middle", "higher"][article.price_band - 1]} price for its type`}</p>
            <p>{article.description}</p>
            <fieldset>
              <legend className="unseen">{article.name}, {article.colour}</legend>
              {CHOICES.map((choice, value) => (
                <label key={choice}>
                  <input type="radio" name={String(article.article_id)} checked={given[article.article_id] === value}
                         onChange={() => setGiven({ ...given, [article.article_id]: value })} />
                  {choice}
                </label>
              ))}
            </fieldset>
          </li>
        ))}
      </ul>
      <div className="foot">
        <button onClick={save} disabled={busy || left > 0}>Save and go on</button>
        <span>{left > 0 ? `${left} left on this page. ` : ""}{next.done} of {next.total} done in this round.</span>
        {problem && <span className="bad" role="alert">{problem}</span>}
      </div>
    </div>
  );
}
