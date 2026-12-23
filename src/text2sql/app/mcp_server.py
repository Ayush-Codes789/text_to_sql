"""Expose the assistant as an MCP tool so any MCP client (Claude Desktop, agents) can query the databases.

Run:  python -m text2sql.app.mcp_server
"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from text2sql.app.pipeline import Pipeline, build_pipeline
from text2sql.config import get_settings

mcp = FastMCP("text2sql")
_pipeline: Pipeline | None = None


def _get() -> Pipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = build_pipeline(get_settings())
    return _pipeline


@mcp.tool()
def list_databases() -> list[str]:
    """List the databases the assistant can query."""
    return sorted(_get().schemas)


@mcp.tool()
def ask_database(question: str, db_id: str | None = None) -> dict:
    """Answer a natural-language question with a guarded, read-only SQL query.

    Returns the generated SQL, result rows, tables used, and the guard decisions.
    If db_id is omitted the database is chosen by schema retrieval.
    """
    return _get().ask(question, db_id).model_dump()


if __name__ == "__main__":
    mcp.run()
