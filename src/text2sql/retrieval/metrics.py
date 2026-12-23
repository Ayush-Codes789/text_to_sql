"""Retrieval metrics: which tables does the gold SQL need?"""
from __future__ import annotations

import sqlglot
from sqlglot.errors import SqlglotError

from text2sql.guard.sql_guard import referenced_tables


def gold_tables(sql: str) -> set[str] | None:
    try:
        return referenced_tables(sqlglot.parse_one(sql, read="sqlite"))
    except SqlglotError:
        return None
