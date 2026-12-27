-- Indexes
CREATE INDEX articles_product_idx     ON articles (product_id);
CREATE INDEX products_type_idx        ON products (product_type_id);
CREATE INDEX orders_user_time_idx     ON orders (user_id, placed_at DESC);
CREATE INDEX orders_time_idx          ON orders (placed_at);
CREATE INDEX order_items_article_idx  ON order_items (article_id);
CREATE INDEX messages_chat_idx        ON messages (conversation_id, created_at);
CREATE INDEX feedback_item_idx        ON feedback_events (request_id, article_id);
CREATE INDEX embeddings_text_hnsw_idx ON article_embeddings
  USING hnsw (embedding vector_cosine_ops) WHERE source = 'text';
