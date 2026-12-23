"""Embed every table of every Spider database and load it into the vector store.

  python scripts/build_index.py                 # uses T2S_STORE (default pgvector)
  python scripts/build_index.py --store chroma
  python scripts/build_index.py --neo4j         # also load the FK graph into Neo4j
"""
from __future__ import annotations

import argparse
import time

from text2sql.config import get_settings
from text2sql.data.spider import load_schemas
from text2sql.retrieval.embedder import make_embedder
from text2sql.retrieval.index import PgVectorStore, index_schemas
from text2sql.retrieval.schema_docs import build_docs
from text2sql.retrieval.search import build_store


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default=s.store, choices=["pgvector", "chroma", "memory"])
    ap.add_argument("--neo4j", action="store_true")
    args = ap.parse_args()

    schemas = load_schemas(s.spider_dir)
    docs = build_docs(schemas)
    emb = make_embedder(s.embed_model, dim=s.embed_dim)
    store = build_store(s, args.store)
    if hasattr(store, "reset"):
        store.reset()
    t0 = time.perf_counter()
    index_schemas(store, emb, docs)
    if isinstance(store, PgVectorStore):
        store.create_index()
    print(f"indexed {len(docs)} tables from {len(schemas)} databases into {args.store} "
          f"in {time.perf_counter() - t0:.1f}s")

    if args.neo4j:
        from text2sql.retrieval.schema_graph import Neo4jSchemaGraph

        g = Neo4jSchemaGraph(s.neo4j_uri, s.neo4j_user, s.neo4j_password)
        g.load(schemas)
        g.close()
        print("loaded FK graph into Neo4j")


if __name__ == "__main__":
    main()
