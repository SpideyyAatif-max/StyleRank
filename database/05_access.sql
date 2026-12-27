-- Access control
-- shop_app: the web shop, acting for one shopper at a time.
-- assistant_ro: the language model's tools, catalogue only, read only.
-- Roles belong to the whole server, so they may already exist from an earlier setup.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'shop_app') THEN
    CREATE ROLE shop_app NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'assistant_ro') THEN
    CREATE ROLE assistant_ro NOLOGIN;
  END IF;
END $$;

GRANT SELECT ON departments, product_types, colours, products, articles, article_embeddings,
                article_price_bands, trending_articles, article_search TO shop_app, assistant_ro;
GRANT SELECT, INSERT ON orders, order_items, conversations, messages,
                recommendation_requests, recommendation_items, feedback_events TO shop_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON cart_items TO shop_app;
GRANT SELECT ON model_versions TO shop_app;
GRANT UPDATE (stock_on_hand) ON articles TO shop_app;

-- Row-level security: the app sets app.user_id after login, and the database does the filtering.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['orders','cart_items','conversations','recommendation_requests'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY own_rows ON %I TO shop_app
                    USING (user_id = current_setting(''app.user_id'')::bigint)', t);
  END LOOP;
END $$;

-- Child rows are visible only when their parent row is.
ALTER TABLE order_items          ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages             ENABLE ROW LEVEL SECURITY;
ALTER TABLE recommendation_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE feedback_events      ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_rows ON order_items TO shop_app
  USING (EXISTS (SELECT 1 FROM orders o WHERE o.order_id = order_items.order_id));
CREATE POLICY own_rows ON messages TO shop_app
  USING (EXISTS (SELECT 1 FROM conversations c WHERE c.conversation_id = messages.conversation_id));
CREATE POLICY own_rows ON recommendation_items TO shop_app
  USING (EXISTS (SELECT 1 FROM recommendation_requests r WHERE r.request_id = recommendation_items.request_id));
CREATE POLICY own_rows ON feedback_events TO shop_app
  USING (EXISTS (SELECT 1 FROM recommendation_requests r WHERE r.request_id = feedback_events.request_id));
