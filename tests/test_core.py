"""Unit tests. They use a scripted fake LLM, so they run offline and never call a real model.
(The fake model is only for testing the code paths - reported numbers must come from a real model run.)"""
from __future__ import annotations

import json

import pytest

from turkishql.charts import suggest
from turkishql.config import ROOT_DIR
from turkishql.db import execute
from turkishql.evaluation.metrics import execution_match, needs_order, relaxed_match
from turkishql.evaluation.run import evaluate, load_test_set
from turkishql.linking import link
from turkishql.llm import LLMCall, Usage
from turkishql.pipeline import Pipeline
from turkishql.textutil import fold, tr_lower
from turkishql.validator import extract_sql, validate


class FakeModel:
    """Returns scripted replies in order; records the messages it received."""

    name = "fake"

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen: list[list[dict]] = []

    def chat(self, messages, usage: Usage, purpose: str) -> str:
        self.seen.append(messages)
        usage.calls.append(LLMCall(purpose, 1.0, 100, 20))
        return self.replies.pop(0) if self.replies else "SELECT 1"


class OracleModel:
    """Answers every test question with its gold SQL - checks the evaluation harness end to end."""

    name = "oracle"

    def __init__(self):
        self.gold = {it["question"]: it["gold_sql"] for it in load_test_set()}

    def chat(self, messages, usage, purpose):
        text = messages[1]["content"]
        q = text.rsplit("### Soru", 1)[-1].rsplit("Question:", 1)[-1].strip()
        return f"```sql\n{self.gold[q]}\n```"


# ------------------------------------------------------------------ text
def test_turkish_lowercase_and_fold():
    assert tr_lower("İSTANBUL ISPARTA") == "istanbul ısparta"
    assert fold("Kadıköy Şubesi") == fold("kadikoy subesi") == "kadikoy subesi"


# ------------------------------------------------------------------ validator
def test_extract_sql_from_fenced_reply():
    assert extract_sql("Tabii!\n```sql\nSELECT 1;\n```\nAçıklama") == "SELECT 1"
    assert extract_sql("Sorgu şu: SELECT name FROM products;") == "SELECT name FROM products"


@pytest.mark.parametrize("sql", [
    "DELETE FROM products",
    "UPDATE products SET unit_price = 0",
    "DROP TABLE orders",
    "INSERT INTO categories VALUES (99, 'x')",
    "SELECT 1; DROP TABLE orders",
    "PRAGMA table_info(products)",
    "ATTACH DATABASE 'x.db' AS x",
])
def test_validator_rejects_writes(sql):
    assert not validate(sql).ok


def test_validator_rejects_unknown_table_and_now():
    v = validate("SELECT * FROM urunler")
    assert not v.ok and "urunler" in v.errors[0]
    assert not validate("SELECT COUNT(*) FROM orders WHERE order_date >= date('now', '-30 days')").ok


def test_validator_accepts_cte_and_union():
    assert validate("WITH s AS (SELECT branch_id FROM orders) SELECT COUNT(*) FROM s").ok
    assert validate("SELECT name FROM products UNION SELECT name FROM categories").ok


def test_value_validation_rejects_hallucinated_values():
    v = validate("SELECT opened_date FROM branches WHERE name = 'Eskişehir Şubesi'")
    assert not v.ok and "'Tepebaşı Şubesi'" in v.errors[0]
    assert not validate("SELECT COUNT(*) FROM orders WHERE payment_method IN ('Kredi Kartı', 'kart')").ok
    assert validate("SELECT COUNT(*) FROM orders o JOIN branches b ON b.branch_id = o.branch_id "
                    "WHERE b.city = 'Ankara' AND o.status = 'Tamamlandı'").ok


def test_database_is_read_only_even_without_validator():
    r = execute("DELETE FROM products")
    assert not r.ok
    assert execute("SELECT COUNT(*) FROM products").rows[0][0] == 35


def test_tr_lower_sql_function():
    assert execute("SELECT TR_LOWER('İSTANBUL')").rows[0][0] == "istanbul"


# ------------------------------------------------------------------ linking
def test_value_linking_without_turkish_characters():
    r = link("nilufer subesinde gecen ay en cok satilan 3 urun")
    assert ("branches", "district", "Nilüfer") in {(v.table, v.column, v.value) for v in r.values}
    assert {"branches", "orders", "order_items", "products"} <= set(r.tables)


def test_fuzzy_value_linking_and_suffixes():
    r = link("Cheescake'in fiyatı kaç lira?")
    assert any(v.value == "Cheesecake" and v.fuzzy for v in r.values)
    r = link("Kredi kartıyla ödenen siparişler")
    assert any(v.value == "Kredi Kartı" for v in r.values)
    assert r.tables == ["orders"]


def test_glossary_and_join_path():
    r = link("2026'da en kârlı kategori hangisi?")
    assert r.glossary and "products.unit_cost" in r.glossary[0]
    assert r.tables == ["categories", "products", "orders", "order_items"]
    assert not link("Bursa'da yaşayan müşteriler").glossary  # "yaşayan" is not "yaş"


def test_no_match_falls_back_to_full_schema():
    assert link("merhaba").fallback_full_schema


