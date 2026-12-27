# StyleRank - Fashion Recommendation System

## Data used

**[H&M Personalized Fashion Recommendations](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations)**, from
Kaggle (about 7% of the full package: 100,000 of its 1.37 million customers, and their 2.3 million of its 31.8 million purchases)

| Part of the package | In the full package | Used here |
| --- | --- | --- |
| Customers, `customers.csv` | 1,371,980 | 100,000, picked at random |
| Purchases, `transactions_train.csv` | 31,788,324 | 2,325,690, everything those customers bought |
| Articles, `articles.csv` | 105,542 | All 105,542 |
| Product photos | One for most articles | None |

- **Period:** 20 September 2018 to 22 September 2020. The last week was kept apart for the final test.
- **Why a sample:** it fits on one ordinary computer, and the same random sample can be made again at any time.
- **One exception:** best-seller counts and past prices come from the purchases of all customers.
- **The data is not in this repository.** Its rules allow non-commercial use only and do not allow sharing it. To get it, see
  [Switch to the real H&M data](#switch-to-the-real-hm-data). Everything also runs with made-up data.

## Repository structure

```text
StyleRank/
├── stylerank/                The Python package
│   ├── __main__.py           Every command, such as "python -m stylerank train"
│   ├── config.py             Database settings, and the training, tuning and test dates
│   ├── prepare.py            Takes the 100,000-customer sample and cleans the raw files
│   ├── database.py           Creates the tables, loads the data and counts it
│   ├── history.py            What was known on a given day, so models cannot see the future
│   ├── baselines.py          The two simple recommenders that the model has to beat
│   ├── candidates.py         Step 1: narrows the catalogue to 200 articles per customer
│   ├── features.py           The 27 facts the ranking model sees about a customer and an article
│   ├── ranking.py            Step 2: trains, saves and runs the LightGBM ranking model
│   ├── evaluation.py         Scores every recommender on one week of real purchases
│   ├── scoring.py            MAP, recall, NDCG and their 95% intervals
│   ├── embeddings.py         Product texts to vectors, and vector search with pgvector
│   ├── wishes.py             Reads a typed request without a language model
│   ├── language.py           The optional language model, what it may say and what it may see
│   ├── assistant.py          Request to picks: finding, blending, reasons and safety checks
│   ├── chats.py              The 100 scripted chats that test the assistant
│   ├── experiments.py        Database speed tests, and 200 shoppers ordering at once
│   ├── request_test.py       The 80-request test, rated by people
│   ├── demo_data.py          Writes made-up data in the H&M format
│   ├── open_catalogue.py     The invented shop for the public site
│   ├── online.py             Builds, starts and tidies the public site
│   ├── vercel.py             Builds the public site at Vercel
│   ├── trees.py              Runs the ranking model without LightGBM, for the public site
│   └── api/                  The web API (FastAPI): one file per topic, such as chat
├── database/                 SQL for tables, indexes, views and access rules
├── frontend/                 The shop (React, TypeScript)
│   └── src/
│       ├── Garment.tsx       Draws each article from its type, name, colour and pattern
│       ├── Rail.tsx          The clothes rail on the home page
│       └── pages/            One file per page, such as Home, Shop, Assistant and HowItWorks
├── tests/                    199 automated tests
├── evaluation/               The 80 written requests, and the model of the public site
├── docs/                     Short report, plan, hosting guide and pictures
├── data/raw/                 Put the H&M files here. Git ignores them
├── StyleRank Project Report  The full report, as PDF and Word
├── start_here.bat            Sets everything up on Windows, with first_run.py
├── run_shop.bat              Opens the shop
├── *.bat                     One double-click file for each other job, such as use_real_data.bat
├── docker-compose.yml        The database on your own computer
├── vercel.json, vercel_app.py, pyproject.toml   The public site at Vercel
└── Dockerfile, render.yaml   The same site for hosts that run Docker
```

## What it does

StyleRank learns what people buy and puts the clothes that each person is most likely to want first. Its assistant turns a request like
"something smart for a summer wedding, not too expensive" into up to five real articles, each with a reason.

![The home page: clothes hang on a rail and change with the occasion](docs/images/home.png)

The pictures show the shop with an invented catalogue, because H&M's data may not be shared. More: [the assistant](docs/images/assistant.png)
and [how it works](docs/images/how-it-works.png).

**Result:** on a final week of real purchases that it had never seen, the ranking model scores 0.0360 MAP@12. Suggesting what a
customer bought before scores 0.0248, so the model is about 45% better. The assistant invented nothing in 100 scripted chats. The
full story is in the [project report](StyleRank%20Project%20Report.pdf), with a [short version here](docs/REPORT.md). What is
still open is in [docs/PLAN.md](docs/PLAN.md).

## What you need

- [Docker Desktop](https://www.docker.com/products/docker-desktop/), running
- [Python 3.11 or newer](https://www.python.org/downloads/)
- [Node.js 22.22 or newer](https://nodejs.org/)

## Set it up with made-up data

**The easy way on Windows:** open Docker Desktop, then double-click `start_here.bat`. It does everything below, runs the
tests and writes `setup-log.txt`. After that, `run_shop.bat` opens the shop. Once the H&M files are in `data/raw`,
`use_real_data.bat` switches to them.

**By hand:** open PowerShell in this folder and run these one at a time. You only need to do this once.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m stylerank init
docker compose up -d --wait

.venv\Scripts\python -m stylerank demo
.venv\Scripts\python -m stylerank prepare --demo
.venv\Scripts\python -m stylerank setup
.venv\Scripts\python -m stylerank load
.venv\Scripts\python -m stylerank embed --quick
.venv\Scripts\python -m stylerank train

cd frontend
npm install
npm run build
cd ..
```

`init` writes `.env` with random passwords. Never share that file or put it on GitHub.

The demo data only copies the H&M file format. Never report results from it.

## Open the shop

```powershell
docker compose up -d --wait
.venv\Scripts\python -m stylerank serve
```

Go to http://127.0.0.1:8000. Every API call is listed at http://127.0.0.1:8000/api/docs. Press Ctrl+C to stop.

Make yourself an admin, using an email that has no account yet. It asks for a password:

```powershell
.venv\Scripts\python -m stylerank add-user you@example.com --role admin
```

| Role | Can do |
| --- | --- |
| Shopper | Search, fill a cart, order, see their own orders |
| Merchandiser | Also change prices and stock, on each article's page |
| Admin | Also change people's roles, on the Accounts page |
| Analyst | Also see model scores, on the Evaluation page |

While changing the React code, keep `serve` running, then run `npm run dev` in `frontend` and use
http://127.0.0.1:5173. It updates as you save.

## Score the recommenders

```powershell
.venv\Scripts\python -m stylerank evaluate
```

This scores each recommender on what customers really bought from 9 to 15 September 2020, and saves the results for
the Evaluation page. A recommender being scored only sees purchases from before that week.

| Recommender | What it suggests |
| --- | --- |
| `popular-7d` | The best sellers among all customers over the last 7 days |
| `buy-again-14d`, `-30d`, `-90d` | The customer's own purchases from the last 14, 30 or 90 days, newest first, then best sellers |
| `ranker` | The trained model's order of 200 candidates. Only there after `train` |

| Score | Meaning |
| --- | --- |
| MAP@12 | Rewards putting real purchases near the top of a list of 12. The main score, also used by the H&M competition |
| Recall@10 | The share of a customer's purchases found in the first 10 |
| NDCG@10 | Like recall, but higher places count more |

`evaluate` also measures the candidates: the 200 articles per customer that the ranking model gets to order.
"Found in 200" is the share of real purchases among them. A purchase that is missing there can never be recommended.

| Candidate source | What it adds | At most |
| --- | --- | --- |
| own | What the customer bought in the last year | 10 |
| colours | Other colours of those products that still sell | 20 |
| together | What other customers bought along with them in the last 3 weeks | 10 |
| taste | This week's best sellers, favouring departments the customer buys from | 100 |
| age | This week's best sellers in the customer's age group | 30 |
| popular | This week's best sellers overall | Fills up to 200 |

These limits were tuned on real purchases from before the final week.

Good scores on this data are small: the winning H&M team reached about 0.037 MAP@12. Every score has a 95% interval.
If the interval of a gain includes zero, the difference may be chance.

The last week, 16 to 22 September, has been scored once and is used up. `evaluate --final` repeats that same score for the
Evaluation page. Do not change the model because of it: choosing a model by its final score makes that score meaningless.

## Train the ranking model

```powershell
.venv\Scripts\python -m stylerank train
.venv\Scripts\python -m stylerank picks 5
```

`train` takes six past weeks. For each one it looks at what was known on the first day, and learns which candidates
customers then bought. The last of the six weeks decides how many trees the model gets. It learns only from sales up to
8 September 2020, so the tuning week stays unseen. The model is saved in `data/models`. Expect a few minutes and about
3 GB of memory.

`picks 5` shows what customer 5 bought and what the model picks for them, as a quick sanity check.

On the home page, a signed-in shopper gets a rail of 12 personal picks after a first order, numbered in the model's order, each with a reason. The reason
names the source that found the article. It does not explain how the model ordered the list. Shoppers can switch
personal picks off. Clicks and orders are counted per model in the `recommendation_funnel` view.

The H&M data ends in September 2020, so the shop acts as if today were the day after its last sale. Restart `serve`
after training. Train again after every `prepare`, because a model from other data is never used.

## The assistant

Sign in, open **Assistant** and type a wish, such as "something smart for a summer wedding, not too expensive". You get up
to five articles that are in stock, each with a reason. Then go on: "in white instead", "cheaper", "show me something else".

It works right away, without any language model: it matches words to the shop's types, colours and price groups. To let
Google's Gemini read the requests, get a free key at https://aistudio.google.com/apikey and double-click
`add_gemini_key.bat`, or run `python -m stylerank add-key`. If Gemini is slow or down, word matching takes over.

| Step | Done by |
| --- | --- |
| Read the request into fixed fields | Gemini, a local Ollama model, or word matching |
| Find in-stock articles within those limits | PostgreSQL and pgvector |
| Weigh the request against what the customer tends to buy | The ranking model |
| Give each pick a reason | Fixed sentences filled with facts. A language model may word them only where it may see products |
| Check every word a model wrote | Plain code. Anything doubtful is replaced by a fixed sentence |

**What leaves this computer:** with Gemini on, only the text that the shopper typed. Product, customer and order data
stay here, as the H&M rules require. On Gemini's free tier, Google may use that text and people may read it, so do not type
anything private. `LLM_MAY_SEE_PRODUCTS=true` also sends product texts. Use it only with an openly licensed catalogue.

```powershell
.venv\Scripts\python -m stylerank ask "a linen shirt for summer" "cheaper"
.venv\Scripts\python -m stylerank chats
```

`ask` tries it in the terminal and saves nothing. `chats` runs 100 scripted chats through the real API, 25 of them tricks,
and checks every article, price, limit and sentence. The pass mark is zero invented products or claims.

The request counts for 70% and buying habits for 30%. That is a first guess, to be tuned on 20 written requests.

## Find articles by meaning

Keyword search only matches words. Vectors match meaning, so "gown for a wedding" can find an evening dress. They also
supply "Close to this one" on each article page.

```powershell
.venv\Scripts\python -m pip install -r requirements-models.txt
.venv\Scripts\python -m stylerank embed
.venv\Scripts\python -m stylerank find "something smart for a summer wedding"
```

`better_matching.bat` does the first two lines for you. The first line and the first run are large downloads. Embedding the full H&M catalogue may take an hour or more
without a graphics card. You can stop it with Ctrl+C: finished vectors are kept in `data/vectors`, and the next run
continues from there. Run `embed` again after every `setup --reset`, which is then quick.

`embed --quick` uses a stand-in that needs no download. It only counts shared words, so it is for trying things out.

## Database experiments

Close the shop, then double-click `database_tests.bat`, or run `python -m stylerank experiments`. It takes a few minutes and
writes the results and query plans to `docs/DATABASE_EXPERIMENTS.md`.

| Experiment | Compares |
| --- | --- |
| Vector search | Every article against the HNSW index: speed, and the share of the true nearest 50 it keeps |
| Filtered vector search | The index with pgvector's iterative scan off and on, for one product type |
| Trending items | A live query against the materialized view |
| Purchase history | With and without the index on customer and date |
| Many shoppers at once | 200 shoppers, each with their own connection, ordering at the same moment |

The shoppers use a separate scratch database that is removed afterwards. Your shop's data is not changed. One index is
dropped for a comparison inside a transaction that is always undone, which is why the shop should be closed.

## The 80-request test

Do the answers fit the requests? Two people rate them without knowing which system gave them: keyword search, the embedding model
alone, the embedding model with buying habits, or the whole assistant. The requests are in `evaluation/requests.json`.

1. Run `better_matching.bat` first. With the simple word matching, the test would not say much.
2. Give both people an account with the role analyst (`add-user someone@example.com --role analyst`).
3. Close the shop, double-click `request_test.bat`, then open the shop again.
4. Both people open the **Rate** page and rate the first 20 requests.
5. Run `request_test.bat` again. It chooses how much the request counts, and makes the answers for the other 60 requests.
6. Both rate those, and the next `request_test.bat` writes `docs/REQUEST_TEST.md`.

The Rate page shows H&M products, so the other person has to rate on this computer. For one person, run
`python -m stylerank request-test --raters 1`.

## The public site

[docs/GOING_ONLINE.md](docs/GOING_ONLINE.md) has the steps. `try_public_site.bat` runs the same Docker image on this computer first.

## Tests

With the database running: `.venv\Scripts\python -m pytest`. They use their own database, `stylerank_test`.

## Switch to the real H&M data

1. Sign in to Kaggle and accept the rules of the
   [H&M Personalized Fashion Recommendations](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations) competition.
2. On its Data page, download only these three files and unzip them into `data/raw`:
   `articles.csv`, `customers.csv`, `transactions_train.csv` (about 3.7 GB unzipped).
   Do not use "Download all": it includes every photo and needs tens of gigabytes.
3. Run:

```powershell
.venv\Scripts\python -m stylerank prepare
.venv\Scripts\python -m stylerank setup --reset
.venv\Scripts\python -m stylerank load
.venv\Scripts\python -m stylerank embed
.venv\Scripts\python -m stylerank train
.venv\Scripts\python -m stylerank evaluate
.venv\Scripts\python -m stylerank check
```

The `embed` step needs `requirements-models.txt` (see "Find articles by meaning").

`setup --reset` **erases everything in the database**, including accounts and orders. Add your admin again afterwards.

The licence allows non-commercial and academic use only. `.gitignore` keeps the data out of Git, so leave it that way.

## Choices made while cleaning the data

- One customer, one day and one channel counts as one order, because H&M gives no order numbers.
- A repeated purchase row counts as another unit of the same article.
- If one product code has several names or departments, the most common set is kept.
- An article that was never sold gets the middle price of its product type.
- Stock is made up: 5% of articles are sold out and the rest have 1 to 200 units.
- `current_price` and the `trending_articles` view describe the last day of the data. Do not use them to train or
  test models, because that would leak the future. Use `data/processed/daily_sales.parquet`, which has the units and
  price per article per day for **all** customers, and filter it by date.
- There are no photos, so `frontend/src/Garment.tsx` draws each article from its type, name, colour and pattern.
- Prices are shown in points, because the source data hides real money values.
- Loaded customers cannot log in. They have no password and use made-up addresses.

## Useful commands

```powershell
docker compose exec db psql -U stylerank stylerank   # open the database
docker compose stop                                  # stop it and keep the data
.venv\Scripts\python -m stylerank refresh            # update price bands and search after changing prices
```
