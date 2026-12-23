"""FastAPI service + web workbench UI.  Run:  uvicorn text2sql.app.main:app --reload"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from text2sql.app.metrics import list_eval_runs, load_examples, load_metrics
from text2sql.app.pipeline import Pipeline, build_pipeline
from text2sql.app.schemas import AskRequest, AskResponse
from text2sql.config import get_settings
from text2sql.data.spider import render_ddl

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(pipeline: Pipeline | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if getattr(app.state, "pipeline", None) is None:
            app.state.pipeline = build_pipeline(get_settings())
        yield

    app = FastAPI(title="Text-to-SQL Assistant", version="0.1.0", lifespan=lifespan)
    app.state.pipeline = pipeline
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="frontend not found")
        return FileResponse(index_file)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/status")
    def api_status(request: Request) -> dict:
        pipe: Pipeline | None = getattr(request.app.state, "pipeline", None)
        return {
            "status": "ok",
            "pipeline_ready": pipe is not None,
            "database_count": len(pipe.schemas) if pipe is not None else 0,
            "runs": list_eval_runs(),
        }

    @app.get("/databases")
    def databases(request: Request) -> dict:
        return {"databases": sorted(request.app.state.pipeline.schemas)}

    @app.get("/databases/{db_id}/schema")
    def database_schema(db_id: str, request: Request) -> dict:
        pipe: Pipeline = request.app.state.pipeline
        schema = pipe.schemas.get(db_id)
        if schema is None:
            raise HTTPException(status_code=404, detail=f"unknown db_id: {db_id}")
        return {
            "db_id": schema.db_id,
            "tables": [
                {
                    "name": t.name,
                    "columns": [{"name": c, "type": ty} for c, ty in t.columns],
                    "primary_key": list(t.primary_key),
                }
                for t in schema.tables.values()
            ],
            "foreign_keys": [
                {
                    "table": fk.table,
                    "column": fk.column,
                    "ref_table": fk.ref_table,
                    "ref_column": fk.ref_column,
                }
                for fk in schema.foreign_keys
            ],
            "ddl": render_ddl(schema),
        }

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

    @app.post("/ask", response_model=AskResponse)
    def ask(req: AskRequest, request: Request) -> AskResponse:
        pipe: Pipeline = request.app.state.pipeline
        if req.db_id is not None and req.db_id not in pipe.schemas:
            raise HTTPException(status_code=404, detail=f"unknown db_id: {req.db_id}")
        return pipe.ask(req.question, req.db_id)

    return app


app = create_app()
