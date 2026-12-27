-- Views
-- Prices are disguised, so "cheap" means the lowest third within a product type.
CREATE MATERIALIZED VIEW article_price_bands AS
SELECT a.article_id, p.product_type_id,
       ntile(3) OVER (PARTITION BY p.product_type_id ORDER BY a.current_price, a.article_id) AS price_band
FROM articles a JOIN products p USING (product_id);
CREATE UNIQUE INDEX article_price_bands_pk ON article_price_bands (article_id);

-- Refreshed nightly with REFRESH MATERIALIZED VIEW CONCURRENTLY.
CREATE MATERIALIZED VIEW trending_articles AS
SELECT oi.article_id, sum(oi.quantity) AS units_7d,
       rank() OVER (ORDER BY sum(oi.quantity) DESC) AS trend_rank
FROM order_items oi JOIN orders o USING (order_id)
WHERE o.status <> 'cancelled'
  AND o.placed_at > (SELECT max(placed_at) FROM orders) - interval '7 days'
GROUP BY oi.article_id;
CREATE UNIQUE INDEX trending_articles_pk ON trending_articles (article_id);

-- Everything a shopper might type about an article, ready for full-text search.
CREATE MATERIALIZED VIEW article_search AS
SELECT a.article_id,
       setweight(to_tsvector('english', concat_ws(' ', p.name, t.name, c.name)), 'A') ||
       setweight(to_tsvector('english', concat_ws(' ', d.name, d.section, a.pattern)), 'B') ||
       setweight(to_tsvector('english', a.description), 'C') AS document
FROM articles a
JOIN products p USING (product_id)
JOIN product_types t USING (product_type_id)
JOIN colours c USING (colour_id)
JOIN departments d USING (department_id);
CREATE UNIQUE INDEX article_search_pk ON article_search (article_id);
CREATE INDEX article_search_words ON article_search USING gin (document);

CREATE VIEW recommendation_funnel AS
SELECT m.stage, m.name,
       count(DISTINCT (i.request_id, i.article_id)) AS shown,
       count(DISTINCT (f.request_id, f.article_id)) FILTER (WHERE f.event_type = 'click')    AS clicked,
       count(DISTINCT (f.request_id, f.article_id)) FILTER (WHERE f.event_type = 'purchase') AS purchased
FROM model_versions m
JOIN recommendation_requests r USING (model_version_id)
JOIN recommendation_items i USING (request_id)
LEFT JOIN feedback_events f ON f.request_id = i.request_id AND f.article_id = i.article_id
GROUP BY m.stage, m.name;
