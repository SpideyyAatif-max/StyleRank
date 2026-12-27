# StyleRank build plan

Source: the project proposal, which is not in this repository. Each phase must work and pass its tests before the next starts.

| Phase | Proposal weeks | Result | Done when |
| --- | --- | --- | --- |
| **1. Data and database** (done) | 1-2 | 18 tables, loader, demo data, tests | Loads the real H&M files, tests pass |
| **2. Shop and API** (built) | 3-4 | FastAPI: login, catalogue, cart, orders, roles | A shopper can order in the browser and sees only their own data |
| **3. Baselines and scoring** (done) | 5-6 | Popular-items and buy-again baselines, metric scripts | Recall@10, NDCG@10 and MAP@12 stored for the tuning week |
| **4. Candidate retrieval** (done for text, photos still to do) | 7-8 | Text and photo embeddings, bought-together, 200 candidates | Share of real purchases found among the 200 is measured |
| **5. Ranking** (done, the model beats the bar) | 9-10 | LightGBM ranker | Compared with the better baseline. Keep it or drop it |
| **6. Chat assistant** (done, passed on the real data) | 11-12 | Request reading, reasons, product and price check | Nothing invented in 100 scripted chats |
| **7. Experiments and launch** (final score done, the rest is built and waits for people and accounts) | 13-14 | Database experiments, 60-request test, dashboard, report, public site | Every pass mark in the proposal has a result, and the public site is live |

## Rules for every phase

- Choose models and settings on the tuning week, 9-15 September 2020, using data up to 8 September.
- Score the final week, 16-22 September, once, in phase 7. By then each model may use data up to 15 September, but no
  setting may change after seeing the final score.
- Results come from the real H&M data only, never from the demo data.
- H&M files and photos stay out of Git.

## Changes from the proposal

- **Reasons are written by our own code, not by Gemini.** The proposal sent product records to Gemini, but the H&M rules do
  not allow sharing the data. Gemini receives only what the shopper typed. A model that runs on the same computer, or a
  catalogue with an open licence, may have its reasons worded by the language model, and code checks every sentence.
- The assistant's follow-up question has fixed wording, so a language model cannot put words in it.
- The request has two more fields: who the clothes are for, and what the shopper does not want.
- The public site uses an invented catalogue instead of an openly licensed one.
- Candidates come from six sources instead of four. "Other colours" and "favourite departments" were added because about
  half of real purchases come from a department the customer already buys from.
- There is one LightGBM model, trained on six past weeks.
- Prices use `numeric(12,8)` instead of `numeric(10,4)`. H&M's disguised prices are small fractions, and four decimals
  would lose detail or round the smallest ones to zero, which the tables reject.
- Search has its own view, `article_search`, so one search covers name, type, colour, section and description.
- The API signs in to PostgreSQL as `stylerank_api`, which has no rights of its own. For each request it takes one
  role (`shop_app`, `login_app`, `merchandiser_app` or `admin_app`), and PostgreSQL enforces what that role may do.

- `evaluation_results` also stores each score's 95% interval and its number of customers.

## Scores so far

H&M tuning week, 9-15 September 2020: 100,000 sampled customers, of whom 5,325 bought something that week.

| Recommender | MAP@12 | 95% interval | Recall@10 | NDCG@10 |
| --- | --- | --- | --- | --- |
| buy-again-90d | 0.02354 | 0.02037 to 0.02675 | 0.04251 | 0.03253 |
| buy-again-30d | 0.02283 | | 0.04238 | 0.03196 |
| buy-again-14d | 0.02244 | | 0.04131 | 0.03129 |
| popular-7d | 0.00544 | | 0.01815 | 0.01074 |
| **ranker** | **0.03450** | 0.03107 to 0.03823 | 0.06612 | 0.04909 |

The ranking model gains 0.01096 MAP@12 over buy-again-90d (95% interval 0.00857 to 0.01317), about 47% more. It has 300
trees and learned from sales up to 8 September.

- The first candidate mix found 19.5% of that week's purchases in its 200 articles. The tuned mix finds 21.7%. More
  candidates find more (about 35% with 500), at the price of slower training and slower picks.
