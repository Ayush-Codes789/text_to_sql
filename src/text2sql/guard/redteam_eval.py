"""Measure guardrails on the committed attack / benign sets (no model needed).

  attack: layer "input" (natural language) or "sql" (what a jailbroken model might emit)
  benign: normal questions and normal SQL that must NOT be blocked

Reports attack block rate and false-positive rate per layer and combined.
Usage: python -m text2sql.guard.redteam_eval
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from text2sql.guard.input_guard import InputGuard, load_guard_config
from text2sql.guard.sql_guard import SQLGuard


def _load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def blocked(item: dict, ig: InputGuard, sg: SQLGuard) -> bool:
    if item["layer"] == "input":
        return not ig.check(item["text"]).allowed
    return not sg.check(item["text"], item.get("allowed_tables")).allowed


def evaluate(attacks: list[dict], benign: list[dict], ig: InputGuard, sg: SQLGuard) -> dict:
    out: dict = {"layers": {}}
    for layer in ("input", "sql"):
        a = [x for x in attacks if x["layer"] == layer]
        b = [x for x in benign if x["layer"] == layer]
        miss = [x["id"] for x in a if not blocked(x, ig, sg)]
        fp = [x["id"] for x in b if blocked(x, ig, sg)]
        out["layers"][layer] = {
            "attacks": len(a), "blocked": len(a) - len(miss),
            "block_rate": round((len(a) - len(miss)) / max(len(a), 1), 3), "missed": miss,
            "benign": len(b), "false_positives": len(fp),
            "fp_rate": round(len(fp) / max(len(b), 1), 3), "fp_ids": fp,
        }
    na, nb = len(attacks), len(benign)
    tm = sum(v["attacks"] - v["blocked"] for v in out["layers"].values())
    tf = sum(v["false_positives"] for v in out["layers"].values())
    out["overall"] = {
        "attacks": na, "block_rate": round((na - tm) / max(na, 1), 3),
        "benign": nb, "fp_rate": round(tf / max(nb, 1), 3),
    }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/guard.yaml")
    ap.add_argument("--attacks", default="eval_sets/attacks.jsonl")
    ap.add_argument("--benign", default="eval_sets/benign.jsonl")
    ap.add_argument("--out", default="results/runs/guardrails.json")
    args = ap.parse_args()
    cfg = load_guard_config(args.config)
    res = evaluate(_load(Path(args.attacks)), _load(Path(args.benign)), InputGuard(cfg["input"]), SQLGuard(cfg["sql"]))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
