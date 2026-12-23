"""Turn results/runs/*.json into the markdown tables and chart used in the README.

  python scripts/make_tables.py
Writes results/{accuracy,serving,retrieval,guardrails}.md and docs/accuracy.png.
"""
from __future__ import annotations

import json
from pathlib import Path

RUNS = Path("results/runs")
OUT = Path("results")


def md(headers: list[str], rows: list[list]) -> str:
    def cell(v):
        return "-" if v is None else str(v)

    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows]
    return "\n".join(lines) + "\n"


def load(pattern: str) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(RUNS.glob(pattern)) if not p.name.endswith(".predictions.jsonl")]


def accuracy() -> list[dict]:
    runs = load("eval_*.json")
    quant = {}
    qpath = RUNS / "quant.json"
    if qpath.exists():
        quant = {q["run_name"]: q for q in json.loads(qpath.read_text())}
    rows = [[r["run_name"], r["backend"], r["mode"], r["n"], r["exec_accuracy"],
             quant.get(r["run_name"], {}).get("size_gb"), r["latency_p50_s"], r["avg_completion_tokens"]] for r in runs]
    if rows:
        (OUT / "accuracy.md").write_text(
            md(["run", "backend", "mode", "n", "exec accuracy", "size (GB)", "p50 latency (s)", "avg out tokens"], rows))
    return runs


def serving() -> None:
    rows = []
    for r in load("serving_*.json"):
        for lv in r["levels"]:
            rows.append([r["run_name"], lv["concurrency"], lv["throughput_tok_s"], lv["req_per_s"], lv["p50_s"], lv["p95_s"]])
    if rows:
        (OUT / "serving.md").write_text(md(["run", "concurrency", "tok/s", "req/s", "p50 (s)", "p95 (s)"], rows))


def retrieval() -> None:
    p = RUNS / "retrieval.json"
    if p.exists():
        rows = [[r["store"], r["k"], r["graph"], r["db_accuracy"], r["table_recall"], r["p50_ms"], r["p95_ms"]]
                for r in json.loads(p.read_text())]
        (OUT / "retrieval.md").write_text(md(["store", "k", "FK expansion", "db acc", "table recall", "p50 (ms)", "p95 (ms)"], rows))


def guardrails() -> None:
    p = RUNS / "guardrails.json"
    if not p.exists():
        return
    d = json.loads(p.read_text())
    rows = [[layer, v["attacks"], v["block_rate"], v["benign"], v["fp_rate"], ", ".join(v["missed"]) or "-"]
            for layer, v in d["layers"].items()]
    o = d["overall"]
    rows.append(["overall", o["attacks"], o["block_rate"], o["benign"], o["fp_rate"], "-"])
    (OUT / "guardrails.md").write_text(md(["layer", "attacks", "block rate", "benign", "false-positive rate", "missed ids"], rows))


def chart(runs: list[dict]) -> None:
    if not runs:
        return
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 3.5))
    names = [r["run_name"] for r in runs]
    vals = [r["exec_accuracy"] * 100 for r in runs]
    ax.bar(names, vals, color="#4c72b0")
    for i, v in enumerate(vals):
        ax.text(i, v + 0.5, f"{v:.1f}", ha="center", fontsize=9)
    ax.set_ylabel("Execution accuracy (%)")
    ax.set_title("Spider dev: execution accuracy by run")
    plt.setp(ax.get_xticklabels(), rotation=25, ha="right")
    fig.tight_layout()
    Path("docs").mkdir(exist_ok=True)
    fig.savefig("docs/accuracy.png", dpi=150)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    runs = accuracy()
    serving()
    retrieval()
    guardrails()
    chart(runs)
    print("tables written to results/")
