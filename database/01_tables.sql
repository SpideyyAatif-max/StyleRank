CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Catalogue
CREATE TABLE departments (
  department_id  int PRIMARY KEY,
  name           text NOT NULL,
  section        text NOT NULL
);

CREATE TABLE product_types (
  product_type_id int PRIMARY KEY,
  name            text NOT NULL,
  type_group      text NOT NULL
);

CREATE TABLE colours (
  colour_id int PRIMARY KEY,
  name      text NOT NULL UNIQUE
);

CREATE TABLE products (
  product_id      bigint PRIMARY KEY,
  name            text NOT NULL,
  product_type_id int NOT NULL REFERENCES product_types,
  department_id   int NOT NULL REFERENCES departments
);

-- One article is one product in one colour or pattern.
CREATE TABLE articles (
  article_id    bigint PRIMARY KEY,
  product_id    bigint NOT NULL REFERENCES products,
  colour_id     int NOT NULL REFERENCES colours,
  pattern       text NOT NULL,
  description   text NOT NULL DEFAULT '',
  image_path    text,
  current_price numeric(12,8) NOT NULL CHECK (current_price > 0),
  stock_on_hand int NOT NULL DEFAULT 0 CHECK (stock_on_hand >= 0)
);

CREATE TABLE price_history (
  article_id bigint NOT NULL REFERENCES articles,
  valid_from timestamptz NOT NULL DEFAULT clock_timestamp(),
  price      numeric(12,8) NOT NULL CHECK (price > 0),
  PRIMARY KEY (article_id, valid_from)
);

-- 2. People and shopping
CREATE TABLE users (
  user_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email         text NOT NULL UNIQUE,
  password_hash text NOT NULL,
  role          text NOT NULL DEFAULT 'shopper'
                CHECK (role IN ('shopper','merchandiser','analyst','admin')),
  birth_year    int CHECK (birth_year BETWEEN 1900 AND 2100),
  personalise   boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cart_items (
  user_id    bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  article_id bigint NOT NULL REFERENCES articles,
  quantity   int NOT NULL CHECK (quantity > 0),
  PRIMARY KEY (user_id, article_id)
);

CREATE TABLE orders (
  order_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id   bigint NOT NULL REFERENCES users,
  status    text NOT NULL DEFAULT 'placed' CHECK (status IN ('placed','cancelled','completed')),
  channel   text NOT NULL DEFAULT 'online' CHECK (channel IN ('online','store')),
  placed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE order_items (
  order_id   bigint NOT NULL REFERENCES orders ON DELETE CASCADE,
  article_id bigint NOT NULL REFERENCES articles,
  quantity   int NOT NULL CHECK (quantity > 0),
  unit_price numeric(12,8) NOT NULL CHECK (unit_price > 0),
  PRIMARY KEY (order_id, article_id)
);

-- 3. Chat
CREATE TABLE conversations (
  conversation_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id         bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  started_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE messages (
  message_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conversation_id bigint NOT NULL REFERENCES conversations ON DELETE CASCADE,
  sender          text NOT NULL CHECK (sender IN ('shopper','assistant')),
  body            text NOT NULL,
  parsed_request  jsonb,
  created_at      timestamptz NOT NULL DEFAULT now()
);

-- 4. Models, recommendations and evaluation
CREATE TABLE model_versions (
  model_version_id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  stage            text NOT NULL CHECK (stage IN ('embedding','retrieval','ranking','assistant')),
  name             text NOT NULL,
  settings         jsonb NOT NULL DEFAULT '{}',
  trained_through  date,
  is_active        boolean NOT NULL DEFAULT false,
  UNIQUE (stage, name)
);
-- At most one live model per stage.
CREATE UNIQUE INDEX one_active_model_per_stage ON model_versions (stage) WHERE is_active;

CREATE TABLE article_embeddings (
  article_id       bigint NOT NULL REFERENCES articles ON DELETE CASCADE,
  model_version_id int NOT NULL REFERENCES model_versions,
  source           text NOT NULL CHECK (source IN ('text','image')),
  embedding        vector(768) NOT NULL,
  PRIMARY KEY (article_id, model_version_id, source)
);

CREATE TABLE recommendation_requests (
  request_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id          bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  message_id       bigint REFERENCES messages ON DELETE SET NULL,
  model_version_id int NOT NULL REFERENCES model_versions,
  latency_ms       int CHECK (latency_ms >= 0),
  cost_usd         numeric(10,6) NOT NULL DEFAULT 0,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE recommendation_items (
  request_id bigint NOT NULL REFERENCES recommendation_requests ON DELETE CASCADE,
  position   int NOT NULL CHECK (position BETWEEN 1 AND 50),
  article_id bigint NOT NULL REFERENCES articles,
  score      real NOT NULL,
  found_by   text NOT NULL,
  reason     text,
  PRIMARY KEY (request_id, position),
  UNIQUE (request_id, article_id)
);

-- The two-column key means feedback can only refer to an item that was really shown.
CREATE TABLE feedback_events (
  event_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id bigint NOT NULL,
  article_id bigint NOT NULL,
  event_type text NOT NULL CHECK (event_type IN ('click','like','dislike','add_to_cart','purchase')),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (request_id, article_id)
    REFERENCES recommendation_items (request_id, article_id) ON DELETE CASCADE
);

CREATE TABLE evaluation_results (
  model_version_id int NOT NULL REFERENCES model_versions,
  test_set         text NOT NULL,
  metric           text NOT NULL,
  customer_group   text NOT NULL DEFAULT 'all',
  value            double precision NOT NULL,
  low              double precision,  -- 95% interval
  high             double precision,
  customers        int NOT NULL CHECK (customers > 0),
  run_at           timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (model_version_id, test_set, metric, customer_group, run_at)
);
