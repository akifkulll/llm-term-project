"""Prompt construction for every method (TurkishQL and the baselines it is compared against)."""
from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache

import sqlglot
from sqlglot import exp

from .catalog import render_schema
from .config import ROOT_DIR, settings
from .linking import LinkResult
from .textutil import stem, tokens

SYSTEM_TURKISHQL = """Sen Türkçe (veya İngilizce) iş sorularını SQLite sorgularına çeviren uzman bir veri analistisin.
Kurallar:
1. Yalnızca tek bir SQLite SELECT sorgusu yaz (WITH kullanabilirsin). Veritabanını asla değiştirme.
2. Yalnızca verilen tablo ve kolonları kullan. Metin değerlerini "Sorudaki değerler" bölümünde yazıldığı gibi kullan.
3. İş sözlüğündeki tanımlara birebir uy (ör. ciro, kâr).
4. date('now') veya CURRENT_DATE kullanma; "bugün" referans tarihtir, tarih sabitlerini 'YYYY-MM-DD' olarak yaz.
5. Tarihler TEXT: ay için strftime('%Y-%m', order_date), yıl için strftime('%Y', order_date) kullan.
6. Para değerlerini ROUND(..., 2) ile yuvarla. Sıralama gerekiyorsa ORDER BY kullan, "en çok/ilk N" için LIMIT N ekle.
7. Kolonlara anlamlı takma adlar ver (AS ciro, AS siparis_sayisi ...).
Yanıtını yalnızca tek bir ```sql ... ``` bloğu olarak ver."""

SYSTEM_BASELINE = """You translate questions into SQLite queries. Return only one SQL query in a ```sql``` block."""


def date_hints(ref: str | None = None) -> str:
    d = date.fromisoformat(ref or settings.reference_date)
    first_this = d.replace(day=1)
    last_prev = first_this - timedelta(days=1)
    first_prev = last_prev.replace(day=1)
    monday = d - timedelta(days=d.weekday())
    return "\n".join([
        f"- Bugün (referans tarih): {d.isoformat()}",
        f"- Bu ay: {first_this.isoformat()} .. {d.isoformat()}",
        f"- Geçen ay: {first_prev.isoformat()} .. {last_prev.isoformat()}",
        f"- Bu hafta: {monday.isoformat()} .. {d.isoformat()}  | Geçen hafta: "
        f"{(monday - timedelta(days=7)).isoformat()} .. {(monday - timedelta(days=1)).isoformat()}",
        f"- Bu yıl: {d.year}-01-01 .. {d.isoformat()}  | Geçen yıl: {d.year - 1}-01-01 .. {d.year - 1}-12-31",
        f"- Son 30 gün: {(d - timedelta(days=29)).isoformat()} .. {d.isoformat()}",
        "- Bir günün tamamını almak için: order_date >= 'YYYY-MM-DD' AND order_date < 'ertesi gün'",
    ])


# ---------------------------------------------------------------- few-shot example bank
@lru_cache(maxsize=1)
def example_bank() -> list[dict]:
    path = ROOT_DIR / "data" / "examples.jsonl"
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            ex = json.loads(line)
            try:
                ex["_tables"] = sorted({t.name for t in sqlglot.parse_one(ex["sql"], read="sqlite").find_all(exp.Table)})
            except Exception:  # noqa: BLE001
                ex["_tables"] = []
            ex["_stems"] = {stem(t) for t in tokens(ex["question"]) if len(t) > 2}
            out.append(ex)
    return out


def select_examples(question: str, linked_tables: list[str] | None, k: int) -> list[dict]:
    """Dynamic few-shot: rank the bank by stem overlap with the question + overlap of the tables used."""
    qs = {stem(t) for t in tokens(question) if len(t) > 2}
    lt = set(linked_tables or [])
    scored = []
    for i, ex in enumerate(example_bank()):
        inter = len(qs & ex["_stems"])
        union = len(qs | ex["_stems"]) or 1
        tscore = len(lt & set(ex["_tables"])) / (len(lt | set(ex["_tables"])) or 1) if lt else 0
        scored.append((inter / union + 0.5 * tscore, -i, ex))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [ex for _, _, ex in scored[:k]]


