-- Trigger: keep every price an article has ever had
-- It runs with the owner's rights, so staff can change a price but never edit its history.
CREATE FUNCTION log_price() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  INSERT INTO price_history (article_id, price) VALUES (NEW.article_id, NEW.current_price);
  RETURN NULL;
END $$;

CREATE TRIGGER articles_price_insert AFTER INSERT ON articles
  FOR EACH ROW EXECUTE FUNCTION log_price();
CREATE TRIGGER articles_price_update AFTER UPDATE OF current_price ON articles
  FOR EACH ROW WHEN (OLD.current_price IS DISTINCT FROM NEW.current_price)
  EXECUTE FUNCTION log_price();

-- Transaction: turn a cart into an order, all or nothing.
-- Error codes for the API: SR001 = empty cart, SR002 = out of stock (DETAIL holds the article).
CREATE FUNCTION place_order(p_user bigint) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
  v_order bigint;
  v_line  record;
  v_price numeric(12,8);
BEGIN
  IF NOT EXISTS (SELECT 1 FROM cart_items WHERE user_id = p_user) THEN
    RAISE EXCEPTION 'cart is empty' USING ERRCODE = 'SR001';
  END IF;

  INSERT INTO orders (user_id) VALUES (p_user) RETURNING order_id INTO v_order;

  -- A fixed article order stops two carts from deadlocking each other.
  FOR v_line IN
    SELECT article_id, quantity FROM cart_items WHERE user_id = p_user ORDER BY article_id
  LOOP
    UPDATE articles SET stock_on_hand = stock_on_hand - v_line.quantity
     WHERE article_id = v_line.article_id AND stock_on_hand >= v_line.quantity
     RETURNING current_price INTO v_price;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'article % is out of stock', v_line.article_id
        USING ERRCODE = 'SR002', DETAIL = v_line.article_id::text;
    END IF;
    INSERT INTO order_items VALUES (v_order, v_line.article_id, v_line.quantity, v_price);
  END LOOP;

  DELETE FROM cart_items WHERE user_id = p_user;
  RETURN v_order;
END $$;
