import type { ReactNode } from "react";
import { Link } from "react-router";
import { points, type Article } from "./api";
import { Tile } from "./Garment";

type Props = { article: Article; reason?: string; place?: number; onOpen?: () => void; children?: ReactNode };

export function ArticleCard({ article, reason, place, onOpen, children }: Props) {
  return (
    <li className={article.in_stock ? "card" : "card sold-out"}>
      <Link to={`/articles/${article.article_id}`} onClick={onOpen}>
        <Tile look={article} />
        {place && <span className="place"><span className="unseen">Number </span>{place}</span>}
        <strong>{article.name}</strong>
        <span className="facts">{article.colour}{article.pattern.toLowerCase() !== "solid" && `, ${article.pattern.toLowerCase()}`}</span>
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
