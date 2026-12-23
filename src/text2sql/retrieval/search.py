"""Schema retrieval: question -> (database, relevant tables)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from text2sql.config import Settings
from text2sql.data.spider import Schema
from text2sql.retrieval.embedder import Embedder, make_embedder
from text2sql.retrieval.index import ChromaStore, Hit, MemoryStore, PgVectorStore, index_schemas
from text2sql.retrieval.schema_docs import build_docs


@dataclass
class Retrieval:
    db_id: str
    tables: list[str]
    hits: list[Hit]


class SchemaRetriever:
    def __init__(
        self,
        store,
        embedder: Embedder,
        graph=None,
        top_k: int = 5,
        pool: int = 20,
        max_expand: int = 2,
        search_opts: dict | None = None,
    ):
        self.store, self.embedder, self.graph = store, embedder, graph
        self.top_k, self.pool, self.max_expand = top_k, pool, max_expand
        self.search_opts = search_opts or {}

    def retrieve(self, question: str, db_id: str | None = None) -> Retrieval:
        vec = self.embedder.encode([question])[0]
        hits = self.store.search(vec, self.pool, db_id=db_id, **self.search_opts)
        if not hits:
            raise LookupError("no schema documents found" + (f" for db '{db_id}'" if db_id else ""))
        if db_id is None:
            # route to the database whose tables collectively match the question best
            score: dict[str, float] = defaultdict(float)
            for h in hits:
                score[h.db_id] += max(h.score, 0.0)
            db_id = max(score, key=score.get)
        chosen = [h for h in hits if h.db_id == db_id][: self.top_k]
        tables = [h.table for h in chosen]
        if self.graph is not None:
            tables = self.graph.expand(db_id, tables, self.max_expand)
        return Retrieval(db_id, tables, chosen)


def build_store(settings: Settings, kind: str | None = None):
    kind = kind or settings.store
    if kind == "memory":
        return MemoryStore()
    if kind == "chroma":
        return ChromaStore(str(settings.chroma_dir))
    if kind == "pgvector":
        return PgVectorStore(settings.pg_dsn, settings.embed_dim)
    raise ValueError(f"unknown store: {kind}")


def build_graph(settings: Settings, schemas: dict[str, Schema]):
    if settings.use_neo4j:
        from text2sql.retrieval.schema_graph import Neo4jSchemaGraph

        return Neo4jSchemaGraph(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    from text2sql.retrieval.schema_graph import SchemaGraph

    return SchemaGraph(schemas)


def build_retriever(
    settings: Settings,
    schemas: dict[str, Schema],
    use_graph: bool = True,
    embedder: Embedder | None = None,
) -> SchemaRetriever:
    emb = embedder or make_embedder(settings.embed_model, dim=settings.embed_dim)
    store = build_store(settings)
    if isinstance(store, MemoryStore):  # in-process store: nothing persists, so index at startup
        index_schemas(store, emb, build_docs(schemas))
    return SchemaRetriever(
        store,
        emb,
        graph=build_graph(settings, schemas) if use_graph else None,
        top_k=settings.top_k_tables,
        pool=settings.search_pool,
    )
