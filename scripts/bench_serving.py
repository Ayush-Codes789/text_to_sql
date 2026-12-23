"""Serving benchmark: throughput and latency at several concurrency levels.

  # vLLM (or Ollama / llama.cpp server) through its OpenAI-compatible endpoint
  python scripts/bench_serving.py --backend openai --base-url http://localhost:8000/v1 \
      --model text2sql --run-name vllm-fp16
  # plain Transformers baseline (requests are serialized by a lock, like a naive server)
  python scripts/bench_serving.py --backend hf --hf-path ./merged_16bit --run-name transformers-fp16

Same prompts, same max_tokens, temperature 0 for every run. Latency is measured end to end per request.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from text2sql.config import get_settings
from text2sql.data.spider import load_examples, load_schemas, render_ddl
from text2sql.prompts import build_messages


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def make_call(args, s):
    if args.backend == "openai":
        from openai import OpenAI

        client = OpenAI(base_url=args.base_url or s.llm_base_url, api_key=s.llm_api_key)
        model = args.model or s.llm_model

        def call(msgs):
            r = client.chat.completions.create(model=model, messages=msgs, temperature=0, max_tokens=args.max_tokens)
            return r.usage.completion_tokens if r.usage else 0

        return call
    from text2sql.llm.hf_local import HFGenerator

    gen = HFGenerator(args.hf_path, args.max_tokens, load_in_4bit=args.load_in_4bit)
    return lambda msgs: gen.generate(msgs).completion_tokens or 0


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["openai", "hf"], default="openai")
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--hf-path", default=None)
    ap.add_argument("--load-in-4bit", action="store_true")
    ap.add_argument("--spider-dir", default=str(s.spider_dir))
    ap.add_argument("--concurrency", default="1,4,16")
    ap.add_argument("--requests", type=int, default=48, help="requests per concurrency level")
    ap.add_argument("--max-tokens", type=int, default=128)
    ap.add_argument("--run-name", required=True)
    ap.add_argument("--out", default="results/runs")
    args = ap.parse_args()

    schemas = load_schemas(args.spider_dir)
    exs = load_examples(Path(args.spider_dir) / "dev.json")
    prompts = [build_messages(render_ddl(schemas[e.db_id]), e.question) for e in exs]
    prompts = (prompts * (args.requests // len(prompts) + 1))[: args.requests]
    call = make_call(args, s)
    for p in prompts[:2]:  # warm-up (model load, CUDA graphs, caches)
        call(p)

    levels = []
    for c in (int(x) for x in args.concurrency.split(",")):
        def timed(msgs):
            t0 = time.perf_counter()
            toks = call(msgs)
            return time.perf_counter() - t0, toks

        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=c) as pool:
            out = list(pool.map(timed, prompts))
        wall = time.perf_counter() - t0
        lats = [o[0] for o in out]
        toks = sum(o[1] for o in out)
        levels.append({
            "concurrency": c, "requests": len(out),
            "throughput_tok_s": round(toks / wall, 1), "req_per_s": round(len(out) / wall, 2),
            "p50_s": round(statistics.median(lats), 3), "p95_s": round(pct(lats, 0.95), 3),
        })
        print(levels[-1])

    res = {"run_name": args.run_name, "backend": args.backend, "max_tokens": args.max_tokens, "levels": levels}
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / f"serving_{args.run_name}.json").write_text(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
