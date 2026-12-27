import type { ReactNode } from "react";
import { Link } from "react-router";
import { points, type Article } from "./api";
import { Swatch } from "./Swatch";

export function ArticleCard({ article, reason, onOpen, children }: { article: Article; reason?: string; onOpen?: () => void; children?: ReactNode }) {
  return (
    <li className={article.in_stock ? "" : "sold-out"}>
      <Link to={`/articles/${article.article_id}`} onClick={onOpen}>
        <Swatch colour={article.colour} pattern={article.pattern} />
        <strong>{article.name}</strong>
        <span>{article.colour}, {article.pattern.toLowerCase()}</span>
        <span className="price">
          {points(article.price)}
          {!article.in_stock && <em>Sold out</em>}
          {article.only_left && <em>Only {article.only_left} left</em>}
        </span>
        {reason && <span className="reason">{reason}</span>}
      </Link>
      {children}
    </li>
  );
}
