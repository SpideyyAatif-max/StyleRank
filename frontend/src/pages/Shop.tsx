import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { BANDS, type ArticlePage, type FilterChoices } from "../api";
import { ArticleCard } from "../ArticleCard";
import { useLoad } from "../useLoad";
import { Picks } from "./Picks";

export function Shop() {
  const [params, setParams] = useSearchParams();
  const [words, setWords] = useState(params.get("q") ?? "");
  useEffect(() => setWords(params.get("q") ?? ""), [params]);
  const choices = useLoad<FilterChoices>("/filters");
  const page = Number(params.get("page") ?? 1);
  const { data, error, loading } = useLoad<ArticlePage>(`/articles?${params}`);

  // The address holds every choice, so a search can be bookmarked and the back button works.
  function choose(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    if (name !== "page") next.delete("page");
    if (name === "q") next.delete("sort");
    setParams(next);
    if (name === "page") window.scrollTo(0, 0);
  }
  function search(event: FormEvent) {
    event.preventDefault();
    choose("q", words.trim());
  }
  const select = (name: string, label: string, options: [string | number, string][], first = "Any") => (
    <label>
      {label}
      <select value={params.get(name) ?? ""} onChange={(event) => choose(name, event.target.value)}>
        <option value="">{first}</option>
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </label>
  );
  const filtered = [...params.keys()].some((key) => key !== "page" && key !== "sort");

  return (
    <>
      <h1 className="unseen">Shop</h1>
      <form className="search" role="search" onSubmit={search}>
        <input type="search" value={words} maxLength={200} aria-label="Search the shop"
               placeholder="Try black linen dress" onChange={(event) => setWords(event.target.value)} />
        <button>Search</button>
      </form>
      <div className="filters">
        {select("type", "Type", choices.data?.types.map((t) => [t.id, t.name]) ?? [])}
        {select("colour", "Colour", choices.data?.colours.map((c) => [c.id, c.name]) ?? [])}
        {select("section", "Section", choices.data?.sections.map((s) => [s, s]) ?? [])}
        {select("price_band", "Price", [["1", "Lower"], ["2", "Middle"], ["3", "Higher"]])}
        {select("sort", "Sort by", [...(params.get("q") ? [["popular", "Most popular"] as [string, string]] : []),
          ["price_low", "Lowest price"], ["price_high", "Highest price"]], params.get("q") ? "Best match" : "Most popular")}
        <label className="tick">
          <input type="checkbox" checked={params.get("in_stock") === "true"}
                 onChange={(event) => choose("in_stock", event.target.checked ? "true" : "")} />
          In stock only
        </label>
        {filtered && <button className="plain" onClick={() => setParams({})}>Clear all</button>}
      </div>

      {!filtered && page === 1 && <Picks />}
      {error && <p className="notice" role="alert">{error}</p>}
      {data && !error && data.articles.length === 0 && (
        <p className="notice">Nothing matches. Use fewer words, or clear a filter.</p>
      )}
      {!error && (
        <ul className="grid" aria-busy={loading}>
          {data?.articles.map((article) => <ArticleCard key={article.article_id} article={article} />)}
        </ul>
      )}
      {data && !error && (page > 1 || data.has_more) && (
        <nav className="pages" aria-label="Pages">
          <button className="quiet" disabled={page <= 1} onClick={() => choose("page", page > 2 ? String(page - 1) : "")}>Previous</button>
          <span>Page {page}</span>
          <button className="quiet" disabled={!data.has_more} onClick={() => choose("page", String(page + 1))}>Next</button>
        </nav>
      )}
      {data && data.articles.length > 0 && <p className="hint">{Object.values(BANDS).join(", ")}: each product type is split into three equal groups by price.</p>}
    </>
  );
}
