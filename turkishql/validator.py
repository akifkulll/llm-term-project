"""Static validation of generated SQL before it touches the database.

Rules (each failure produces a message that is fed back to the LLM for automatic correction):
  * exactly one statement, and it must be a read-only query (SELECT / WITH ... SELECT / UNION ...),
  * no write, DDL, PRAGMA, ATTACH or transaction nodes anywhere in the tree,
  * only tables from the catalog (or CTEs defined in the query),
  * no `date('now')` / CURRENT_DATE: relative dates must be computed from the reference date,
  * text literals compared with categorical columns must exist in the database (value validation).
The database connection is additionally opened read-only with an SQLite authorizer (see db.py).
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from .catalog import TABLE_BY_NAME

_FORBIDDEN = tuple(getattr(exp, n) for n in (
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "Command", "Pragma", "Merge", "TruncateTable",
    "Attach", "Detach", "Transaction", "Commit", "Rollback", "Set", "Use", "Copy", "LoadData", "Grant",
) if hasattr(exp, n))

_NOW = re.compile(r"""(date|datetime|strftime|julianday)\s*\(\s*(?:'[^']*'\s*,\s*)?['"]now['"]|current_(date|timestamp)""", re.I)


@dataclass
class ValidationResult:
    ok: bool
    sql: str
    errors: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)


def extract_sql(text: str) -> str:
    """Pull the SQL out of an LLM reply (```sql fences, prose around it, trailing semicolons)."""
    m = re.search(r"```(?:sql|sqlite)?\s*(.*?)```", text, re.S | re.I)
    sql = m.group(1) if m else text
    if not m:
        m2 = re.search(r"\b(WITH|SELECT)\b.*", sql, re.S | re.I)
        sql = m2.group(0) if m2 else sql
    sql = sql.strip()
    while sql.endswith(";"):
        sql = sql[:-1].rstrip()
    return sql


def validate(sql: str) -> ValidationResult:
    if not sql.strip():
        return ValidationResult(False, sql, ["Boş SQL üretildi."])
    try:
        statements = [s for s in sqlglot.parse(sql, read="sqlite") if s is not None]
    except ParseError as e:
        return ValidationResult(False, sql, [f"SQL sözdizimi hatası: {str(e).splitlines()[0]}"])
    if len(statements) != 1:
        return ValidationResult(False, sql, ["Tek bir SQL ifadesi üretilmeli (birden fazla ifade bulundu)."])
    tree = statements[0]

    errors: list[str] = []
    if not isinstance(tree, exp.Query):
        errors.append("Yalnızca SELECT sorgularına izin verilir.")
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            errors.append(f"İzin verilmeyen işlem: {type(node).__name__.upper()}. Veritabanı salt okunurdur.")
            break

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    used: list[str] = []
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if not name or name in cte_names:
            continue
        if name not in TABLE_BY_NAME:
            errors.append(f"Bilinmeyen tablo: '{t.name}'. Kullanılabilir tablolar: {', '.join(TABLE_BY_NAME)}.")
        elif name not in used:
            used.append(name)

    if _NOW.search(sql):
        errors.append("date('now') / CURRENT_DATE kullanma; göreli tarihleri verilen referans tarihten hesapla "
                      "ve tarih sabitleri ('YYYY-MM-DD') yaz.")
    if not errors:
        errors += check_literal_values(tree, used)
    return ValidationResult(not errors, sql, errors, used)


def check_literal_values(tree: exp.Expression, tables: list[str]) -> list[str]:
    """Value validation: `col = 'text'` / `col IN ('a', 'b')` on a categorical column must use a value that exists
    in the database. Catches hallucinated values ('Eskişehir Şubesi') and wrong spellings ('kredi kartı')
    before execution, and suggests the closest real values for the correction step."""
    from .db import distinct_values
    from .textutil import fold

    known = distinct_values()
    errors: list[str] = []
    pairs: list[tuple[exp.Column, exp.Literal]] = []
    for node in tree.find_all(exp.EQ, exp.NEQ):
        left, right = node.this, node.expression
        if isinstance(right, exp.Column) and isinstance(left, exp.Literal):
            left, right = right, left
        if isinstance(left, exp.Column) and isinstance(right, exp.Literal) and right.is_string:
            pairs.append((left, right))
    for node in tree.find_all(exp.In):
        if isinstance(node.this, exp.Column):
            pairs += [(node.this, e) for e in node.expressions if isinstance(e, exp.Literal) and e.is_string]

    for col, lit in pairs:
        allowed: set[str] = set()
        for (t, c), vals in known.items():
            if c == col.name.lower() and t in tables:
                allowed.update(vals)
        if not allowed or lit.this in allowed:
            continue
        ranked = sorted(allowed, key=lambda v: -difflib.SequenceMatcher(None, fold(v), fold(lit.this)).ratio())
        errors.append(f"'{lit.this}' değeri {col.name} kolonunda yok. Olası değerler: "
                      + ", ".join(f"'{v}'" for v in ranked[:6]) + ".")
    return errors
