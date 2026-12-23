"""Read-only SQLite execution with a wall-clock timeout and a row cap."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path


class QueryError(Exception):
    """Raised for any execution failure (syntax error, missing table, timeout...)."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool = False


def execute_readonly(
    db_path: str | Path,
    sql: str,
    *,
    row_cap: int | None = 100,
    timeout_s: float = 10.0,
) -> QueryResult:
    """Run one query against a SQLite file opened read-only.

    Safety is enforced by the connection, not only by prompts or the SQL guard:
    `mode=ro` plus `PRAGMA query_only` reject writes, and a progress handler aborts
    queries that run past `timeout_s`. Pass row_cap=None to fetch everything (evaluation).
    """
    uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=timeout_s)
    except sqlite3.Error as e:
        raise QueryError(str(e)) from e
    try:
        conn.text_factory = lambda b: b.decode("utf-8", errors="replace")
        conn.execute("PRAGMA query_only = ON")
        deadline = time.monotonic() + timeout_s
        conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        cur = conn.execute(sql)
        columns = [d[0] for d in cur.description] if cur.description else []
        if row_cap is None:
            rows, truncated = cur.fetchall(), False
        else:
            rows = cur.fetchmany(row_cap + 1)
            truncated = len(rows) > row_cap
            rows = rows[:row_cap]
        return QueryResult(columns, [tuple(r) for r in rows], truncated)
    except (sqlite3.Error, sqlite3.Warning) as e:
        msg = "query timed out" if "interrupted" in str(e).lower() else str(e)
        raise QueryError(msg) from e
    finally:
        conn.close()
