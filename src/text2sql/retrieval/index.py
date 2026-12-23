"""Vector stores for schema documents: MemoryStore (NumPy), PgVectorStore (pgvector), ChromaStore.

All three expose the same two methods:
    add(docs, vectors)
    search(vec, k, db_id=None, **opts) -> list[Hit]
Scores are cosine similarity (higher is better).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from text2sql.retrieval.schema_docs import SchemaDoc


@dataclass
class Hit:
    db_id: str
    table: str
    score: float
    doc: str = ""


class MemoryStore:
    """Exact search in NumPy. Reference implementation and test double."""

    def __init__(self) -> None:
        self.docs: list[SchemaDoc] = []
        self.mat: np.ndarray | None = None

    def add(self, docs: list[SchemaDoc], vectors: np.ndarray) -> None:
        self.docs.extend(docs)
        self.mat = vectors if self.mat is None else np.vstack([self.mat, vectors])

    def search(self, vec: np.ndarray, k: int, db_id: str | None = None, **_) -> list[Hit]:
        if self.mat is None:
            return []
        scores = self.mat @ vec
        if db_id is not None:
            mask = np.array([d.db_id != db_id for d in self.docs])
            scores = np.where(mask, -np.inf, scores)
        order = np.argsort(-scores)[:k]
        return [
            Hit(self.docs[i].db_id, self.docs[i].table, float(scores[i]), self.docs[i].text)
            for i in order
            if np.isfinite(scores[i])
        ]


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class PgVectorStore:
    """Postgres + pgvector. HNSW index with cosine distance."""

    def __init__(self, dsn: str, dim: int = 384, table: str = "schema_docs"):
        from text2sql.db.pg import connect

        if not _IDENT.fullmatch(table):
            raise ValueError("invalid table name")
        self.table, self.dim = table, int(dim)
        self.conn = connect(dsn)
        self._create_table()

    def _create_table(self) -> None:
        self.conn.execute(
            f"CREATE TABLE IF NOT EXISTS {self.table} ("
            "id bigserial PRIMARY KEY, db_id text NOT NULL, table_name text NOT NULL, "
            f"doc text NOT NULL, embedding vector({self.dim}))"
        )

    def reset(self) -> None:
        self.conn.execute(f"DROP TABLE IF EXISTS {self.table}")
        self._create_table()

    def add(self, docs: list[SchemaDoc], vectors: np.ndarray) -> None:
        rows = [(d.db_id, d.table, d.text, v) for d, v in zip(docs, vectors, strict=True)]
        with self.conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {self.table} (db_id, table_name, doc, embedding) VALUES (%s, %s, %s, %s)",
                rows,
            )

    def create_index(self, m: int = 16, ef_construction: int = 64) -> None:
        self.conn.execute(
            f"CREATE INDEX IF NOT EXISTS {self.table}_hnsw ON {self.table} "
            f"USING hnsw (embedding vector_cosine_ops) WITH (m = {int(m)}, ef_construction = {int(ef_construction)})"
        )

    def drop_index(self) -> None:
        self.conn.execute(f"DROP INDEX IF EXISTS {self.table}_hnsw")

    def search(
        self,
        vec: np.ndarray,
        k: int,
        db_id: str | None = None,
        exact: bool = False,
        ef_search: int | None = None,
        **_,
    ) -> list[Hit]:
        # Note: with a WHERE filter, HNSW post-filters its candidate list and can return fewer
        # than k rows. For db-restricted queries raise ef_search (or enable iterative scans on
        # pgvector >= 0.8).
        where = "WHERE db_id = %s " if db_id else ""
        sql = (
            f"SELECT db_id, table_name, doc, 1 - (embedding <=> %s) AS score FROM {self.table} "
            f"{where}ORDER BY embedding <=> %s LIMIT %s"
        )
        params = [vec] + ([db_id] if db_id else []) + [vec, k]
        with self.conn.transaction():
            if exact:
                self.conn.execute("SET LOCAL enable_indexscan = off")
            if ef_search:
                self.conn.execute(f"SET LOCAL hnsw.ef_search = {int(ef_search)}")
            rows = self.conn.execute(sql, params).fetchall()
        return [Hit(r[0], r[1], float(r[3]), r[2]) for r in rows]


class ChromaStore:
    """ChromaDB baseline for the pgvector comparison."""

    def __init__(self, path: str | None = None, name: str = "schema_docs"):
        import chromadb

        self.name = name
        self.client = chromadb.PersistentClient(path=path) if path else chromadb.EphemeralClient()
        self.col = self.client.get_or_create_collection(name, metadata={"hnsw:space": "cosine"})

    def reset(self) -> None:
        self.client.delete_collection(self.name)
        self.col = self.client.get_or_create_collection(self.name, metadata={"hnsw:space": "cosine"})

    def add(self, docs: list[SchemaDoc], vectors: np.ndarray) -> None:
        self.col.add(
            ids=[f"{d.db_id}.{d.table}" for d in docs],
            embeddings=vectors.tolist(),
            documents=[d.text for d in docs],
            metadatas=[{"db_id": d.db_id, "table": d.table} for d in docs],
        )

    def search(self, vec: np.ndarray, k: int, db_id: str | None = None, **_) -> list[Hit]:
        res = self.col.query(
            query_embeddings=[vec.tolist()],
            n_results=k,
            where={"db_id": db_id} if db_id else None,
        )
        metas, dists, docs = res["metadatas"][0], res["distances"][0], res["documents"][0]
        return [Hit(m["db_id"], m["table"], 1.0 - float(d), doc) for m, d, doc in zip(metas, dists, docs, strict=True)]


def index_schemas(store, embedder, docs: list[SchemaDoc], batch: int = 256) -> None:
    """Embed and insert all schema docs (in batches)."""
    for i in range(0, len(docs), batch):
        chunk = docs[i : i + batch]
        store.add(chunk, embedder.encode([d.text for d in chunk]))
