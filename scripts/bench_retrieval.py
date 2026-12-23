"""Retrieval benchmark: database accuracy, table recall@k and latency per store.

  python scripts/bench_retrieval.py --stores memory,pgvector-exact,pgvector-hnsw,chroma --k 3,5
  python scripts/bench_retrieval.py --stores memory --graph      # add FK expansion

Stores
  memory          NumPy exact search (reference)
  pgvector-exact  Postgres, no index (seq scan)
  pgvector-hnsw   Postgres + HNSW index
  chroma          ChromaDB
Latency includes embedding the question. recall@k = |gold tables found| / |gold tables|, 0 when the
database is routed wrongly.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from text2sql.config import get_settings
from text2sql.data.spider import load_examples, load_schemas
from text2sql.retrieval.embedder import make_embedder
from text2sql.retrieval.index import ChromaStore, MemoryStore, PgVectorStore
from text2sql.retrieval.metrics import gold_tables
from text2sql.retrieval.schema_docs import build_docs
from text2sql.retrieval.schema_graph import SchemaGraph
from text2sql.retrieval.search import SchemaRetriever


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def build(kind, s, docs, vecs, ef_search):
    opts: dict = {}
    if kind == "memory":
        store = MemoryStore()
    elif kind == "chroma":
        store = ChromaStore(None, name="bench_schema_docs")
        store.reset()
    elif kind in ("pgvector-exact", "pgvector-hnsw"):
        store = PgVectorStore(s.pg_dsn, s.embed_dim)
        store.reset()
    else:
        raise SystemExit(f"unknown store {kind}")
    store.add(docs, vecs)
    if kind == "pgvector-hnsw":
        store.create_index()
        opts = {"ef_search": ef_search}
    if kind == "pgvector-exact":
        opts = {"exact": True}
    return store, opts


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("--spider-dir", default=str(s.spider_dir))
    ap.add_argument("--split", default="dev.json")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--stores", default="memory,pgvector-exact,pgvector-hnsw,chroma")
    ap.add_argument("--k", default="3,5")
    ap.add_argument("--graph", action="store_true", help="expand retrieved tables along foreign keys")
    ap.add_argument("--ef-search", type=int, default=40)
    ap.add_argument("--embedder", default="sentence-transformers", choices=["sentence-transformers", "hashing"])
    ap.add_argument("--out", default="results/runs/retrieval.json")
    args = ap.parse_args()

    schemas = load_schemas(args.spider_dir)
    examples = load_examples(Path(args.spider_dir) / args.split)[: args.limit]
    emb = make_embedder(s.embed_model, kind=args.embedder, dim=s.embed_dim)
    docs = build_docs(schemas)
    vecs = emb.encode([d.text for d in docs])
    graph = SchemaGraph(schemas) if args.graph else None

    results = []
    for kind in args.stores.split(","):
        store, opts = build(kind, s, docs, vecs, args.ef_search)
        for k in (int(x) for x in args.k.split(",")):
            retr = SchemaRetriever(store, emb, graph=graph, top_k=k, pool=s.search_pool, search_opts=opts)
            lat, db_ok, recalls = [], 0, []
            for ex in examples:
                gold = gold_tables(ex.query)
                t0 = time.perf_counter()
                r = retr.retrieve(ex.question)
                lat.append((time.perf_counter() - t0) * 1000)
                ok = r.db_id == ex.db_id
                db_ok += ok
                if gold:
                    got = {t.lower() for t in r.tables}
                    recalls.append(len(gold & got) / len(gold) if ok else 0.0)
            results.append({
                "store": kind, "k": k, "graph": args.graph, "n": len(examples),
                "db_accuracy": round(db_ok / len(examples), 4),
                "table_recall": round(statistics.mean(recalls), 4) if recalls else None,
                "p50_ms": round(statistics.median(lat), 2), "p95_ms": round(pct(lat, 0.95), 2),
            })
            print(results[-1])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