def static_examples(k: int) -> list[dict]:
    return example_bank()[:k]


def _examples_block(examples: list[dict]) -> str:
    return "\n\n".join(f"Soru: {e['question']}\n```sql\n{e['sql']}\n```" for e in examples)


# ---------------------------------------------------------------- prompts per method
def turkishql_messages(question: str, link: LinkResult | None, examples: list[dict],
                       schema_tables: list[str] | None) -> list[dict]:
    parts = ["### Veritabanı şeması" + (" (soruyla ilgili tablolar)" if schema_tables else ""),
             render_schema(schema_tables, with_comments=True)]
    if link and link.glossary:
        parts += ["### İş sözlüğü", "\n".join(f"- {g}" for g in link.glossary)]
    if link and link.values:
        lines = []
        for v in link.values:
            note = " (yazım düzeltildi)" if v.fuzzy else ""
            lines.append(f"- {v.table}.{v.column} = '{v.value}'  ← soruda: \"{v.matched_text}\"{note}")
        parts += ["### Sorudaki değerler (veritabanında birebir bu şekilde geçer)", "\n".join(lines)]
    parts += ["### Tarih bilgisi", date_hints()]
    if examples:
        parts += ["### Örnek soru-sorgu çiftleri", _examples_block(examples)]
    parts += ["### Soru", question]
    return [{"role": "system", "content": SYSTEM_TURKISHQL}, {"role": "user", "content": "\n\n".join(parts)}]


def baseline_messages(question: str, examples: list[dict] | None = None) -> list[dict]:
    parts = ["Database schema (SQLite):", render_schema(None, with_comments=False),
             f"Today's date is {settings.reference_date}. Do not use date('now'); write date literals."]
    if examples:
        parts += ["Examples:", _examples_block(examples)]
    parts += ["Question:", question]
    return [{"role": "system", "content": SYSTEM_BASELINE}, {"role": "user", "content": "\n\n".join(parts)}]


def correction_message(error: str, empty: bool = False) -> dict:
    if empty:
        text = ("Sorgu çalıştı ama hiç satır döndürmedi. Filtre değerlerini (yazım, büyük/küçük harf, tarih aralığı, "
                "durum filtresi) kontrol et. Sonuç gerçekten boş olmalıysa aynı sorguyu tekrar döndür. "
                "Yalnızca ```sql``` bloğu ver.")
    else:
        text = f"Bu sorgu hata verdi:\n{error}\nHatayı düzelt ve yalnızca düzeltilmiş sorguyu ```sql``` bloğu olarak ver."
    return {"role": "user", "content": text}


TRANSLATE_SYSTEM = """ROLE: You are a translation engine.
TASK: Translate the user's text to English.
RULES: Output ONLY the translated text. Keep names, product names and numbers exactly as written."""

SUMMARY_SYSTEM = """Bir veri analistisin. Kullanıcının sorusunu, çalıştırılan SQL sorgusunu ve sonuç tablosunu göreceksin.
Sonucu 1-3 cümlelik, sade bir Türkçe yanıtla özetle. Yalnızca tablodaki bilgileri kullan, yeni bilgi ekleme, tahmin yürütme.
Tablo boşsa bunu açıkça söyle."""


def summary_messages(question: str, sql: str, columns: list[str], rows: list[tuple], truncated: bool) -> list[dict]:
    preview = [dict(zip(columns, r)) for r in rows[:20]]
    content = (f"Soru: {question}\n\nSQL:\n{sql}\n\nSonuç ({len(rows)} satır"
               f"{', kesildi' if truncated else ''}; ilk 20 satır):\n{json.dumps(preview, ensure_ascii=False, default=str)}")
    return [{"role": "system", "content": SUMMARY_SYSTEM}, {"role": "user", "content": content}]
