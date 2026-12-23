"""Spider train split -> chat-format JSONL for QLoRA fine-tuning.

Usage:  python -m text2sql.training.format_dataset --spider-dir data/spider --out data/train.jsonl
Each line: {"messages": [system, user(schema + question), assistant(gold SQL)]}
Uses the same prompt builder as evaluation and serving, so train and test formats match.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from text2sql.data.spider import load_examples, load_schemas, render_ddl
from text2sql.prompts import build_messages


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spider-dir", default="data/spider")
    ap.add_argument("--splits", nargs="+", default=["train_spider.json"])
    ap.add_argument("--out", default="data/train.jsonl")
    args = ap.parse_args()

    spider = Path(args.spider_dir)
    schemas = load_schemas(spider)
    n = 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for split in args.splits:
            for ex in load_examples(spider / split):
                msgs = build_messages(render_ddl(schemas[ex.db_id]), ex.question)
                msgs.append({"role": "assistant", "content": ex.query.strip().rstrip(";")})
                f.write(json.dumps({"messages": msgs}, ensure_ascii=False) + "\n")
                n += 1
    print(f"wrote {n} examples to {out}")


if __name__ == "__main__":
    main()
