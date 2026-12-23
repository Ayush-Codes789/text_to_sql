"""Execution accuracy: a prediction is correct when it returns the same rows as the gold query.

Simplified relative to the official Spider test-suite evaluator: rows are compared as a
multiset (order matters only if the gold query has ORDER BY) and column order must match.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from text2sql.db.executor import QueryError, execute_readonly


def _norm(v):
    return round(v, 6) if isinstance(v, float) else v


def _norm_rows(rows: list[tuple]) -> list[tuple]:
    return [tuple(_norm(v) for v in r) for r in rows]


def results_match(gold_rows: list[tuple], pred_rows: list[tuple], ordered: bool) -> bool:
    g, p = _norm_rows(gold_rows), _norm_rows(pred_rows)
    return g == p if ordered else Counter(g) == Counter(p)


@dataclass
class ExecOutcome:
    correct: bool
    error: str | None = None


def execution_match(db_path: str | Path, gold_sql: str, pred_sql: str, timeout_s: float = 30.0) -> ExecOutcome:
    try:
        gold = execute_readonly(db_path, gold_sql, row_cap=None, timeout_s=timeout_s)
    except QueryError as e:
        return ExecOutcome(False, f"gold failed: {e}")
    try:
        pred = execute_readonly(db_path, pred_sql, row_cap=None, timeout_s=timeout_s)
    except QueryError as e:
        return ExecOutcome(False, str(e))
    ordered = "order by" in gold_sql.lower()
    return ExecOutcome(results_match(gold.rows, pred.rows, ordered))
