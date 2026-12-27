"""The public site's shop: products, texts, prices and shoppers that were all invented for this project.

Nothing here comes from H&M or any other shop, so it can be published. The files have the H&M format, so every other
step works unchanged. The shoppers have tastes, which gives the ranking model something real to learn, but scores on
this data say nothing about real people and must never be reported.
"""
import csv
import hashlib
import random
from datetime import timedelta
from pathlib import Path

import numpy as np

from . import config
from .demo_data import ARTICLE_COLUMNS, MARKER

W, M, G, B, S = "Womens", "Mens", "Girls", "Boys", "Baby"
# Type number, name, who wears it, materials, cuts, price range in points, occasions
TYPES = [
    (1, "Dress", (W, G), "linen cotton satin jersey velvet", "wrap midi shirt slip pleated", (28, 90), "wedding party office summer evening"),
    (2, "Skirt", (W, G), "denim cotton satin wool", "pleated midi mini wrap", (18, 55), "office party summer weekend"),
    (3, "Blouse", (W,), "cotton satin linen chiffon", "tie-neck loose puff-sleeve", (18, 50), "office evening summer"),
    (4, "Blazer", (W, M), "wool linen cotton", "tailored relaxed double-breasted", (45, 120), "office wedding evening"),
    (5, "Shirt", (M, W, B), "linen cotton denim flannel", "regular slim oversized", (16, 48), "office wedding summer weekend"),
    (6, "T-shirt", (W, M, G, B, S), "cotton jersey", "regular boxy slim", (6, 22), "everyday summer sport"),
    (7, "Trousers", (W, M, G, B), "cotton linen wool denim corduroy", "straight wide-leg slim cropped", (20, 70), "office everyday weekend travel"),
    (8, "Shorts", (W, M, G, B), "cotton linen denim", "regular high-waisted cargo", (12, 34), "beach summer travel"),
    (9, "Sweater", (W, M, G, B, S), "wool cotton cashmere", "chunky ribbed crew-neck roll-neck", (20, 85), "winter autumn weekend office"),
    (10, "Cardigan", (W, M, S), "wool cotton mohair", "cropped long ribbed", (22, 75), "autumn office weekend"),
    (11, "Hoodie", (W, M, G, B), "cotton fleece", "zip-up oversized regular", (18, 48), "sport weekend travel"),
    (12, "Coat", (W, M, G, B), "wool padded", "long double-breasted belted", (70, 190), "winter office evening"),
    (13, "Jacket", (W, M, G, B), "denim padded corduroy fleece", "cropped bomber hooded", (38, 120), "autumn rain travel weekend"),
    (14, "Leggings/Tights", (W, G), "jersey ribbed", "high-waisted seamless", (9, 30), "sport yoga winter"),
    (15, "Jumpsuit/Playsuit", (W, S), "cotton linen jersey", "belted wide-leg sleeveless", (18, 70), "party summer everyday"),
    (16, "Vest top", (W, M, G), "cotton ribbed jersey", "cropped slim racerback", (6, 18), "summer sport yoga"),
    (17, "Swimsuit", (W, G), "recycled", "classic low-back ruched", (16, 45), "beach holiday"),
    (18, "Sneakers", (W, M, G, B), "canvas leather", "low-top chunky slip-on", (30, 90), "everyday sport travel"),
    (19, "Boots", (W, M, G, B), "leather suede", "ankle chelsea lace-up", (45, 140), "winter autumn rain"),
    (20, "Sandals", (W, M, G), "leather suede", "strappy flat block-heel", (18, 60), "beach summer wedding"),
    (21, "Bag", (W, M), "leather canvas woven", "tote crossbody backpack", (18, 95), "office travel beach evening"),
    (22, "Scarf", (W, M), "wool cotton silk", "large checked fringed", (10, 40), "winter autumn office"),
    (23, "Hat/beanie", (W, M, G, B, S), "wool cotton straw", "ribbed wide-brim classic", (7, 28), "winter beach sport"),
]
COLOURS = [(1, "Black"), (2, "White"), (3, "Off White"), (4, "Grey"), (5, "Dark Grey"), (6, "Beige"), (7, "Brown"), (8, "Dark Blue"), (9, "Blue"),
           (10, "Light Blue"), (11, "Red"), (12, "Dark Red"), (13, "Green"), (14, "Dark Green"), (15, "Greenish Khaki"), (16, "Yellow"), (17, "Orange"),
           (18, "Pink"), (19, "Light Pink"), (20, "Purple"), (21, "Turquoise")]
PATTERNS = ["Solid"] * 6 + ["Stripe", "Stripe", "Check", "Dot", "All over pattern", "All over pattern"]
FOR = {
    "wedding": "A smart choice for a wedding or another formal day.", "party": "Made for a party, with room to dance.",
    "office": "Smart enough for work and the office.", "summer": "Light and airy on hot summer days.", "evening": "Elegant for an evening out.",
    "weekend": "Easy to wear on a relaxed weekend.", "everyday": "A simple basic for every day.", "sport": "Moves with you at the gym and during sport.",
    "beach": "Pack it for the beach.", "travel": "Comfortable on long journeys and travel days.", "winter": "Keeps you warm in winter.",
    "autumn": "A soft extra layer for autumn.", "rain": "Copes well with wind and rain.", "yoga": "Soft and stretchy for yoga.", "holiday": "Ready for a holiday by the sea.",
}
DETAILS = ["It has two side pockets.", "It has a soft lining.", "The seams are double-stitched.", "It has a small embroidered detail.", "The fabric is easy to care for.",
           "It has a hidden zip.", "The finish is slightly worn-in.", "It has contrasting edges.", ""]


