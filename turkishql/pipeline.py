"""The TurkishQL pipeline and the baseline methods it is compared with.

TurkishQL (method "turkishql"):
    question -> schema/value/glossary linking -> dynamic few-shot retrieval -> SQL generation (LLM)
             -> static validation -> sandboxed read-only execution
             -> on error / empty result: automatic correction loop (error fed back to the LLM)
             -> chart selection -> optional natural-language summary (LLM)

Baselines (same LLM, same safety checks, no correction):
    zero_shot     full schema, no examples
    few_shot      full schema + fixed examples       (the design of our previous system)
    translate_en  question translated to English first, then few_shot (also from the previous system)
Ablations: turkishql_no_linking, turkishql_no_correction.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

from . import prompts
from .charts import ChartSpec, suggest
from .config import settings
from .db import QueryResult, execute
from .linking import LinkResult, link
from .llm import ChatModel, Usage, default_model
from .validator import extract_sql, validate

METHODS = {
    "turkishql": "TurkishQL (linking + sözlük + dinamik örnek + doğrulama + düzeltme)",
    "turkishql_no_correction": "TurkishQL, otomatik düzeltme yok (ablation)",
    "turkishql_no_linking": "TurkishQL, schema linking yok (ablation)",
    "few_shot": "Baseline: tam şema + sabit few-shot (önceki sistem)",
    "translate_en": "Baseline: önce İngilizceye çeviri + few-shot (önceki sistem)",
    "zero_shot": "Baseline: tam şema, zero-shot",
}


@dataclass
class Attempt:
    sql: str
    stage: str  # "generation" | "correction" | "empty-retry"
    validation_errors: list[str] = field(default_factory=list)
    execution_error: str | None = None
    row_count: int | None = None


@dataclass
class PipelineResult:
    question: str
    method: str
    model: str
    sql: str = ""
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    truncated: bool = False
    error: str | None = None
    attempts: list[Attempt] = field(default_factory=list)
    linking: dict | None = None
    translated_question: str | None = None
    examples_used: list[str] = field(default_factory=list)
    prompt: list[dict] = field(default_factory=list)
    chart: ChartSpec | None = None
    answer: str | None = None
    timings_ms: dict[str, float] = field(default_factory=dict)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    llm_calls: int = 0
    cost_usd: float = 0.0

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def corrections(self) -> int:
        return max(len(self.attempts) - 1, 0)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["rows"] = [list(r) for r in self.rows]
        d["ok"] = self.ok
        d["corrections"] = self.corrections
        return d


class Pipeline:
    def __init__(self, model: ChatModel | None = None):
        self.model = model or default_model()

    # ------------------------------------------------------------------ public
    def run(self, question: str, method: str = "turkishql", summarize: bool = False) -> PipelineResult:
        if method not in METHODS:
            raise ValueError(f"Unknown method {method!r}. Choose from: {', '.join(METHODS)}")
        question = question.strip()
        res = PipelineResult(question=question, method=method, model=self.model.name)
        usage = Usage()
        t_start = time.perf_counter()
        try:
            if method.startswith("turkishql"):
                self._run_turkishql(res, usage, method)
            else:
                self._run_baseline(res, usage, method)
            if res.ok:
                t0 = time.perf_counter()
                res.chart = suggest(res.columns, res.rows)
                res.timings_ms["chart"] = (time.perf_counter() - t0) * 1000
                if summarize:
                    t0 = time.perf_counter()
                    res.answer = self.model.chat(
                        prompts.summary_messages(question, res.sql, res.columns, res.rows, res.truncated),
                        usage, "summary")
                    res.timings_ms["summary"] = (time.perf_counter() - t0) * 1000
        except Exception as e:  # noqa: BLE001 - LLM/network errors are reported, never crash the UI
            res.error = f"{type(e).__name__}: {e}"
        res.timings_ms["total"] = (time.perf_counter() - t_start) * 1000
        res.timings_ms["llm"] = usage.latency_ms
        res.prompt_tokens, res.completion_tokens = usage.prompt_tokens, usage.completion_tokens
        res.llm_calls = len(usage.calls)
        res.cost_usd = usage.cost_usd()
        return res

    # ------------------------------------------------------------------ methods
    def _run_turkishql(self, res: PipelineResult, usage: Usage, method: str) -> None:
        use_linking = method != "turkishql_no_linking"
        use_correction = method != "turkishql_no_correction"

        t0 = time.perf_counter()
        lk: LinkResult = link(res.question)
        if not use_linking:
            # keep glossary (it is part of the prompt design) but give the full schema and no value hints
            lk = LinkResult(tables=lk.tables, glossary=lk.glossary, fallback_full_schema=True)
        res.linking = lk.as_dict()
        schema_tables = None if lk.fallback_full_schema else lk.tables
        examples = prompts.select_examples(res.question, schema_tables, settings.few_shot_k)
        res.examples_used = [e["question"] for e in examples]
        messages = prompts.turkishql_messages(res.question, lk, examples, schema_tables)
        res.prompt = messages
        res.timings_ms["linking"] = (time.perf_counter() - t0) * 1000

        max_attempts = 1 + (settings.max_correction_attempts if use_correction else 0)
        empty_retry_used = False
        stage = "generation"
        while True:
            reply = self.model.chat(messages, usage, stage)
            attempt, qres = self._check_and_execute(reply, stage)
            res.attempts.append(attempt)
            if qres is not None and qres.ok:
                self._accept(res, attempt, qres)
                if qres.rows or not use_correction or empty_retry_used or len(res.attempts) >= max_attempts:
                    return
                # empty result: one extra look at the filters, keep the empty answer if nothing better comes
                empty_retry_used = True
                messages = messages + [{"role": "assistant", "content": reply}, prompts.correction_message("", empty=True)]
                stage = "empty-retry"
                reply = self.model.chat(messages, usage, stage)
                attempt2, qres2 = self._check_and_execute(reply, stage)
                res.attempts.append(attempt2)
                if qres2 is not None and qres2.ok and qres2.rows:
                    self._accept(res, attempt2, qres2)
                return
            if len(res.attempts) >= max_attempts:
                res.sql = attempt.sql
                res.error = "; ".join(attempt.validation_errors) or attempt.execution_error or "Bilinmeyen hata"
                return
            error = "\n".join(attempt.validation_errors) or attempt.execution_error or ""
            messages = messages + [{"role": "assistant", "content": reply}, prompts.correction_message(error)]
            stage = "correction"

    def _run_baseline(self, res: PipelineResult, usage: Usage, method: str) -> None:
        question = res.question
        if method == "translate_en":
            t0 = time.perf_counter()
            question = self.model.chat(
                [{"role": "system", "content": prompts.TRANSLATE_SYSTEM}, {"role": "user", "content": question}],
                usage, "translate")
            res.translated_question = question
            res.timings_ms["translate"] = (time.perf_counter() - t0) * 1000
        examples = prompts.static_examples(settings.few_shot_k) if method in ("few_shot", "translate_en") else None
        res.examples_used = [e["question"] for e in examples or []]
        messages = prompts.baseline_messages(question, examples)
        res.prompt = messages
        reply = self.model.chat(messages, usage, "generation")
        attempt, qres = self._check_and_execute(reply, "generation")
        res.attempts.append(attempt)
        if qres is not None and qres.ok:
            self._accept(res, attempt, qres)
        else:
            res.sql = attempt.sql
            res.error = "; ".join(attempt.validation_errors) or attempt.execution_error or "Bilinmeyen hata"

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _check_and_execute(reply: str, stage: str) -> tuple[Attempt, QueryResult | None]:
        sql = extract_sql(reply)
        v = validate(sql)
        attempt = Attempt(sql=sql, stage=stage, validation_errors=v.errors)
        if not v.ok:
            return attempt, None
        q = execute(sql)
        attempt.execution_error = q.error
        attempt.row_count = len(q.rows) if q.ok else None
        return attempt, q

    @staticmethod
    def _accept(res: PipelineResult, attempt: Attempt, q: QueryResult) -> None:
        res.sql, res.columns, res.rows, res.truncated, res.error = attempt.sql, q.columns, q.rows, q.truncated, None
        res.timings_ms["sql_exec"] = q.elapsed_ms
