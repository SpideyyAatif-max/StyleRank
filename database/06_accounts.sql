-- login_app: signs people in and registers shoppers.
-- merchandiser_app: changes prices and stock.
-- admin_app: changes people's roles.
-- analyst_app: reads model versions and their scores.
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['login_app','merchandiser_app','admin_app','analyst_app'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN', r);
    END IF;
  END LOOP;
END $$;

GRANT SELECT (user_id, email, password_hash, role, personalise) ON users TO login_app;
GRANT UPDATE (personalise) ON users TO login_app;
-- No right to set "role": everyone who registers gets the default, shopper.
GRANT INSERT (email, password_hash) ON users TO login_app;

GRANT SELECT ON articles, price_history TO merchandiser_app;
GRANT UPDATE (current_price, stock_on_hand) ON articles TO merchandiser_app;

GRANT SELECT (user_id, email, role, created_at) ON users TO admin_app;
GRANT UPDATE (role) ON users TO admin_app;

GRANT SELECT ON model_versions, evaluation_results, recommendation_funnel TO analyst_app;
