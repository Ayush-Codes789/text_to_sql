"""Lightweight UI preview server (works without Postgres, Spider, Torch, or an LLM server).

Serves the frontend at http://localhost:8080 along with real /metrics and /examples data
from results/runs/. Useful for inspecting the Benchmarks dashboard, Eval Explorer, and
Query Workbench UI before starting the full FastAPI + pgvector + LLM backend.

Usage:  python scripts/serve_ui.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from text2sql.app.metrics import list_eval_runs, load_examples, load_metrics  # noqa: E402

STATIC_DIR = ROOT / "src" / "text2sql" / "app" / "static"


def create_preview_app() -> FastAPI:
    app = FastAPI(title="Text-to-SQL Studio (UI Preview)", version="0.1.0")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "mode": "preview"}

    @app.get("/api/status")
    def api_status() -> dict:
        return {
            "status": "ok",
            "mode": "preview",
            "pipeline_ready": False,
            "database_count": 0,
            "runs": list_eval_runs(),
        }

    @app.get("/databases")
    def databases() -> dict:
        return {"databases": []}

    @app.get("/metrics")
    def metrics() -> dict:
        return load_metrics()

    @app.get("/examples")
    def examples(
        run: str | None = Query(default=None),
        status: str = Query(default="all", pattern="^(all|correct|wrong_rows|sql_error)$"),
        q: str = Query(default="", max_length=200),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> dict:
        return load_examples(run_name=run, status=status, query=q, limit=limit)

    @app.post("/ask")
    def ask() -> dict:
        raise HTTPException(
            status_code=503,
            detail=(
                "Live /ask pipeline is not attached in UI preview mode. "
                "Start the full backend with `make serve` (requires Spider data + model server) "
                "to execute queries against SQLite."
            ),
        )

    return app


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    uvicorn.run(create_preview_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