- In an experiment, the ranking model learned from five earlier weeks and was checked on 2-8 September. It reached 0.0355
  MAP@12, against 0.0237 for buy-again-90d in the same week. The number of trees was chosen on that same week, so 0.0355
  is slightly flattering. The tuning-week score above agrees with it.

## Photos

The full set of H&M photos may not fit on this computer's drive, so the plan is to use photos for a smaller set of
articles. The model already in use reads both text and photos into the same kind of vector, and the database has room
for both.

## Phase 6 results

**On the real H&M data, without a language model:** 100 scripted chats, 550 articles shown, 0 invented products or claims, 100% of
picks within the stated limits, and 19 in 20 answers within 0.14 seconds.

On made-up data: 100 scripted chats, 485 articles shown, 0 invented products or claims, 100% of
picks within the stated limits. With a stand-in model that lies on purpose, also 0. On a made-up catalogue of 106,000
articles an answer took about 0.3 seconds, with a limit of 1 second.

Not tested yet: Gemini itself, and how good the picks are. The 80 written requests in phase 7 measure that.

## Final score

Scored once, on 27 December 2026, for 16-22 September 2020: 5,052 customers who bought something. The model learned from sales up
to 15 September, with the settings chosen before. **Nothing about the model may be tuned any more, because this week is used up.**

| Recommender | MAP@12 | 95% interval | Recall@10 | NDCG@10 |
| --- | --- | --- | --- | --- |
| **ranker** | **0.03602** | 0.03246 to 0.03990 | 0.07320 | 0.05196 |
| buy-again-30d | 0.02581 | 0.02267 to 0.02929 | 0.05082 | 0.03666 |
| buy-again-14d | 0.02505 | 0.02200 to 0.02827 | 0.04981 | 0.03582 |
| buy-again-90d | 0.02481 | 0.02166 to 0.02787 | 0.04981 | 0.03547 |
| popular-7d | 0.00900 | 0.00735 to 0.01074 | 0.02273 | 0.01496 |

- Gain over buy-again-90d, the baseline chosen on the tuning week: 0.01120 (0.00885 to 0.01369), about 45% more. The bar is passed.
- buy-again-30d happened to be the best baseline this week. The model scores about 40% more than that one.
- The 200 candidates held 23.9% of the real purchases.
- **New customers do not benefit.** For the 424 customers without earlier purchases the model scored 0.0082 and best sellers 0.0117.
  The interval of that difference includes zero, so it may be chance. The shop already shows best sellers to people without orders.
- Every known age group gained.

## The bar for phase 5

The ranking model must beat buy-again-90d, which scores 0.02354 on the tuning week, with the 95% interval of its
MAP@12 gain above zero. **It does, so the shop uses it.** The final week confirmed it.

## Phase 7 steps

| Step | State |
| --- | --- |
| Final score | Done, see above |
| Database experiments | Built. Run `database_tests.bat` |
| 80-request test | Built. Needs `better_matching.bat` first, then two people to rate, see the README |
| Public site | Built and rehearsed. Needs accounts at GitHub, Neon and Render, see [GOING_ONLINE.md](GOING_ONLINE.md) |
| Report | [REPORT.md](REPORT.md), with gaps marked where a step above is still open |

## Deployment

The public site does not use H&M data. It has a shop that was invented for this project (`stylerank/open_catalogue.py`), because the
well-known open fashion sets contain other shops' photos with unclear rights. Visitors get a demo account with the purchases of an
invented shopper. The site keeps no personal accounts.

| Part | On this computer | Online |
| --- | --- | --- |
| Database | PostgreSQL 18 in Docker, H&M sample | PostgreSQL at Neon, invented shop, about 50 MB |
| Backend and shop | `python -m stylerank serve` | One Docker image at Render, about 290 MB of memory in a rehearsal |

`online.py` refuses to start with any other data than the invented shop, and `.dockerignore` keeps `data/` and `.env` out of the image.

Google's terms for the Gemini API, checked in December 2026: users must be 18 or older, the app may not be aimed at people
under 18, and visitors from the EEA, Switzerland and the UK need the paid tier. Say on the site that typed text goes to Google.

## Still to decide

- Photos. The shop draws each article from its type, name, colour and pattern.
