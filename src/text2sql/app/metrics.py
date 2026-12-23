"""Read-only helpers to serve measured benchmark results and eval predictions to the UI."""
from __future__ import annotations

import collections
import json
from pathlib import Path
from typing import Any


def default_runs_dir() -> Path:
    cwd_runs = Path("results/runs")
    if cwd_runs.exists():
        return cwd_runs
    repo_runs = Path(__file__).resolve().parents[3] / "results" / "runs"
    return repo_runs


def _classify_error(error: str | None) -> str:
    if not error:
        return "wrong_rows"
    low = error.lower()
    if "only execute one statement" in low:
        return "multiple_statements"
    if "no such column" in low:
        return "no_such_column"
    if "no such table" in low:
        return "no_such_table"
    if "no such function" in low:
        return "no_such_function"
    if "ambiguous column" in low:
        return "ambiguous_column"
    if "syntax error" in low:
        return "syntax_error"
    return "other_error"


def list_eval_runs(runs_dir: Path | None = None) -> list[str]:
    root = runs_dir or default_runs_dir()
    if not root.exists():
        return []
    runs: list[str] = []
    for p in sorted(root.glob("eval_*.predictions.jsonl")):
        stem = p.name.removeprefix("eval_").removesuffix(".predictions.jsonl")
        if stem:
            runs.append(stem)
    return runs


def _summarize_errors(path: Path) -> dict[str, int]:
    counts: collections.Counter[str] = collections.Counter()
    if not path.exists():
        return {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("correct"):
            counts["correct"] += 1
        else:
            counts[_classify_error(row.get("error"))] += 1
    return dict(counts)


def load_metrics(runs_dir: Path | None = None) -> dict[str, Any]:
    root = runs_dir or default_runs_dir()
    if not root.exists():
        return {"eval_runs": [], "guardrails": None, "retrieval": [], "serving": []}

    quant_map: dict[str, dict[str, Any]] = {}
    qpath = root / "quant.json"
    if qpath.exists():
        for entry in json.loads(qpath.read_text(encoding="utf-8")):
            quant_map[entry["run_name"]] = entry

    eval_runs: list[dict[str, Any]] = []
    for p in sorted(root.glob("eval_*.json")):
        if p.name.endswith(".predictions.jsonl"):
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        name = d["run_name"]
        pred_path = root / f"eval_{name}.predictions.jsonl"
        qinfo = quant_map.get(name, {})
        eval_runs.append({
            **d,
            "format": qinfo.get("format"),
            "size_gb": qinfo.get("size_gb"),
            "breakdown": _summarize_errors(pred_path),
            "has_predictions": pred_path.exists(),
        })

    guardrails = None
    gpath = root / "guardrails.json"
    if gpath.exists():
        guardrails = json.loads(gpath.read_text(encoding="utf-8"))

    retrieval: list[dict[str, Any]] = []
    rpath = root / "retrieval.json"
    if rpath.exists():
        retrieval = json.loads(rpath.read_text(encoding="utf-8"))

    serving: list[dict[str, Any]] = []
    for p in sorted(root.glob("serving_*.json")):
        serving.append(json.loads(p.read_text(encoding="utf-8")))

    return {
        "eval_runs": eval_runs,
        "guardrails": guardrails,
        "retrieval": retrieval,
        "serving": serving,
    }


def load_examples(
    run_name: str | None = None,
    status: str = "all",
    query: str = "",
    limit: int = 200,
    runs_dir: Path | None = None,
) -> dict[str, Any]:
    root = runs_dir or default_runs_dir()
    available = list_eval_runs(root)
    if not available:
        return {"runs": [], "run": None, "total": 0, "items": []}

    # Strict allowlist lookup to prevent path traversal.
    selected = run_name if run_name in available else (
        "qlora-gguf-q4km" if "qlora-gguf-q4km" in available else available[0]
    )
    pred_path = root / f"eval_{selected}.predictions.jsonl"
    q_low = query.strip().lower()
    items: list[dict[str, Any]] = []

    for idx, line in enumerate(pred_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        r = json.loads(line)
        is_correct = bool(r.get("correct"))
        err = r.get("error")
        row_status = "correct" if is_correct else ("sql_error" if err else "wrong_rows")

        if status != "all" and row_status != status:
            continue
        if q_low:
            hay = " ".join([
                str(r.get("question") or ""),
                str(r.get("gold") or ""),
                str(r.get("pred") or ""),
                str(err or ""),
            ]).lower()
            if q_low not in hay:
                continue

        items.append({
            "id": idx,
            "question": r.get("question", ""),
            "gold": r.get("gold", ""),
            "pred": r.get("pred", ""),
            "correct": is_correct,
            "status": row_status,
            "error": err,
            "error_type": None if is_correct else _classify_error(err),
            "latency_s": round(float(r["latency_s"]), 3) if r.get("latency_s") is not None else None,
            "prompt_tokens": r.get("pt"),
            "completion_tokens": r.get("ct"),
        })

    total = len(items)
    clamped = max(1, min(limit, 1000))
    return {"runs": available, "run": selected, "total": total, "items": items[:clamped]}
