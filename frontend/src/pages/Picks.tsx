import { useState } from "react";
import { api, message, type Picks as PicksReply, type User } from "../api";
import { ArticleCard } from "../ArticleCard";
import { useSession } from "../session";
import { useLoad } from "../useLoad";

/** The first row of the shop for someone who is signed in. */
export function Picks() {
  const { user, setUser } = useSession();
  // A new key loads a fresh list after the choice below changes.
  return user && <Row key={`${user.user_id} ${user.personalise}`} user={user} setUser={setUser} />;
}

function Row({ user, setUser }: { user: User; setUser: (user: User) => void }) {
  const { data } = useLoad<PicksReply>("/picks");
  const [problem, setProblem] = useState("");
  // The shop below works without this row, so a failed load shows nothing.
  if (!data || data.articles.length === 0) return null;

  async function change(personalise: boolean) {
    try {
      setUser(await api<User>("/me", "PATCH", { personalise }));
    } catch (reason) {
      setProblem(message(reason));
    }
  }
  const clicked = (article_id: number) => {
    if (data.request_id) api(`/picks/${data.request_id}/events`, "POST", { article_id, event_type: "click" }).catch(() => {});
  };
  return (
    <section className="picks" aria-labelledby="picks-title">
      <header>
        <h2 id="picks-title">{data.personal ? "Picked for you" : "Popular this week"}</h2>
        <label className="tick">
          <input type="checkbox" checked={user.personalise} onChange={(event) => change(event.target.checked)} />
          Use my orders to pick articles
        </label>
      </header>
      {!data.personal && user.personalise && <p className="hint">Personal picks start after your first order.</p>}
      <p className="bad" role="alert">{problem}</p>
      <ul className="grid" tabIndex={0} aria-label="Scroll sideways for more">
        {data.articles.map((article) => (
          <ArticleCard key={article.article_id} article={article} reason={data.personal ? article.reason : undefined}
                       onOpen={() => clicked(article.article_id)} />
        ))}
      </ul>
    </section>
  );
}
