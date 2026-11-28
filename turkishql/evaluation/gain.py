"""Gain and value figures for report section 6 (R7), computed from an evaluation run - with the calculation shown.

    python -m turkishql.evaluation.gain                                  # latest results/*.json
    python -m turkishql.evaluation.gain --run results/<run>.json \
        --price-in 0.15 --price-out 0.60 --per-day 20 --baseline few_shot

Inputs
    results/<run>.json        produced by `python -m turkishql.evaluation.run`
    data/manual_timing.csv    filled in by the team: seconds a person needed to answer each question by hand
                              (writing SQL or using a spreadsheet). Empty rows are skipped.
    --price-in / --price-out  USD per 1M tokens of the API you compare against. Take them from the provider's
                              current price page and cite it in the report. Default: LLM_PRICE_* from .env.
Output
    results/<run>.gain.md     tables + formulas, ready to paste into the report
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

from ..config import ROOT_DIR, settings
from .metrics import percentile

RESULTS_DIR = ROOT_DIR / "results"
MANUAL_CSV = ROOT_DIR / "data" / "manual_timing.csv"


def latest_run() -> Path:
    runs = sorted(RESULTS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime)
    if not runs:
        raise SystemExit("No results/*.json found. Run `python -m turkishql.evaluation.run` first.")
    return runs[-1]


def load_manual(path: Path = MANUAL_CSV) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f) if (r.get("manual_seconds") or "").strip()]


def compute(run: dict, manual: list[dict], price_in: float, price_out: float, per_day: int = 20,
            days: int = 30, method: str = "turkishql", baseline: str = "few_shot") -> dict:
    recs = [r for r in run["records"] if r["method"] == method]
    if not recs:
        raise ValueError(f"method {method!r} is not in this run")
    n = len(recs)
    tin = statistics.mean(r["prompt_tokens"] for r in recs)
    tout = statistics.mean(r["completion_tokens"] for r in recs)
    cost_q = tin * price_in / 1e6 + tout * price_out / 1e6
    lat = [r["latency_ms"] for r in recs]
    overall = run["summary"]["overall"]
    out = {
        "run_id": run["meta"]["run_id"], "model": run["meta"]["model"], "method": method, "n": n,
        "avg_prompt_tokens": tin, "avg_completion_tokens": tout, "price_in": price_in, "price_out": price_out,
        "cost_per_query": cost_q, "per_day": per_day, "days": days,
        "monthly_queries": per_day * days, "monthly_cost": cost_q * per_day * days,
        "latency_p50_s": statistics.median(lat) / 1000, "latency_p95_s": percentile(lat, 95) / 1000,
        "ex": overall[method]["ex_strict"], "baseline": baseline,
        "ex_baseline": overall.get(baseline, {}).get("ex_strict"),
        "local_cost_per_query": statistics.mean(r["cost_usd"] for r in recs),
    }
    by_id = {r["id"]: r for r in recs}
    rows = []
    for m in manual:
        r = by_id.get(m["id"])
        if r is None:
            continue
        rows.append({"id": m["id"], "question": m["question"], "manual_s": float(m["manual_seconds"]),
                     "tool_s": r["latency_ms"] / 1000, "correct": bool(r["ex_strict"]),
                     "measured_by": m.get("measured_by", "")})
    out["manual"] = rows
    if rows:
        out["manual_median_s"] = statistics.median(r["manual_s"] for r in rows)
        out["tool_median_s"] = statistics.median(r["tool_s"] for r in rows)
        out["speedup"] = out["manual_median_s"] / out["tool_median_s"] if out["tool_median_s"] else None
        out["manual_correct"] = sum(r["correct"] for r in rows)
    return out


def to_markdown(g: dict) -> str:
    L = [f"# Gain and value - {g['run_id']} ({g['model']}, method `{g['method']}`, n={g['n']})", ""]
    L += ["## Cost per query", "",
          "| Item | Calculation | Value |", "|---|---|---|",
          f"| Avg input tokens / question | mean over {g['n']} questions (all LLM calls incl. corrections) | "
          f"{g['avg_prompt_tokens']:.0f} |",
          f"| Avg output tokens / question | same | {g['avg_completion_tokens']:.0f} |",
          f"| API cost / query | {g['avg_prompt_tokens']:.0f} × ${g['price_in']}/1M + {g['avg_completion_tokens']:.0f}"
          f" × ${g['price_out']}/1M | ${g['cost_per_query']:.6f} |",
          f"| Monthly queries | {g['per_day']}/day × {g['days']} days | {g['monthly_queries']} |",
          f"| Monthly API cost | {g['monthly_queries']} × ${g['cost_per_query']:.6f} | ${g['monthly_cost']:.4f} |",
          f"| Local model (this run) | measured `cost_usd` | ${g['local_cost_per_query']:.4f} / query "
          "(electricity and hardware not included) |", ""]
    L += ["## Speed and accuracy", "",
          "| Item | Value |", "|---|---|",
          f"| Answer time p50 / p95 | {g['latency_p50_s']:.1f} s / {g['latency_p95_s']:.1f} s |",
          f"| Execution accuracy {g['method']} | {g['ex']:.1f} % |"]
    if g["ex_baseline"] is not None:
        L.append(f"| Gain over {g['baseline']} | {g['ex']:.1f} − {g['ex_baseline']:.1f} = "
                 f"{g['ex'] - g['ex_baseline']:+.1f} pp |")
    L.append("")
    L += ["## Manual answering vs. TurkishQL", ""]
    if not g["manual"]:
        L += ["`data/manual_timing.csv` has no measured rows yet. A team member answers each listed question by hand "
              "(writing SQL in DB Browser for SQLite, or a spreadsheet pivot), times it with a stopwatch and enters "
              "`manual_seconds`, `manual_method` and `measured_by`. Then re-run this command.", ""]
    else:
        L += ["| id | question | manual (s) | TurkishQL (s) | TurkishQL correct |", "|---|---|---|---|---|"]
        L += [f"| {r['id']} | {r['question']} | {r['manual_s']:.0f} | {r['tool_s']:.1f} | "
              f"{'yes' if r['correct'] else 'no'} |" for r in g["manual"]]
        sp = g.get("speedup")
        L += ["", f"Median manual time {g['manual_median_s']:.0f} s vs. median TurkishQL time "
              f"{g['tool_median_s']:.1f} s" + (f" → {sp:.0f}× faster" if sp else "") +
              f"; TurkishQL answered {g['manual_correct']}/{len(g['manual'])} of these correctly, so the "
              "time saving only holds for the correct answers (the user still has to check the SQL).", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path)
    ap.add_argument("--manual", type=Path, default=MANUAL_CSV)
    ap.add_argument("--price-in", type=float, default=settings.price_input_per_1m)
    ap.add_argument("--price-out", type=float, default=settings.price_output_per_1m)
    ap.add_argument("--per-day", type=int, default=20)
    ap.add_argument("--method", default="turkishql")
    ap.add_argument("--baseline", default="few_shot")
    a = ap.parse_args(argv)
    path = a.run or latest_run()
    run = json.loads(path.read_text(encoding="utf-8"))
    g = compute(run, load_manual(a.manual), a.price_in, a.price_out, a.per_day, method=a.method,
                baseline=a.baseline)
    md = to_markdown(g)
    out = path.with_suffix(".gain.md")
    out.write_text(md, encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(md)
    print(f"\nwritten: {out}")


if __name__ == "__main__":
    main()
