"""Run a model over the Spider dev set and report execution accuracy.

Examples
  python -m text2sql.eval.run_eval --backend openai --model text2sql --run-name qlora-fp16
  python -m text2sql.eval.run_eval --backend hf --model Qwen/Qwen2.5-Coder-1.5B-Instruct --run-name base
  python -m text2sql.eval.run_eval --backend gemini --run-name gemini-2.5-flash
  python -m text2sql.eval.run_eval --mode retrieval --store pgvector ...   # end to end with retrieval
"""
from __future__ import annotations

import argparse
import json
import statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from text2sql.config import get_settings
from text2sql.data.spider import load_examples, load_schemas, render_ddl, sqlite_path
from text2sql.eval.exec_acc import execution_match
from text2sql.llm.client import make_generator
from text2sql.prompts import build_messages, extract_sql


def _pct(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("--spider-dir", default=str(s.spider_dir))
    ap.add_argument("--split", default="dev.json")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--backend", default=s.backend, choices=["openai", "gemini", "hf"])
    ap.add_argument("--model", default=None, help="model name (openai/gemini) or path (hf)")
    ap.add_argument("--load-in-4bit", action="store_true", help="hf backend: NF4 quantization")
    ap.add_argument("--mode", default="full", choices=["full", "retrieval"],
                    help="full: whole gold schema in the prompt; retrieval: retrieved tables only")
    ap.add_argument("--store", default=s.store)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--run-name", required=True)
    ap.add_argument("--out", default="results/runs")
    args = ap.parse_args()

    spider = Path(args.spider_dir)
    schemas = load_schemas(spider)
    examples = load_examples(spider / args.split)[: args.limit]
    gen = make_generator(args.backend, s, model=args.model, load_in_4bit=args.load_in_4bit)

    retriever = None
    if args.mode == "retrieval":
        from text2sql.retrieval.search import build_retriever

        s.store = args.store
        retriever = build_retriever(s, schemas)
    # local HF generation is serialized by a lock, so extra workers only add queueing
    workers = 1 if args.backend == "hf" else args.workers

    def run(ex):
        db_id, tables = ex.db_id, None
        if retriever is not None:
            r = retriever.retrieve(ex.question)
            if r.db_id != ex.db_id:
                return {"question": ex.question, "gold": ex.query, "pred": "", "correct": False,
                        "error": f"wrong db: {r.db_id}", "latency_s": 0.0, "pt": None, "ct": None}
            tables = r.tables
        ddl = render_ddl(schemas[db_id], tables)
        out = gen.generate(build_messages(ddl, ex.question))
        pred = extract_sql(out.text)
        res = execution_match(sqlite_path(spider, db_id), ex.query, pred)
        return {"question": ex.question, "gold": ex.query, "pred": pred, "correct": res.correct,
                "error": res.error, "latency_s": out.latency_s, "pt": out.prompt_tokens, "ct": out.completion_tokens}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(run, examples))

    n = len(rows)
    lat = [r["latency_s"] for r in rows if r["latency_s"]]
    pts = [r["pt"] for r in rows if r["pt"]]
    cts = [r["ct"] for r in rows if r["ct"]]
    summary = {
        "run_name": args.run_name, "backend": args.backend, "model": args.model or s.llm_model,
        "mode": args.mode, "n": n,
        "exec_accuracy": round(sum(r["correct"] for r in rows) / max(n, 1), 4),
        "error_rate": round(sum(1 for r in rows if r["error"]) / max(n, 1), 4),
        "latency_p50_s": round(statistics.median(lat), 3) if lat else None,
        "latency_p95_s": round(_pct(lat, 0.95), 3) if lat else None,
        "avg_prompt_tokens": round(statistics.mean(pts), 1) if pts else None,
        "avg_completion_tokens": round(statistics.mean(cts), 1) if cts else None,
    }
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"eval_{args.run_name}.json").write_text(json.dumps(summary, indent=2))
    with (out_dir / f"eval_{args.run_name}.predictions.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
