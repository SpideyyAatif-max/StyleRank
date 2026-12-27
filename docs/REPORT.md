# StyleRank: what was built and what it achieved

StyleRank is a fashion shop that learns what its customers buy, and an assistant that turns a typed wish into five real articles with
reasons. It is a personal project. Everything below was measured on the H&M Personalized Fashion Recommendations data, unless it says
otherwise. That data may not be shared, so it is not in this repository, and the public site shows an invented shop.

## The question

Can a model predict what a customer buys next week better than simple rules? And can a chat assistant use it without ever inventing a
product, a price or a promise?

## Predicting next week's purchases

100,000 customers were sampled from the data, with their 2.3 million purchases from September 2018 to September 2020.

1. **Shortlist.** Six sources pick 200 of the 105,542 articles per customer: bought before, other colours of those, bought together, best
   sellers in the customer's favourite departments, best sellers in the age group, and best sellers overall.
2. **Ranking.** A LightGBM model orders the 200, using 27 facts such as days since the last purchase, sales of the last day and price
   compared with what the customer usually pays. It learned from six past weeks.

Settings were chosen on weeks up to 15 September 2020. The last week was scored once, at the end.

| 16 to 22 September 2020, 5,052 customers | MAP@12 | 95% interval | Purchases found in the first 10 |
| --- | --- | --- | --- |
| **Ranking model** | **0.0360** | 0.0325 to 0.0399 | 7.3% |
| What the customer bought in the last 90 days, then best sellers | 0.0248 | 0.0217 to 0.0279 | 5.0% |
| Best sellers of the last 7 days | 0.0090 | 0.0074 to 0.0107 | 2.3% |

The gain over the stronger simple rule is 0.0112 (0.0089 to 0.0137), about 45%. On the week used for tuning it was 47%, so the result
did not come from tuning. For context, the winning team of the Kaggle competition reached about 0.037, on all customers and another
week, so the two numbers cannot be compared directly.

**Where it does not help:** 424 of these customers had no earlier purchases. For them the model scored 0.0082 and best sellers 0.0117. The
difference may be chance, but there is no sign of a gain.

## The assistant

A language model has two narrow jobs: turn the request into fixed fields and, where it may see products, word the reasons. The database
picks the articles, and plain code checks every sentence. Without a language model, word matching reads the request.

| Check | Result | Pass mark |
| --- | --- | --- |
| Invented products or claims in 100 scripted chats, 25 of them tricks | 0 | 0 |
| Picks that respect every stated limit | 100% of those checked | 95% |
| Time for 19 in 20 answers, without a language model | 0.14 s | 1 s |

A stand-in language model that lies on purpose was also tried, on made-up data. It exposed a real mistake: the assistant repeated words
that the model had invented. After the fix, none of its lies reached the screen. With the safety check switched off, the same test
does find them, so it is able to fail.

**Privacy.** The first plan sent product details to an online language model. The data's rules do not allow that, so an online model now gets
only what the shopper typed.

## The database

PostgreSQL enforces the rules itself: a sale cannot take stock below zero, shoppers can read only their own rows, and the assistant's
database role can read the catalogue and nothing else.

**Still to come:** the timings on the full data, from `database_tests.bat`. In a rehearsal on a made-up shop of the same size, 200 shoppers
ordering at the same moment never oversold anything in ten rounds. A careless version of the same code oversold 1,950 units.

## Still open

- Whether people find that the assistant's picks fit: the 80-request test needs two people.
- The assistant with a real language model.
- Matching by photo. The shop has no photos yet, so matching uses the product texts.

## What went wrong on the way

- Settings from one database experiment leaked into the next, which made the first timings meaningless. The query plans gave it away. The
  code now refuses to run in a way that allows it, and a test guards that.
- The H&M data has no chats, so the balance between a request and buying habits cannot be learned from it. It is a first guess of 70 to 30
  until the 20 tuning requests are rated.
- Stock levels are made up and prices are disguised in the source, so nothing here says anything about real stock or money.