def _articles(products: int, rng: random.Random) -> list[dict]:
    rows = []
    for n in range(products):
        number, kind, wearers, materials, cuts, (low, high), occasions = TYPES[n % len(TYPES)]
        wearer = wearers[0] if rng.random() < 0.45 else rng.choice(wearers)
        material, cut = rng.choice(materials.split()), rng.choice(cuts.split())
        first, second = rng.sample(occasions.split(), 2)
        base = kind.split("/")[0]
        price = rng.uniform(low, high) * (0.6 if wearer in (G, B, S) else 1)
        department = TYPES.index(TYPES[n % len(TYPES)]) * 10 + (W, M, G, B, S).index(wearer) + 100
        for k, (colour_id, colour) in enumerate(rng.sample(COLOURS, rng.randint(2, 5)), start=1):
            code = f"0{700001 + n * 13}"
            row = dict.fromkeys(ARTICLE_COLUMNS, "1")
            row.update(article_id=f"{code}{k:03d}", product_code=code, prod_name=f"{cut.capitalize()} {material} {base.lower()}",
                       product_type_no=number, product_type_name=kind, product_group_name="Clothing",
                       graphical_appearance_name=rng.choice(PATTERNS), colour_group_code=colour_id, colour_group_name=colour,
                       department_no=department, department_name=f"{wearer} {base}", section_name=f"{wearer} Collection",
                       detail_desc=f"{cut.capitalize()} {material} {base.lower()}. {FOR[first]} {FOR[second]} {rng.choice(DETAILS)}".strip(),
                       _price=price / 1000)
            rows.append(row)
    return rows


def _purchases(articles: list[dict], customers: int, seed: int) -> list[tuple[int, int, int]]:
    """(customer, article, days before the end). Each customer favours a few types, colours and one kind of wearer."""
    rng = np.random.default_rng(seed)
    kinds, colours = np.array([a["product_type_no"] for a in articles]), np.array([a["colour_group_code"] for a in articles])
    wearers = np.array([a["department_no"] % 10 for a in articles])
    products = np.array([int(a["product_code"]) for a in articles])
    prices = np.array([a["_price"] for a in articles])
    popular = rng.pareto(1.6, len(articles)) + 0.15
    peak, width = rng.uniform(0, 330, len(articles)), rng.uniform(40, 220, len(articles))  # every article has its season
    bought = []
    for customer in range(customers):
        taste = popular * np.where(wearers == rng.choice(5, p=[0.5, 0.27, 0.09, 0.09, 0.05]), 1.0, 0.04)
        taste = taste * np.where(np.isin(kinds, rng.choice(len(TYPES), 5, replace=False) + 1), 1.0, 0.12)
        taste = taste * np.where(np.isin(colours, rng.choice(len(COLOURS), 5, replace=False) + 1), 1.0, 0.25)
        taste = taste * np.exp(-np.abs(np.log(prices / np.quantile(prices, rng.uniform(0.15, 0.85)))))
        owned: list[int] = []
        for days in np.sort(rng.exponential(110, rng.integers(1, 14)).astype(int))[::-1]:
            if days > 360:
                continue
            for _ in range(rng.integers(1, 4)):
                if owned and rng.random() < 0.22:  # the same thing again, or the same product in another colour
                    again = owned[rng.integers(len(owned))]
                    choice = again if rng.random() < 0.6 else int(rng.choice(np.flatnonzero(products == products[again])))
                else:
                    now = taste * np.exp(-((peak - days) / width) ** 2)
                    choice = int(rng.choice(len(articles), p=now / now.sum()))
                owned.append(choice)
                bought.append((customer, choice, int(days)))
    return bought


def write_open_catalogue(out_dir: Path, customers: int = 6000, products: int = 805, seed: int = 11) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / MARKER).write_text("This shop is invented. Never report scores from it.\n")
    rng = random.Random(seed)
    articles = _articles(products, rng)
    with (out_dir / "articles.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ARTICLE_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(articles)
    ids = [hashlib.sha256(f"open-{seed}-{n}".encode()).hexdigest() for n in range(customers)]
    with (out_dir / "customers.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["customer_id", "FN", "Active", "club_member_status", "fashion_news_frequency", "age", "postal_code"])
        writer.writerows([customer, "", "", "ACTIVE", "NONE", rng.randint(18, 75), "open"] for customer in ids)
    rows = sorted(((config.TEST_END - timedelta(days=days)).isoformat(), ids[customer], articles[article]["article_id"],
                   f"{articles[article]['_price']:.8f}", 2 if (customer + article) % 3 else 1)
                  for customer, article, days in _purchases(articles, customers, seed))
    with (out_dir / "transactions_train.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["t_dat", "customer_id", "article_id", "price", "sales_channel_id"])
        writer.writerows(rows)
