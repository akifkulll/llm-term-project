"""Run the test set against one or more methods and write the results.

    python -m turkishql.evaluation.run                                  # all methods, all questions
    python -m turkishql.evaluation.run --methods turkishql,few_shot --limit 10

Outputs (in results/):
    <run>.json      every prediction with SQL, correctness, latency, tokens, cost
    <run>.md        summary tables (overall, per difficulty, per category) ready for the report
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from ..config import ROOT_DIR, settings
from ..db import execute
from ..pipeline import METHODS, Pipeline
from .metrics import execution_match, needs_order, percentile, relaxed_match

RESULTS_DIR = ROOT_DIR / "results"


def load_test_set(path: Path | None = None) -> list[dict]:
    path = path or ROOT_DIR / "data" / "test_set.jsonl"
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def evaluate(methods: list[str], items: list[dict], pipeline: Pipeline, log=print) -> dict:  # noqa: ANN001
    records = []
    gold_cache = {}
    for it in items:
        g = execute(it["gold_sql"])
        if not g.ok:
            raise RuntimeError(f"Gold SQL of {it['id']} fails: {g.error}")
        gold_cache[it["id"]] = g
    for m in methods:
        for n, it in enumerate(items, 1):
            res = pipeline.run(it["question"], method=m)
            g = gold_cache[it["id"]]
            ordered = needs_order(it["gold_sql"])
            strict = res.ok and execution_match(g.rows, res.rows, ordered)
            relaxed = res.ok and relaxed_match(g.rows, res.rows, ordered)
            rec = {
                "id": it["id"], "method": m, "difficulty": it["difficulty"], "category": it["category"],
                "question": it["question"], "gold_sql": it["gold_sql"], "pred_sql": res.sql,
                "executable": res.ok, "error": res.error, "ex_strict": strict, "ex_relaxed": relaxed,
                "corrections": res.corrections, "attempts": [a.__dict__ for a in res.attempts],
                "latency_ms": res.timings_ms.get("total", 0.0), "llm_calls": res.llm_calls,
                "prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens,
                "cost_usd": res.cost_usd, "pred_rows_preview": [list(r) for r in res.rows[:5]],
                "gold_rows_preview": [list(r) for r in g.rows[:5]],
            }
            records.append(rec)
            mark = "OK " if strict else ("~  " if relaxed else "ERR" if not res.ok else "X  ")
            log(f"[{m:24s}] {n:3d}/{len(items)} {it['id']} {mark} {rec['latency_ms']:7.0f} ms  {it['question'][:60]}")
    return {"records": records, "summary": summarize(records, methods)}


def _agg(recs: list[dict]) -> dict:
    n = len(recs) or 1
    lat = [r["latency_ms"] for r in recs]
    return {
        "n": len(recs),
        "ex_strict": round(100 * sum(r["ex_strict"] for r in recs) / n, 1),
        "ex_relaxed": round(100 * sum(r["ex_relaxed"] for r in recs) / n, 1),
        "executable": round(100 * sum(r["executable"] for r in recs) / n, 1),
        "avg_corrections": round(sum(r["corrections"] for r in recs) / n, 2),
        "fixed_by_correction": sum(1 for r in recs if r["ex_strict"] and r["corrections"] > 0),
        "latency_p50_ms": round(statistics.median(lat), 0) if lat else 0,
        "latency_p95_ms": round(percentile(lat, 95), 0),
        "avg_llm_calls": round(sum(r["llm_calls"] for r in recs) / n, 2),
        "avg_prompt_tokens": round(sum(r["prompt_tokens"] for r in recs) / n, 0),
        "avg_completion_tokens": round(sum(r["completion_tokens"] for r in recs) / n, 0),
        "avg_cost_usd": round(sum(r["cost_usd"] for r in recs) / n, 6),
    }


def summarize(records: list[dict], methods: list[str]) -> dict:
    out = {"overall": {}, "by_difficulty": {}, "by_category": {}}
    for m in methods:
        rs = [r for r in records if r["method"] == m]
        out["overall"][m] = _agg(rs)
        out["by_difficulty"][m] = {d: _agg([r for r in rs if r["difficulty"] == d])
                                   for d in ("easy", "medium", "hard") if any(r["difficulty"] == d for r in rs)}
        cats = sorted({r["category"] for r in rs})
        out["by_category"][m] = {c: _agg([r for r in rs if r["category"] == c]) for c in cats}
    return out


def to_markdown(run: dict, meta: dict) -> str:
    s = run["summary"]
    methods = list(s["overall"])
    lines = [f"# TurkishQL evaluation - {meta['run_id']}", "",
             f"- Model: `{meta['model']}` @ `{meta['base_url']}`",
             f"- Test set: {meta['n_questions']} questions, reference date {meta['reference_date']}",
             f"- Price assumption: ${meta['price_in']}/1M input, ${meta['price_out']}/1M output tokens", "",
             "## Overall", "",
             "| Method | EX strict % | EX relaxed % | Executable % | Avg corrections | p50 latency (ms) | p95 latency (ms) | LLM calls/q | Tokens in/out per q | Cost/q (USD) |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for m in methods:
        o = s["overall"][m]
        lines.append(f"| {m} | {o['ex_strict']} | {o['ex_relaxed']} | {o['executable']} | {o['avg_corrections']} | "
                     f"{o['latency_p50_ms']:.0f} | {o['latency_p95_ms']:.0f} | {o['avg_llm_calls']} | "
                     f"{o['avg_prompt_tokens']:.0f}/{o['avg_completion_tokens']:.0f} | {o['avg_cost_usd']:.6f} |")
    lines += ["", "## Execution accuracy (strict) by difficulty", "",
              "| Method | " + " | ".join(["easy", "medium", "hard"]) + " |", "|---|---|---|---|"]
    for m in methods:
        d = s["by_difficulty"][m]
        lines.append(f"| {m} | " + " | ".join(f"{d[k]['ex_strict']} (n={d[k]['n']})" if k in d else "-"
                                              for k in ("easy", "medium", "hard")) + " |")
    cats = sorted({c for m in methods for c in s["by_category"][m]})
    lines += ["", "## Execution accuracy (strict) by category", "",
              "| Category | " + " | ".join(methods) + " |", "|---|" + "---|" * len(methods)]
    for c in cats:
        lines.append(f"| {c} | " + " | ".join(
            str(s["by_category"][m][c]["ex_strict"]) if c in s["by_category"][m] else "-" for m in methods) + " |")
    fails = [r for r in run["records"] if r["method"] == methods[0] and not r["ex_strict"]]
    lines += ["", f"## Failures of `{methods[0]}` ({len(fails)})", ""]
    for r in fails:
        lines += [f"- **{r['id']}** ({r['category']}) {r['question']}",
                  f"  - predicted: `{(r['pred_sql'] or '').replace(chr(10), ' ')}`",
                  f"  - error: {r['error']}" if r["error"] else f"  - predicted rows: {r['pred_rows_preview']} | gold rows: {r['gold_rows_preview']}"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--methods", default=",".join(METHODS), help=f"comma separated, from: {', '.join(METHODS)}")
    ap.add_argument("--limit", type=int, default=0, help="only the first N questions")
    ap.add_argument("--ids", default="", help="comma separated question ids, e.g. q01,q22")
    ap.add_argument("--name", default="", help="suffix for the output file name")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    methods = [m.strip() for m in args.methods.split(",") if m.strip()]
    unknown = [m for m in methods if m not in METHODS]
    if unknown:
        ap.error(f"unknown methods: {unknown}")
    items = load_test_set()
    if args.ids:
        wanted = set(args.ids.split(","))
        items = [i for i in items if i["id"] in wanted]
    if args.limit:
        items = items[: args.limit]

    pipeline = Pipeline()
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + (f"-{args.name}" if args.name else "")
    t0 = time.time()
    run = evaluate(methods, items, pipeline)
    meta = {"run_id": run_id, "model": pipeline.model.name, "base_url": settings.llm_base_url,
            "n_questions": len(items), "methods": methods, "reference_date": settings.reference_date,
            "price_in": settings.price_input_per_1m, "price_out": settings.price_output_per_1m,
            "wall_time_s": round(time.time() - t0, 1)}
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"{run_id}.json").write_text(
        json.dumps({"meta": meta, **run}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    md = to_markdown(run, meta)
    (RESULTS_DIR / f"{run_id}.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    print(f"Saved results/{run_id}.json and results/{run_id}.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
