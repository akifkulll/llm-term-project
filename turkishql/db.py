"""Read-only, sandboxed SQL execution on the demo database."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import seed
from .catalog import TABLES
from .config import settings
from .textutil import fold, tr_lower

_ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
if hasattr(sqlite3, "SQLITE_RECURSIVE"):
    _ALLOWED_ACTIONS.add(sqlite3.SQLITE_RECURSIVE)


def _authorizer(action, arg1, arg2, dbname, source):  # noqa: ANN001
    # Defence in depth: even if a write statement slipped past the validator, SQLite refuses it.
    return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


def ensure_database(path: Path | None = None) -> Path:
    return seed.build(path or settings.db_path)


def connect_readonly(path: Path | None = None) -> sqlite3.Connection:
    path = ensure_database(path)
    con = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True, check_same_thread=False)
    con.execute("PRAGMA query_only = ON")
    # Turkish-aware helpers the model may use: TR_LOWER('İSTANBUL') = 'istanbul'
    con.create_function("TR_LOWER", 1, lambda s: tr_lower(s) if isinstance(s, str) else s, deterministic=True)
    con.create_function("TR_FOLD", 1, lambda s: fold(s) if isinstance(s, str) else s, deterministic=True)
    con.set_authorizer(_authorizer)
    return con


@dataclass
class QueryResult:
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    truncated: bool = False
    error: str | None = None
    elapsed_ms: float = 0.0

    @property
    def ok(self) -> bool:
        return self.error is None


def execute(sql: str, max_rows: int | None = None, timeout_ms: int | None = None,
            path: Path | None = None) -> QueryResult:
    max_rows = max_rows or settings.max_rows
    timeout_ms = timeout_ms or settings.query_timeout_ms
    con = connect_readonly(path)
    deadline = time.perf_counter() + timeout_ms / 1000
    con.set_progress_handler(lambda: 1 if time.perf_counter() > deadline else 0, 10_000)
    t0 = time.perf_counter()
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(max_rows + 1)
        truncated = len(rows) > max_rows
        return QueryResult(cols, [tuple(r) for r in rows[:max_rows]], truncated, None,
                           (time.perf_counter() - t0) * 1000)
    except sqlite3.OperationalError as e:
        msg = str(e)
        if msg == "interrupted":
            msg = f"Sorgu zaman aşımına uğradı (>{timeout_ms} ms)."
        return QueryResult(error=msg, elapsed_ms=(time.perf_counter() - t0) * 1000)
    except sqlite3.DatabaseError as e:
        return QueryResult(error=str(e), elapsed_ms=(time.perf_counter() - t0) * 1000)
    finally:
        con.close()


@lru_cache(maxsize=1)
def distinct_values(path_str: str = "") -> dict[tuple[str, str], list[str]]:
    """Distinct values of every column flagged `link_values` (used for value linking)."""
    con = connect_readonly(Path(path_str) if path_str else None)
    out: dict[tuple[str, str], list[str]] = {}
    try:
        for t in TABLES:
            for c in t.columns:
                if c.link_values:
                    rows = con.execute(
                        f"SELECT DISTINCT {c.name} FROM {t.name} WHERE {c.name} IS NOT NULL LIMIT 500").fetchall()
                    out[(t.name, c.name)] = [r[0] for r in rows if isinstance(r[0], str)]
    finally:
        con.close()
    return out


def sample_rows(table: str, n: int = 2) -> tuple[list[str], list[tuple]]:
    con = connect_readonly()
    try:
        cur = con.execute(f"SELECT * FROM {table} LIMIT {int(n)}")
        return [d[0] for d in cur.description], cur.fetchall()
    finally:
        con.close()
