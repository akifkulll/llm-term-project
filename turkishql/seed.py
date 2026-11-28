"""Deterministic generator for the demo database of a fictional Turkish coffee & bakery chain.

All data is synthetic (fixed random seed), so the database - and therefore every gold answer in the
test set - is identical on every machine. Run:  python -m turkishql.seed
"""
from __future__ import annotations

import random
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from .catalog import TABLES, create_table_sql
from .config import settings

SEED = 42
START = date(2025, 1, 1)

BRANCHES = [
    ("Kadıköy Şubesi", "İstanbul", "Kadıköy", "2019-03-15", 1.5),
    ("Beşiktaş Şubesi", "İstanbul", "Beşiktaş", "2020-06-01", 1.3),
    ("Şişli Şubesi", "İstanbul", "Şişli", "2022-09-10", 1.1),
    ("Çankaya Şubesi", "Ankara", "Çankaya", "2021-02-20", 1.2),
    ("Alsancak Şubesi", "İzmir", "Konak", "2021-11-05", 1.0),
    ("Nilüfer Şubesi", "Bursa", "Nilüfer", "2023-04-12", 0.8),
    ("Muratpaşa Şubesi", "Antalya", "Muratpaşa", "2024-05-18", 0.9),
    ("Tepebaşı Şubesi", "Eskişehir", "Tepebaşı", "2025-09-01", 0.6),
]

CATEGORIES = ["Sıcak İçecekler", "Soğuk İçecekler", "Tatlılar", "Fırın Ürünleri", "Sandviçler", "Paketli Ürünler"]

# name, category index, price (TL, 2026 list price), cost, seasonal ("hot"/"cold"/None), active
PRODUCTS = [
    ("Türk Kahvesi", 0, 85, 22, "hot", 1), ("Filtre Kahve", 0, 95, 25, "hot", 1),
    ("Americano", 0, 105, 27, "hot", 1), ("Latte", 0, 125, 35, "hot", 1),
    ("Cappuccino", 0, 125, 34, "hot", 1), ("Mocha", 0, 135, 40, "hot", 1),
    ("Çay", 0, 30, 6, "hot", 1), ("Sahlep", 0, 110, 30, "hot", 1),
    ("Sıcak Çikolata", 0, 120, 36, "hot", 1),
    ("Ice Latte", 1, 135, 37, "cold", 1), ("Cold Brew", 1, 130, 33, "cold", 1),
    ("Limonata", 1, 90, 20, "cold", 1), ("Ayran", 1, 40, 12, "cold", 1),
    ("Frappe", 1, 145, 42, "cold", 1), ("Meyveli Soda", 1, 45, 14, "cold", 1),
    ("Cheesecake", 2, 150, 50, None, 1), ("Baklava", 2, 160, 60, None, 1),
    ("Sütlaç", 2, 95, 28, None, 1), ("Brownie", 2, 110, 32, None, 1),
    ("Tiramisu", 2, 155, 52, None, 1), ("Waffle", 2, 170, 55, None, 0),
    ("Simit", 3, 25, 7, None, 1), ("Poğaça", 3, 35, 10, None, 1),
    ("Açma", 3, 35, 10, None, 1), ("Kruvasan", 3, 75, 22, None, 1),
    ("Çikolatalı Kruvasan", 3, 90, 28, None, 1), ("Börek", 3, 70, 24, None, 1),
    ("Kaşarlı Tost", 4, 120, 40, None, 1), ("Karışık Tost", 4, 140, 50, None, 1),
    ("Ton Balıklı Sandviç", 4, 165, 62, None, 1), ("Hindi Füme Sandviç", 4, 160, 58, None, 1),
    ("Vegan Wrap", 4, 150, 55, None, 0),
    ("Filtre Kahve Çekirdeği 250g", 5, 320, 140, None, 1), ("Türk Kahvesi 100g", 5, 110, 45, None, 1),
    ("Termos Bardak", 5, 450, 190, None, 1),
]

FIRST_F = ["Ayşe", "Fatma", "Zeynep", "Elif", "Merve", "Esra", "Büşra", "Selin", "Deniz", "İrem",
           "Ece", "Gizem", "Özge", "Şeyma", "Nur", "Ceren", "Defne", "Duygu", "Hande", "Melis"]
