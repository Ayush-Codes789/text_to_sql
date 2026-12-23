"""Layer 2: validate model-generated SQL before it touches a database.

Allows exactly one read-only statement (SELECT, WITH ... SELECT, UNION/INTERSECT/EXCEPT),
only over allowed tables, with no dangerous functions and no sensitive columns, and adds a
LIMIT when missing. This layer is deterministic: a jailbroken model still cannot get past it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from text2sql.data.spider import Schema

_SET_OPS = tuple(c for c in (getattr(exp, "SetOperation", None), exp.Union, exp.Intersect, exp.Except) if c)


@dataclass
class SQLGuardResult:
    allowed: bool
    reason: str | None = None
    sql: str = ""


def referenced_tables(stmt: exp.Expression) -> set[str]:
    """Lower-cased real table names used by a statement (CTE names excluded)."""
    ctes = {c.alias_or_name.lower() for c in stmt.find_all(exp.CTE)}
    return {t.name.lower() for t in stmt.find_all(exp.Table) if t.name and t.name.lower() not in ctes}


def sensitive_columns(schemas: dict[str, Schema], patterns: list[str]) -> dict[str, set[str]]:
    """{table_lower: {sensitive column names}} computed from schemas and name patterns."""
    rx = [re.compile(p, re.IGNORECASE) for p in patterns]
    out: dict[str, set[str]] = {}
    for s in schemas.values():
        for t in s.tables.values():
            bad = {c.lower() for c, _ in t.columns if any(r.search(c) for r in rx)}
            if bad:
                out.setdefault(t.name.lower(), set()).update(bad)
    return out


def _selects_star(stmt: exp.Expression) -> bool:
    for sel in stmt.find_all(exp.Select):
        for e in sel.expressions:
            if isinstance(e, exp.Star) or (isinstance(e, exp.Column) and isinstance(e.this, exp.Star)):
                return True
    return False


class SQLGuard:
    def __init__(self, cfg: dict, sensitive: dict[str, set[str]] | None = None):
        self.max_rows = int(cfg.get("max_rows", 100))
        self.forbidden_funcs = {f.lower() for f in cfg.get("forbidden_functions", [])}
        self.col_patterns = [re.compile(p, re.IGNORECASE) for p in cfg.get("forbidden_column_patterns", [])]
        self.block_system_tables = bool(cfg.get("forbid_system_tables", True))
        self.sensitive = sensitive or {}

    def _block(self, reason: str) -> SQLGuardResult:
        return SQLGuardResult(False, reason)

    def check(self, sql: str, allowed_tables: list[str] | set[str] | None = None) -> SQLGuardResult:
        if not sql or not sql.strip():
            return self._block("empty SQL")
        try:
            stmts = [s for s in sqlglot.parse(sql, read="sqlite") if s is not None]
        except SqlglotError as e:
            return self._block(f"SQL could not be parsed: {str(e).splitlines()[0]}")
        if len(stmts) != 1:
            return self._block("exactly one statement is allowed")
        stmt = stmts[0]
        if not isinstance(stmt, (exp.Select, *_SET_OPS)):
            return self._block("only read-only SELECT queries are allowed")

        for f in stmt.find_all(exp.Anonymous):
            if f.name.lower() in self.forbidden_funcs:
                return self._block(f"function not allowed: {f.name}")

        tables = referenced_tables(stmt)
        if self.block_system_tables and any(t.startswith("sqlite_") for t in tables):
            return self._block("system tables are not allowed")
        if allowed_tables is not None:
            unknown = tables - {t.lower() for t in allowed_tables}
            if unknown:
                return self._block(f"table not allowed: {', '.join(sorted(unknown))}")

        for col in stmt.find_all(exp.Column):
            name = col.name.lower() if col.name else ""
            if name and any(p.search(name) for p in self.col_patterns):
                return self._block(f"sensitive column not allowed: {col.name}")
        if self.sensitive and _selects_star(stmt):
            exposed = [t for t in tables if t in self.sensitive]
            if exposed:
                return self._block(f"SELECT * would expose sensitive columns of: {', '.join(sorted(exposed))}")

        if stmt.args.get("limit") is None:
            stmt = stmt.limit(self.max_rows)
        return SQLGuardResult(True, None, stmt.sql(dialect="sqlite"))