# ------------------------------------------------------------------ metrics
def test_execution_match_rules():
    assert execution_match([(1, "a"), (2, "b")], [("b", 2), ("a", 1)])
    assert not execution_match([(1,), (2,)], [(2,), (1,)], ordered=True)
    assert execution_match([(10.004,)], [(10.0,)])
    assert not execution_match([("Latte",)], [("Latte", 125.0)])
    assert relaxed_match([("Latte",)], [("Latte", 125.0)])
    assert needs_order("SELECT a FROM t ORDER BY a LIMIT 5") and not needs_order("SELECT a FROM t ORDER BY a DESC LIMIT 1")


# ------------------------------------------------------------------ charts
def test_chart_selection():
    assert suggest(["ay", "ciro"], [("2025-01", 1.0), ("2025-02", 2.0)]).kind == "line"
    assert suggest(["sube", "ciro"], [("A", 1.0), ("B", 2.0)]).kind == "bar"
    assert suggest(["toplam"], [(5,)]).kind == "metric"


# ------------------------------------------------------------------ pipeline
def test_self_correction_fixes_a_wrong_column():
    model = FakeModel(["```sql\nSELECT urun_adi FROM products\n```",
                       "```sql\nSELECT name FROM products WHERE is_active = 0\n```"])
    res = Pipeline(model).run("Menüden kaldırılan ürünler hangileri?")
    assert res.ok and res.corrections == 1
    assert sorted(r[0] for r in res.rows) == ["Vegan Wrap", "Waffle"]
    assert "no such column" in model.seen[1][-1]["content"]  # the DB error was fed back


def test_validation_error_is_fed_back_and_write_never_runs():
    model = FakeModel(["DELETE FROM products", "SELECT COUNT(*) FROM products"])
    res = Pipeline(model).run("Kaç ürün var?")
    assert res.ok and res.rows == [(35,)]
    assert "SELECT" in model.seen[1][-1]["content"] or "salt okunur" in model.seen[1][-1]["content"]


def test_baseline_has_no_correction():
    res = Pipeline(FakeModel(["SELECT urun_adi FROM products"])).run("Ürünler", method="few_shot")
    assert not res.ok and len(res.attempts) == 1


def test_gives_up_after_max_attempts():
    res = Pipeline(FakeModel(["SELECT x FROM y"] * 5)).run("Ürünler")
    assert not res.ok and len(res.attempts) == 3


def test_empty_result_gets_one_retry():
    model = FakeModel(["SELECT name FROM branches WHERE city = 'Ankara' AND opened_date >= '2030-01-01'",
                       "SELECT name FROM branches WHERE city = 'Ankara'"])
    res = Pipeline(model).run("Ankara'daki şubeler")
    assert res.rows == [("Çankaya Şubesi",)] and res.attempts[-1].stage == "empty-retry"


def test_prompt_contains_linked_values_and_dates():
    model = FakeModel(["SELECT 1"])
    Pipeline(model).run("Kadıköy şubesinin geçen ay cirosu")
    prompt = model.seen[0][1]["content"]
    assert "branches.district = 'Kadıköy'" in prompt
    assert "Geçen ay: 2026-10-01 .. 2026-10-31" in prompt
    assert "CREATE TABLE customers" not in prompt  # schema was pruned by linking


# ------------------------------------------------------------------ data & harness
def test_test_set_is_valid_and_disjoint_from_examples():
    items = load_test_set()
    assert len(items) >= 60 and len({i["id"] for i in items}) == len(items)
    bank = {json.loads(l)["question"] for l in (ROOT_DIR / "data" / "examples.jsonl").read_text("utf-8").splitlines() if l}
    assert not bank & {i["question"] for i in items}
    for it in items:
        assert execute(it["gold_sql"]).ok, it["id"]


def test_oracle_scores_100_percent():
    items = load_test_set()
    run = evaluate(["turkishql", "few_shot"], items, Pipeline(OracleModel()), log=lambda *_: None)
    assert run["summary"]["overall"]["turkishql"]["ex_strict"] == 100.0
    assert run["summary"]["overall"]["few_shot"]["ex_strict"] == 100.0


def test_gain_calculation_shows_the_arithmetic():
    from turkishql.evaluation.gain import compute, to_markdown

    recs = [{"method": "turkishql", "id": f"q{i}", "prompt_tokens": 1000, "completion_tokens": 100,
             "latency_ms": 2000.0 + i, "cost_usd": 0.0, "ex_strict": i % 2 == 0} for i in range(4)]
    run = {"meta": {"run_id": "t", "model": "m"}, "records": recs,
           "summary": {"overall": {"turkishql": {"ex_strict": 70.0}, "few_shot": {"ex_strict": 40.0}}}}
    manual = [{"id": "q0", "question": "x", "manual_seconds": "120"}]
    g = compute(run, manual, price_in=1.0, price_out=2.0, per_day=20)
    assert g["cost_per_query"] == pytest.approx(1000 / 1e6 + 100 * 2 / 1e6)
    assert g["monthly_cost"] == pytest.approx(g["cost_per_query"] * 600)
    assert g["speedup"] == pytest.approx(120 / 2.0)
    md = to_markdown(g)
    assert "1000 × $1.0/1M + 100 × $2.0/1M" in md and "+30.0 pp" in md
