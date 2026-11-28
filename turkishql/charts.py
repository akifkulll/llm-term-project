"""Rule-based chart selection for a result table (no LLM call needed)."""
from __future__ import annotations

import re
from dataclasses import dataclass

_DATE = re.compile(r"^\d{4}(-\d{2}){0,2}( \d{2}:\d{2}(:\d{2})?)?$")
_TIME_NAMES = ("ay", "month", "yil", "yıl", "year", "tarih", "date", "gun", "gün", "day", "hafta", "week", "saat", "hour")


@dataclass
class ChartSpec:
    kind: str  # "metric" | "line" | "bar" | "none"
    x: str | None = None
    y: list[str] | None = None
    reason: str = ""


def _is_number(v) -> bool:  # noqa: ANN001
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def suggest(columns: list[str], rows: list[tuple]) -> ChartSpec:
    if not rows or not columns:
        return ChartSpec("none", reason="Sonuç boş.")
    if len(rows) == 1 and len(columns) == 1 and _is_number(rows[0][0]):
        return ChartSpec("metric", y=[columns[0]], reason="Tek sayısal değer.")

    numeric = [c for i, c in enumerate(columns) if all(_is_number(r[i]) or r[i] is None for r in rows)
               and any(_is_number(r[i]) for r in rows)]
    others = [c for c in columns if c not in numeric]
    id_like = [c for c in numeric if c.lower().endswith("_id") or c.lower() == "id"]
    measures = [c for c in numeric if c not in id_like]

    def time_like(c: str) -> bool:
        i = columns.index(c)
        vals = [r[i] for r in rows if r[i] is not None]
        named = any(n in c.lower() for n in _TIME_NAMES)
        return bool(vals) and (all(isinstance(v, str) and _DATE.match(v) for v in vals) or
                               (named and all(_is_number(v) for v in vals)))

    if not measures:
        return ChartSpec("none", reason="Sayısal kolon yok.")
    time_cols = [c for c in columns if time_like(c)]
    if time_cols and len(rows) >= 2:
        x = time_cols[0]
        ys = [c for c in measures if c != x][:3]
        if ys:
            return ChartSpec("line", x, ys, "Zaman serisi.")
    if others and 2 <= len(rows) <= 40:
        return ChartSpec("bar", others[0], measures[:2], "Kategori karşılaştırması.")
    if id_like and not others and 2 <= len(rows) <= 40:
        return ChartSpec("bar", id_like[0], measures[:2], "Kategori karşılaştırması.")
    return ChartSpec("none", reason="Uygun grafik bulunamadı.")
