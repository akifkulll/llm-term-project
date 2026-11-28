"""Schema linking for Turkish questions.

Three signals are combined, all explainable and shown in the UI:
  1. table / column linking - Turkish synonyms matched with suffix-tolerant prefix matching
     ("siparişlerin" -> orders, "şubelerdeki" -> branches),
  2. value linking - literal DB values found in the question, also without Turkish characters
     ("kadikoy" -> branches.district = 'Kadıköy', "kredi kartıyla" -> orders.payment_method = 'Kredi Kartı'),
  3. glossary linking - business terms ("ciro", "kâr", "sepet ortalaması") with their SQL definitions.
The linked tables are closed under the foreign-key graph so that every needed JOIN path is present.
"""
from __future__ import annotations

import difflib
from collections import deque
from dataclasses import dataclass, field

from .catalog import GLOSSARY, TABLES, foreign_keys
from .db import distinct_values
from .textutil import fold, phrase_in, token_matches, tokens


@dataclass
class ValueMatch:
    table: str
    column: str
    value: str
    matched_text: str
    fuzzy: bool = False


@dataclass
class LinkResult:
    tables: list[str]
    matched_tables: dict[str, list[str]] = field(default_factory=dict)  # table -> matched words
    matched_columns: list[str] = field(default_factory=list)  # "table.column"
    values: list[ValueMatch] = field(default_factory=list)
    glossary: list[str] = field(default_factory=list)
    join_tables: list[str] = field(default_factory=list)  # added only to connect the others
    fallback_full_schema: bool = False

    def as_dict(self) -> dict:
        return {
            "tables": self.tables,
            "matched_tables": self.matched_tables,
            "matched_columns": self.matched_columns,
            "values": [v.__dict__ for v in self.values],
            "glossary": self.glossary,
            "join_tables": self.join_tables,
            "fallback_full_schema": self.fallback_full_schema,
        }


def _match_word(word: str, qtokens: list[str]) -> bool:
    if " " in word.strip():
        return phrase_in(word, qtokens)
    return any(token_matches(fold(word).strip(), t) for t in qtokens)


def _fk_graph() -> dict[str, set[str]]:
    g: dict[str, set[str]] = {t.name: set() for t in TABLES}
    for ft, _, tt, _ in foreign_keys():
        g[ft].add(tt)
        g[tt].add(ft)
    return g


def _shortest_path(g: dict[str, set[str]], a: str, b: str) -> list[str]:
    prev = {a: None}
    q = deque([a])
    while q:
        cur = q.popleft()
        if cur == b:
            break
        for n in sorted(g[cur]):
            if n not in prev:
                prev[n] = cur
                q.append(n)
    if b not in prev:
        return []
    path, cur = [], b
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    return path[::-1]


def connect_tables(selected: list[str]) -> list[str]:
    """Add the intermediate tables needed to join all selected tables (greedy Steiner tree)."""
    if len(selected) <= 1:
        return list(selected)
    g = _fk_graph()
    tree = {selected[0]}
    for t in selected[1:]:
        if t in tree:
            continue
        best: list[str] = []
        for s in tree:
            p = _shortest_path(g, s, t)
            if p and (not best or len(p) < len(best)):
                best = p
        tree.update(best or [t])
    order = [t.name for t in TABLES]
    return sorted(tree, key=order.index)


def link(question: str, fuzzy_cutoff: float = 0.86) -> LinkResult:
    qtokens = tokens(question.replace("$", ""))
    matched_tables: dict[str, list[str]] = {}
    matched_columns: list[str] = []

    for t in TABLES:
        for syn in t.synonyms:
            if _match_word(syn, qtokens):
                matched_tables.setdefault(t.name, []).append(syn)
        for c in t.columns:
            for syn in c.synonyms:
                if _match_word(syn, qtokens):
                    matched_columns.append(f"{t.name}.{c.name}")
                    break

    # value linking
    values: list[ValueMatch] = []
    for (table, column), vals in distinct_values().items():
        for v in vals:
            vt = tokens(v)
            if not vt:
                continue
            if phrase_in(v, qtokens):
                values.append(ValueMatch(table, column, v, v))
                continue
            # fuzzy single-word values (typos): "cheescake" -> "Cheesecake"
            if len(vt) == 1 and len(vt[0]) >= 5:
                for qt in qtokens:
                    if len(qt) >= 5 and difflib.SequenceMatcher(None, vt[0], qt[: len(vt[0]) + 1]).ratio() >= fuzzy_cutoff:
                        values.append(ValueMatch(table, column, v, qt, fuzzy=True))
                        break
    # a longer matched product name hides a shorter one it contains
    # ("Çikolatalı Kruvasan" matched -> "Kruvasan" is dropped)
    longer = [fold(v.value) for v in values if not v.fuzzy]
    values = [v for v in values if not any(fold(v.value) != lv and fold(v.value) in lv and
                                            v.column == "name" for lv in longer)]

    glossary_defs: list[str] = []
    glossary_tables: set[str] = set()
    for triggers, definition, gtables in GLOSSARY:
        if any(_match_word(tr, qtokens) for tr in triggers):
            glossary_defs.append(definition)
            glossary_tables.update(gtables)

    selected = list(matched_tables)
    selected += [c.split(".")[0] for c in matched_columns]
    selected += [v.table for v in values]
    selected += sorted(glossary_tables)
    seen: list[str] = []
    for t in selected:
        if t not in seen:
            seen.append(t)

    if not seen:
        return LinkResult([t.name for t in TABLES], matched_tables, matched_columns, values,
                          glossary_defs, [], fallback_full_schema=True)

    connected = connect_tables(seen)
    join_tables = [t for t in connected if t not in seen]
    return LinkResult(connected, matched_tables, sorted(set(matched_columns)), values, glossary_defs, join_tables)