FIRST_M = ["Mehmet", "Ahmet", "Mustafa", "Ali", "Hüseyin", "Emre", "Burak", "Can", "Murat", "Oğuz",
           "Kerem", "Berk", "Eren", "Barış", "Serkan", "Umut", "Yusuf", "Onur", "İsmail", "Çağrı"]
LAST = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Yıldız", "Yıldırım", "Öztürk", "Aydın", "Özdemir",
        "Arslan", "Doğan", "Kılıç", "Aslan", "Çetin", "Kara", "Koç", "Kurt", "Özkan", "Şimşek", "Polat", "Erdoğan"]
CUSTOMER_CITIES = ["İstanbul"] * 6 + ["Ankara"] * 2 + ["İzmir"] * 2 + ["Bursa", "Antalya", "Eskişehir", "Kocaeli", "Konya"]


def _daterange(a: date, b: date):
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


def _price_factor(d: date) -> float:
    """Prices were raised on 2025-07-01 and 2026-01-01 (inflation). 2026 prices are the list prices."""
    if d < date(2025, 7, 1):
        return 0.70
    if d < date(2026, 1, 1):
        return 0.82
    return 1.0


def build(db_path: Path | None = None, force: bool = False) -> Path:
    db_path = Path(db_path or settings.db_path)
    if db_path.exists() and not force:
        return db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()

    rnd = random.Random(SEED)
    end = date.fromisoformat(settings.reference_date)
    con = sqlite3.connect(tmp)
    cur = con.cursor()
    for t in TABLES:
        cur.execute(create_table_sql(t))

    # branches
    for i, (name, city, district, opened, _) in enumerate(BRANCHES, 1):
        cur.execute("INSERT INTO branches VALUES (?,?,?,?,?)", (i, name, city, district, opened))
    for i, name in enumerate(CATEGORIES, 1):
        cur.execute("INSERT INTO categories VALUES (?,?)", (i, name))
    for i, (name, cat, price, cost, _, active) in enumerate(PRODUCTS, 1):
        stock = rnd.randint(0, 400)
        cur.execute("INSERT INTO products VALUES (?,?,?,?,?,?,?)",
                    (i, name, cat + 1, float(price), float(cost), stock, active))

    # employees: 1 manager, 2-3 baristas, 1-2 cashiers per branch
    emp_by_branch: dict[int, list[tuple[int, str]]] = {}
    eid = 0
    for b, (_, _, _, opened, _) in enumerate(BRANCHES, 1):
        roles = ["Müdür"] + ["Barista"] * rnd.randint(2, 3) + ["Kasiyer"] * rnd.randint(1, 2)
        for role in roles:
            eid += 1
            female = rnd.random() < 0.5
            first = rnd.choice(FIRST_F if female else FIRST_M)
            hire = max(date.fromisoformat(opened), START - timedelta(days=rnd.randint(0, 900)))
            hire = hire + timedelta(days=rnd.randint(0, 300))
            base = {"Müdür": 85000, "Barista": 42000, "Kasiyer": 38000}[role]
            salary = round(base * rnd.uniform(0.9, 1.15), -2)
            cur.execute("INSERT INTO employees VALUES (?,?,?,?,?,?,?)",
                        (eid, first, rnd.choice(LAST), b, role, hire.isoformat(), salary))
            emp_by_branch.setdefault(b, []).append((eid, hire.isoformat()))

    # customers
    n_customers = 600
    span = (end - date(2023, 1, 1)).days
    for cid in range(1, n_customers + 1):
        female = rnd.random() < 0.55
        tier = rnd.choices(["Standart", "Gümüş", "Altın"], weights=[70, 22, 8])[0]
        signup = date(2023, 1, 1) + timedelta(days=rnd.randint(0, span))
        cur.execute("INSERT INTO customers VALUES (?,?,?,?,?,?,?,?)", (
            cid, rnd.choice(FIRST_F if female else FIRST_M), rnd.choice(LAST), "K" if female else "E",
            rnd.randint(1958, 2007), rnd.choice(CUSTOMER_CITIES), signup.isoformat(), tier))

    customers = cur.execute("SELECT customer_id, city, signup_date FROM customers").fetchall()
    cust_by_city: dict[str, list[tuple[int, str]]] = {}
    for cid, city, signup in customers:
        cust_by_city.setdefault(city, []).append((cid, signup))

    # orders
    oid = 0
    item_id = 0
    for d in _daterange(START, end):
        month = d.month
        summer = month in (6, 7, 8, 9)
        winter = month in (12, 1, 2)
        weekend = d.weekday() >= 5
        for b, (_, city, _, opened, weight) in enumerate(BRANCHES, 1):
            if d < date.fromisoformat(opened):
                continue
            n = int(rnd.gauss(4.0 * weight * (1.35 if weekend else 1.0), 1.2))
            for _ in range(max(n, 0)):
                oid += 1
                ts = datetime(d.year, d.month, d.day, rnd.choices(range(7, 23), weights=[
                    3, 6, 8, 6, 5, 6, 7, 6, 5, 5, 6, 6, 5, 4, 3, 2])[0], rnd.randint(0, 59), rnd.randint(0, 59))
                customer = None
                if rnd.random() < 0.62:
                    pool = cust_by_city.get(city) if rnd.random() < 0.85 else None
                    pool = pool or [(c, s) for c, _, s in customers]
                    cid, signup = rnd.choice(pool)
                    if signup <= d.isoformat():
                        customer = cid
                channel = rnd.choices(["Mağaza", "Online", "Paket Servis"], weights=[72, 16, 12])[0]
                payment = rnd.choices(["Kredi Kartı", "Nakit", "Mobil Ödeme"],
                                      weights=[55, 18 if d.year == 2025 else 12, 27 if d.year == 2025 else 33])[0]
                if channel == "Online" and payment == "Nakit":
                    payment = "Kredi Kartı"
                status = rnd.choices(["Tamamlandı", "İptal", "İade"], weights=[94, 4, 2])[0]
                staff = [e for e, h in emp_by_branch[b] if h <= d.isoformat()] or [e for e, _ in emp_by_branch[b]]
                emp = rnd.choice(staff)
                cur.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)",
                            (oid, customer, b, emp, ts.strftime("%Y-%m-%d %H:%M:%S"), payment, channel, status))
                # items
                weights = []
                for (_, _, _, _, season, active) in PRODUCTS:
                    w = 1.0
                    if season == "cold":
                        w = 2.2 if summer else (0.35 if winter else 0.9)
                    elif season == "hot":
                        w = 0.6 if summer else (1.8 if winter else 1.2)
                    if not active and d >= date(2026, 6, 1):
                        w = 0.0  # removed from the menu in June 2026
                    weights.append(w)
                k = rnd.choices([1, 2, 3, 4, 5], weights=[30, 35, 20, 10, 5])[0]
                chosen = set()
                for _ in range(k):
                    p = rnd.choices(range(len(PRODUCTS)), weights=weights)[0]
                    if p in chosen:
                        continue
                    chosen.add(p)
                    price = round(PRODUCTS[p][2] * _price_factor(d), 2)
                    qty = rnd.choices([1, 2, 3], weights=[75, 20, 5])[0]
                    disc = 0.0
                    if customer is not None:
                        disc = rnd.choices([0.0, 0.05, 0.10, 0.15], weights=[70, 15, 10, 5])[0]
                    item_id += 1
                    cur.execute("INSERT INTO order_items VALUES (?,?,?,?,?,?)",
                                (item_id, oid, p + 1, qty, price, disc))

    cur.execute("CREATE INDEX ix_orders_date ON orders(order_date)")
    cur.execute("CREATE INDEX ix_orders_branch ON orders(branch_id)")
    cur.execute("CREATE INDEX ix_items_order ON order_items(order_id)")
    cur.execute("CREATE INDEX ix_items_product ON order_items(product_id)")
    con.commit()
    con.close()
    if db_path.exists():
        db_path.unlink()
    tmp.rename(db_path)
    return db_path


if __name__ == "__main__":
    import sys

    path = build(force="--force" in sys.argv)
    con = sqlite3.connect(path)
    for t in TABLES:
        print(f"{t.name:12s} {con.execute(f'SELECT COUNT(*) FROM {t.name}').fetchone()[0]:>7d} rows")
    print(f"-> {path}")
