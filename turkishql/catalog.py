"""Schema catalog: the single source of truth for the demo database.

It is used to (1) create the SQLite tables, (2) render the schema for the LLM prompt and
(3) drive schema linking (Turkish synonyms of tables/columns, columns whose values are linked).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    description: str  # Turkish description shown to the LLM
    synonyms: tuple[str, ...] = ()  # Turkish words that point to this column
    pk: bool = False
    fk: str | None = None  # "table.column"
    link_values: bool = False  # distinct values are used for value linking


@dataclass(frozen=True)
class Table:
    name: str
    description: str
    synonyms: tuple[str, ...]
    columns: tuple[Column, ...]

    def column(self, name: str) -> Column:
        return next(c for c in self.columns if c.name == name)


TABLES: tuple[Table, ...] = (
    Table(
        "branches",
        "Zincirin şubeleri (mağazaları).",
        ("şube", "mağaza", "dükkan", "lokasyon", "branch", "store"),
        (
            Column("branch_id", "INTEGER", "Şube kimliği", pk=True),
            Column("name", "TEXT", "Şube adı (ör. 'Kadıköy Şubesi')", ("şube adı",), link_values=True),
            Column("city", "TEXT", "Şubenin bulunduğu il", ("şehir", "il", "city"), link_values=True),
            Column("district", "TEXT", "Şubenin bulunduğu ilçe", ("ilçe", "semt"), link_values=True),
            Column("opened_date", "TEXT", "Açılış tarihi (YYYY-MM-DD)", ("açılış", "açıldı")),
        ),
    ),
    Table(
        "categories",
        "Ürün kategorileri.",
        ("kategori", "ürün grubu", "category"),
        (
            Column("category_id", "INTEGER", "Kategori kimliği", pk=True),
            Column("name", "TEXT", "Kategori adı", ("kategori adı",), link_values=True),
        ),
    ),
    Table(
        "products",
        "Satılan ürünler (menü). unit_price güncel liste fiyatıdır.",
        ("ürün", "menü", "mal", "çeşit", "product", "item"),
        (
            Column("product_id", "INTEGER", "Ürün kimliği", pk=True),
            Column("name", "TEXT", "Ürün adı", ("ürün adı",), link_values=True),
            Column("category_id", "INTEGER", "Kategori", fk="categories.category_id"),
            Column("unit_price", "REAL", "Güncel liste satış fiyatı (TL)", ("fiyat", "liste fiyatı", "price")),
            Column("unit_cost", "REAL", "Birim maliyet (TL)", ("maliyet", "cost")),
            Column("stock_quantity", "INTEGER", "Depodaki stok adedi", ("stok", "envanter", "stock")),
            Column("is_active", "INTEGER", "1 = satışta, 0 = menüden kaldırıldı", ("aktif", "satışta", "pasif")),
        ),
    ),
    Table(
        "customers",
        "Sadakat programına kayıtlı müşteriler.",
        ("müşteri", "üye", "kullanıcı", "customer", "alıcı"),
        (
            Column("customer_id", "INTEGER", "Müşteri kimliği", pk=True),
            Column("first_name", "TEXT", "Ad", ("ad", "isim")),
            Column("last_name", "TEXT", "Soyad", ("soyad", "soyisim")),
            Column("gender", "TEXT", "Cinsiyet: 'K' (kadın) veya 'E' (erkek)", ("cinsiyet", "kadın", "erkek")),
            Column("birth_year", "INTEGER", "Doğum yılı", ("doğum", "yaş$", "yaşı$", "yaşında$", "yaşları$", "yaşlı$")),
            Column("city", "TEXT", "Müşterinin yaşadığı il", ("şehir", "il"), link_values=True),
            Column("signup_date", "TEXT", "Sadakat programına kayıt tarihi (YYYY-MM-DD)", ("kayıt", "üyelik")),
            Column("loyalty_tier", "TEXT", "Sadakat seviyesi: 'Standart', 'Gümüş', 'Altın'",
                   ("sadakat", "seviye", "üyelik seviyesi"), link_values=True),
        ),
    ),
    Table(
        "employees",
        "Şubelerde çalışan personel.",
        ("çalışan", "personel", "eleman", "işçi", "employee", "kasiyer", "barista", "müdür"),
        (
            Column("employee_id", "INTEGER", "Çalışan kimliği", pk=True),
            Column("first_name", "TEXT", "Ad", ("ad", "isim")),
            Column("last_name", "TEXT", "Soyad", ("soyad",)),
            Column("branch_id", "INTEGER", "Çalıştığı şube", fk="branches.branch_id"),
            Column("role", "TEXT", "Görev: 'Müdür', 'Barista', 'Kasiyer'", ("görev", "pozisyon", "rol"),
                   link_values=True),
            Column("hire_date", "TEXT", "İşe başlama tarihi (YYYY-MM-DD)", ("işe başlama", "işe giriş")),
            Column("monthly_salary", "REAL", "Aylık brüt maaş (TL)", ("maaş", "ücret", "salary")),
        ),
    ),
    Table(
        "orders",
        "Siparişler / satış fişleri. Bir sipariş birden çok kalem (order_items) içerir.",
        ("sipariş", "satış", "fiş", "işlem", "alışveriş", "order", "sale"),
        (
            Column("order_id", "INTEGER", "Sipariş kimliği", pk=True),
            Column("customer_id", "INTEGER", "Müşteri (üye olmayan müşteride NULL)", fk="customers.customer_id"),
            Column("branch_id", "INTEGER", "Siparişin verildiği şube", fk="branches.branch_id"),
            Column("employee_id", "INTEGER", "Siparişi alan çalışan", fk="employees.employee_id"),
            Column("order_date", "TEXT", "Sipariş tarihi ve saati (YYYY-MM-DD HH:MM:SS)",
                   ("tarih", "gün", "ay", "yıl", "saat", "date")),
            Column("payment_method", "TEXT", "Ödeme yöntemi: 'Nakit', 'Kredi Kartı', 'Mobil Ödeme'",
                   ("ödeme", "ödeme yöntemi", "nakit", "kart"), link_values=True),
            Column("channel", "TEXT", "Satış kanalı: 'Mağaza', 'Online', 'Paket Servis'",
                   ("kanal", "online", "paket"), link_values=True),
            Column("status", "TEXT", "Durum: 'Tamamlandı', 'İptal', 'İade'", ("durum", "iptal", "iade"),
                   link_values=True),
        ),
    ),
    Table(
        "order_items",
        "Sipariş kalemleri: hangi siparişte hangi üründen kaç adet, hangi fiyattan satıldı.",
        ("kalem", "satılan", "adet", "sepet", "line item"),
        (
            Column("order_item_id", "INTEGER", "Kalem kimliği", pk=True),
            Column("order_id", "INTEGER", "Sipariş", fk="orders.order_id"),
            Column("product_id", "INTEGER", "Ürün", fk="products.product_id"),
            Column("quantity", "INTEGER", "Adet", ("adet", "miktar", "tane")),
            Column("unit_price", "REAL", "Satış anındaki birim fiyat (TL)", ("satış fiyatı",)),
            Column("discount_rate", "REAL", "İndirim oranı, 0 ile 1 arası (0.10 = %10)", ("indirim", "kampanya")),
        ),
    ),
)

# Business glossary: definitions that the LLM must follow. Keys are Turkish trigger stems.
GLOSSARY: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] = (
    (("ciro", "gelir", "hasılat", "satış tutar", "kazanç", "revenue"),
     "Ciro (gelir) = SUM(order_items.quantity * order_items.unit_price * (1 - order_items.discount_rate)), "
     "yalnızca orders.status = 'Tamamlandı' olan siparişler.",
     ("orders", "order_items")),
    (("kâr$", "kârı$", "kârlı$", "kârlılık$", "kârını$", "karlılık$", "brüt kâr", "profit"),
     "Brüt kâr = SUM(order_items.quantity * (order_items.unit_price * (1 - order_items.discount_rate) - products.unit_cost)), "
     "yalnızca orders.status = 'Tamamlandı'.",
     ("orders", "order_items", "products")),
    (("sepet ortalama", "ortalama sepet", "ortalama sipariş tutar", "sipariş başına"),
     "Ortalama sepet tutarı = ciro / COUNT(DISTINCT orders.order_id), yalnızca 'Tamamlandı' siparişler.",
     ("orders", "order_items")),
    (("satış adedi", "kaç adet", "en çok satan", "en çok satılan", "en az satan", "satılan adet"),
     "Satış adedi = SUM(order_items.quantity), yalnızca orders.status = 'Tamamlandı'.",
     ("orders", "order_items")),
    (("sipariş sayısı", "kaç sipariş", "sipariş adedi"),
     "Sipariş sayısı = COUNT(DISTINCT orders.order_id). Soru aksini söylemiyorsa yalnızca 'Tamamlandı' siparişler.",
     ("orders",)),
    (("yaş$", "yaşı$", "yaşları$", "yaş ortalaması", "yaş grub"),
     "Yaş = referans yılı - customers.birth_year.",
     ("customers",)),
)

TABLE_BY_NAME = {t.name: t for t in TABLES}


def foreign_keys() -> list[tuple[str, str, str, str]]:
    """(from_table, from_col, to_table, to_col) for every FK."""
    out = []
    for t in TABLES:
        for c in t.columns:
            if c.fk:
                tt, tc = c.fk.split(".")
                out.append((t.name, c.name, tt, tc))
    return out


def create_table_sql(table: Table) -> str:
    cols = []
    for c in table.columns:
        line = f"  {c.name} {c.type}"
        if c.pk:
            line += " PRIMARY KEY"
        if c.fk:
            tt, tc = c.fk.split(".")
            line += f" REFERENCES {tt}({tc})"
        cols.append(line)
    return f"CREATE TABLE {table.name} (\n" + ",\n".join(cols) + "\n);"


def render_schema(table_names: list[str] | None = None, with_comments: bool = True) -> str:
    """DDL for the prompt. With comments it also carries the Turkish column descriptions."""
    names = table_names or [t.name for t in TABLES]
    blocks = []
    for t in TABLES:
        if t.name not in names:
            continue
        if not with_comments:
            blocks.append(create_table_sql(t))
            continue
        lines = [f"-- {t.description}", f"CREATE TABLE {t.name} ("]
        for i, c in enumerate(t.columns):
            sep = "," if i < len(t.columns) - 1 else ""
            extra = " PRIMARY KEY" if c.pk else ""
            if c.fk:
                tt, tc = c.fk.split(".")
                extra += f" REFERENCES {tt}({tc})"
            lines.append(f"  {c.name} {c.type}{extra}{sep}  -- {c.description}")
        lines.append(");")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def sqlglot_schema() -> dict[str, dict[str, str]]:
    return {t.name: {c.name: c.type for c in t.columns} for t in TABLES}
