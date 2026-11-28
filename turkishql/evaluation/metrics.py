"""Execution-accuracy metrics (as used in Spider / BIRD): a prediction is correct when executing it returns the
same result as the gold query."""
from __future__ import annotations

import re
from collections import Counter
from itertools import permutations


def _norm(v):  # noqa: ANN001
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, float):
        r = round(v, 2)
        return int(r) if r == int(r) else r
    if isinstance(v, str):
        s = v.strip()
        try:
            f = round(float(s), 2)
            return int(f) if f == int(f) else f
        except ValueError:
            return s
    return v


def _rows(rows: list[tuple]) -> list[tuple]:
    return [tuple(_norm(v) for v in r) for r in rows]


def _same(gold: list[tuple], pred: list[tuple], ordered: bool) -> bool:
    if len(gold) != len(pred):
        return False
    return gold == pred if ordered else Counter(gold) == Counter(pred)


def execution_match(gold_rows: list[tuple], pred_rows: list[tuple], ordered: bool = False) -> bool:
    """Strict: same number of columns; column order may differ; row order matters only if `ordered`."""
    g, p = _rows(gold_rows), _rows(pred_rows)
    if not g and not p:
        return True
    if not g or not p or len(g[0]) != len(p[0]):
        return False
    ncol = len(g[0])
    if ncol > 6:
        return _same(g, p, ordered)
    for perm in permutations(range(ncol)):
        if _same(g, [tuple(r[i] for i in perm) for r in p], ordered):
            return True
    return False


def relaxed_match(gold_rows: list[tuple], pred_rows: list[tuple], ordered: bool = False) -> bool:
    """Relaxed: the prediction may return extra columns (e.g. a name next to the asked value)."""
    if execution_match(gold_rows, pred_rows, ordered):
        return True
    g, p = _rows(gold_rows), _rows(pred_rows)
    if not g or not p or len(p[0]) <= len(g[0]) or len(p[0]) > 8:
        return False
    k = len(g[0])
    for cols in permutations(range(len(p[0])), k):
        if _same(g, [tuple(r[i] for i in cols) for r in p], ordered):
            return True
    return False


def needs_order(gold_sql: str) -> bool:
    """Row order is compared only when the gold query has an ORDER BY without LIMIT 1
    (top-1 answers have a single row anyway)."""
    s = " ".join(gold_sql.upper().split())
    return "ORDER BY" in s and not re.search(r"\bLIMIT 1\b", s)


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    idx = min(int(round(q / 100 * (len(v) - 1))), len(v) - 1)
    return v[idx]
