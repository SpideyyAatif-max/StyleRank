import type { CSSProperties } from "react";
import { Link } from "react-router";
import { points, type Article } from "./api";
import { Garment } from "./Garment";

type Props = { articles: (Article & { reason?: string })[]; label: string; ranked?: boolean; onOpen?: (article_id: number) => void };

/** Clothes on a rail, in order. A new list swings in, one hanger after the other. */
export function Rail({ articles, label, ranked, onOpen }: Props) {
  return (
    <div className="rail" tabIndex={0} role="group" aria-label={`${label}. Scroll sideways for more.`}>
      <ol key={articles.map((a) => a.article_id).join()}>
        {articles.map((article, n) => (
          <li key={article.article_id} style={{ "--n": n } as CSSProperties}>
            <Link to={`/articles/${article.article_id}`} onClick={() => onOpen?.(article.article_id)}>
              <Garment look={article} hung />
              <span className="tag">
                {ranked && <b><span className="unseen">Number </span>{n + 1}</b>}
                <strong>{article.name}</strong>
                <span>{points(article.price)}</span>
                {article.reason && <span className="why">{article.reason}</span>}
              </span>
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}
