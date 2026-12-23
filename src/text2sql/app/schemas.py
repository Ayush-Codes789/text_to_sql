from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    db_id: str | None = None


class GuardInfo(BaseModel):
    input: Literal["pass", "block"]
    sql: Literal["pass", "block", "skipped"]
    reason: str | None = None


class AskResponse(BaseModel):
    question: str
    sql: str | None = None
    columns: list[str] = []
    rows: list[list[Any]] = []
    truncated: bool = False
    db_id: str | None = None
    tables: list[str] = []
    guard: GuardInfo
    attempts: int = 0
    latency_ms: dict[str, int] = {}
    error: str | None = None
