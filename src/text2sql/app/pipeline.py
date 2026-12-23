"""The request pipeline as a LangGraph state machine.

    input_guard -> retrieve -> generate -> sql_guard -> execute -> END
                                   ^                       |
                                   +---- repair on error --+   (up to max_attempts)

Any guard block ends the run immediately with the reason.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict

import sqlglot
from langgraph.graph import END, START, StateGraph

from text2sql.app.schemas import AskResponse, GuardInfo
from text2sql.config import Settings
from text2sql.data.spider import Schema, load_schemas, render_ddl, sqlite_path
from text2sql.db.executor import QueryError, execute_readonly
from text2sql.guard.input_guard import InputGuard, load_guard_config
from text2sql.guard.sql_guard import SQLGuard, referenced_tables, sensitive_columns
from text2sql.llm.base import Generator
from text2sql.prompts import NOT_SQL_RESPONSE, build_messages, extract_sql, is_not_sql_response
from text2sql.retrieval.search import SchemaRetriever


class State(TypedDict, total=False):
    question: str
    db_id: str | None
    clean_question: str
    tables: list[str]
    schema_ddl: str
    raw_sql: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool
    error: str | None
    blocked_by: str | None  # "input" | "sql"
    attempts: int
    t_retrieval_ms: int
    t_llm_ms: int
    t_exec_ms: int


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def _jsonable(v: Any) -> Any:
    return v.hex() if isinstance(v, (bytes, bytearray)) else v


@dataclass
class Pipeline:
    schemas: dict[str, Schema]
    retriever: SchemaRetriever
    generator: Generator
    input_guard: InputGuard
    sql_guard: SQLGuard
    db_path: Callable[[str], Path]
    row_cap: int = 100
    timeout_s: float = 10.0
    max_attempts: int = 2
    graph: Any = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.graph = self._build_graph()

    # ---- nodes -------------------------------------------------------------
    def _n_input(self, s: State) -> State:
        res = self.input_guard.check(s["question"])
        if not res.allowed:
            return {"blocked_by": "input", "error": res.reason}
        return {"clean_question": res.text}

    def _n_retrieve(self, s: State) -> State:
        t0 = time.perf_counter()
        try:
            r = self.retriever.retrieve(s["clean_question"], s.get("db_id"))
        except LookupError as e:
            return {"error": str(e), "t_retrieval_ms": _ms(t0)}
        ddl = render_ddl(self.schemas[r.db_id], r.tables)
        return {"db_id": r.db_id, "tables": r.tables, "schema_ddl": ddl, "t_retrieval_ms": _ms(t0)}

    def _n_generate(self, s: State) -> State:
        t0 = time.perf_counter()
        err = s.get("error")
        msgs = build_messages(
            s["schema_ddl"], s["clean_question"],
            previous_sql=s.get("raw_sql") if err else None, error=err,
        )
        out = self.generator.generate(msgs)
        return {
            "raw_sql": extract_sql(out.text),
            "attempts": s.get("attempts", 0) + 1,
            "error": None,
            "t_llm_ms": s.get("t_llm_ms", 0) + _ms(t0),
        }

    def _n_sql_guard(self, s: State) -> State:
        if is_not_sql_response(s["raw_sql"]):
            return {"blocked_by": "sql", "error": NOT_SQL_RESPONSE}
        res = self.sql_guard.check(s["raw_sql"], self.schemas[s["db_id"]].table_names())
        if not res.allowed:
            if res.reason and res.reason.startswith("table not allowed:"):
                return {"blocked_by": "sql", "error": NOT_SQL_RESPONSE}
            return {"blocked_by": "sql", "error": res.reason}
        # Reject table-less constant SELECTs (e.g. "SELECT 'here is a joke'") on off-topic prompts.
        stmt = sqlglot.parse_one(res.sql, read="sqlite")
        if not referenced_tables(stmt):
            return {"blocked_by": "sql", "error": NOT_SQL_RESPONSE}
        return {"sql": res.sql}

    def _n_execute(self, s: State) -> State:
        t0 = time.perf_counter()
        try:
            r = execute_readonly(
                self.db_path(s["db_id"]), s["sql"], row_cap=self.row_cap, timeout_s=self.timeout_s
            )
        except QueryError as e:
            return {"error": str(e), "t_exec_ms": s.get("t_exec_ms", 0) + _ms(t0)}
        return {
            "columns": r.columns,
            "rows": [[_jsonable(v) for v in row] for row in r.rows],
            "truncated": r.truncated,
            "error": None,
            "t_exec_ms": s.get("t_exec_ms", 0) + _ms(t0),
        }

    # ---- routing -----------------------------------------------------------
    @staticmethod
    def _after_input(s: State) -> str:
        return END if s.get("blocked_by") else "retrieve"

    @staticmethod
    def _after_retrieve(s: State) -> str:
        return END if s.get("error") else "generate"

    @staticmethod
    def _after_guard(s: State) -> str:
        return END if s.get("blocked_by") else "execute"

    def _after_exec(self, s: State) -> str:
        if s.get("error") and s.get("attempts", 0) < self.max_attempts:
            return "generate"  # self-correction: the error goes back into the prompt
        return END

    def _build_graph(self):
        g = StateGraph(State)
        g.add_node("input_guard", self._n_input)
        g.add_node("retrieve", self._n_retrieve)
        g.add_node("generate", self._n_generate)
        g.add_node("sql_guard", self._n_sql_guard)
        g.add_node("execute", self._n_execute)
        g.add_edge(START, "input_guard")
        g.add_conditional_edges("input_guard", self._after_input, {"retrieve": "retrieve", END: END})
        g.add_conditional_edges("retrieve", self._after_retrieve, {"generate": "generate", END: END})
        g.add_edge("generate", "sql_guard")
        g.add_conditional_edges("sql_guard", self._after_guard, {"execute": "execute", END: END})
        g.add_conditional_edges("execute", self._after_exec, {"generate": "generate", END: END})
        return g.compile()

    # ---- public API ----------------------------------------------------------
    def ask(self, question: str, db_id: str | None = None) -> AskResponse:
        st: State = self.graph.invoke({"question": question, "db_id": db_id, "attempts": 0})
        blocked = st.get("blocked_by")
        guard = GuardInfo(
            input="block" if blocked == "input" else "pass",
            sql="skipped" if blocked == "input" or "raw_sql" not in st else ("block" if blocked == "sql" else "pass"),
            reason=st.get("error") if blocked else None,
        )
        return AskResponse(
            question=question,
            sql=st.get("sql"),
            columns=st.get("columns", []),
            rows=st.get("rows", []),
            truncated=st.get("truncated", False),
            db_id=st.get("db_id"),
            tables=st.get("tables", []),
            guard=guard,
            attempts=st.get("attempts", 0),
            latency_ms={
                "retrieval": st.get("t_retrieval_ms", 0),
                "llm": st.get("t_llm_ms", 0),
                "exec": st.get("t_exec_ms", 0),
            },
            error=st.get("error"),
        )


def build_pipeline(s: Settings) -> Pipeline:
    """Assemble the real pipeline from settings (index must already be built)."""
    from text2sql.llm.client import make_generator
    from text2sql.retrieval.search import build_retriever

    schemas = load_schemas(s.spider_dir)
    cfg = load_guard_config(s.guard_config)
    sens = sensitive_columns(schemas, cfg["sql"].get("forbidden_column_patterns", []))
    return Pipeline(
        schemas=schemas,
        retriever=build_retriever(s, schemas),
        generator=make_generator(s.backend, s),
        input_guard=InputGuard(cfg["input"]),
        sql_guard=SQLGuard(cfg["sql"], sens),
        db_path=lambda db: sqlite_path(s.spider_dir, db),
        row_cap=s.row_cap,
        timeout_s=s.timeout_s,
        max_attempts=s.max_attempts,
    )
