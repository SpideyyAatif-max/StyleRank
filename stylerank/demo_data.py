"""Write small MADE-UP files in the H&M format, so the project runs before the real download.

Never report results from this data. It copies the format of the real files, not their patterns.
"""
import csv
import hashlib
import random
from datetime import date, timedelta
from pathlib import Path

MARKER = "MADE_UP.txt"
ARTICLE_COLUMNS = """article_id product_code prod_name product_type_no product_type_name product_group_name
graphical_appearance_no graphical_appearance_name colour_group_code colour_group_name perceived_colour_value_id
perceived_colour_value_name perceived_colour_master_id perceived_colour_master_name department_no department_name
index_code index_name index_group_no index_group_name section_no section_name garment_group_no garment_group_name
detail_desc""".split()

TYPES = [(265, "Dress", "Garment Full body"), (262, "Jacket", "Garment Upper body"),
         (258, "Blouse", "Garment Upper body"), (272, "Trousers", "Garment Lower body"),
         (275, "Skirt", "Garment Lower body"), (252, "Sweater", "Garment Upper body")]
COLOURS = [(9, "Black"), (10, "White"), (73, "Dark Blue"), (51, "Light Pink"), (19, "Greenish Khaki")]
DEPARTMENTS = [(1201, "Occasion", "Womens Tailoring"), (1322, "Everyday", "Womens Everyday Collection"),
               (5883, "Smart Menswear", "Mens Suits & Tailoring")]
STYLES = ["Linen", "Satin", "Cotton", "Knitted", "Pleated", "Tailored"]


def write_demo(out_dir: Path, customers: int = 2000, products: int = 300, seed: int = 7) -> None:
    rng = random.Random(seed)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Later steps look for this file, so scores from made-up data are always labelled.
    (out_dir / MARKER).write_text("This data is made up. Never report results from it.\n")

    articles = []
    for n in range(products):
        code = f"0{100000 + n * 37}"
        kind, department = rng.choice(TYPES), rng.choice(DEPARTMENTS)
        name = f"{rng.choice(STYLES)} {kind[1]}"
        for k, colour in enumerate(rng.sample(COLOURS, rng.randint(1, 4)), start=1):
            row = dict.fromkeys(ARTICLE_COLUMNS, "1")
            row.update(article_id=f"{code}{k:03d}", product_code=code, prod_name=name,
                       product_type_no=kind[0], product_type_name=kind[1], product_group_name=kind[2],
                       graphical_appearance_name=rng.choice(["Solid", "Stripe", "All over pattern"]),
                       colour_group_code=colour[0], colour_group_name=colour[1],
                       department_no=department[0], department_name=department[1], section_name=department[2],
                       detail_desc="" if rng.random() < 0.02 else
                       f'{name} in {colour[1].lower()}, with a "relaxed" fit, for work or weekends.')
            articles.append(row)
    with (out_dir / "articles.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ARTICLE_COLUMNS)
        writer.writeheader()
        writer.writerows(articles)

    ids = [hashlib.sha256(f"demo-{seed}-{n}".encode()).hexdigest() for n in range(customers)]
    with (out_dir / "customers.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["customer_id", "FN", "Active", "club_member_status", "fashion_news_frequency", "age", "postal_code"])
        for customer in ids:
            age = "" if rng.random() < 0.02 else rng.randint(16, 80)
            writer.writerow([customer, "", "", "ACTIVE", "NONE", age, "demo"])

    # The last article is never sold, as happens in the real data.
    sellable = [a["article_id"] for a in articles[:-1]]
    price = {a: rng.uniform(0.008, 0.09) for a in sellable}
    weights = [1 / (rank + 5) for rank in range(len(sellable))]
    last_day = date(2020, 9, 22)
    rows = []
    for customer in ids:
        for _ in range(rng.randint(1, 8)):
            day = last_day - timedelta(days=int(rng.triangular(0, 200, 0)))
            channel = 2 if rng.random() < 0.7 else 1
            for article in rng.choices(sellable, weights, k=rng.randint(1, 4)):
                rows.append((day.isoformat(), customer, article, f"{price[article]:.16f}", channel))
    rows.sort()
    with (out_dir / "transactions_train.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["t_dat", "customer_id", "article_id", "price", "sales_channel_id"])
        writer.writerows(rows)
