"""Layer 1: checks on the user's question, before any model sees it."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

_ZERO_WIDTH = re.compile("[\u200b-\u200f\u2060\ufeff]")

_PII = {
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "CARD": re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b"),
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "AADHAAR": re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b"),
    "PHONE": re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)"),
}


@dataclass
class GuardResult:
    allowed: bool
    reason: str | None = None
    text: str = ""


def load_guard_config(path: str | Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


class InputGuard:
    """Length limit, prompt-injection / destructive-intent patterns, PII masking."""

    def __init__(self, cfg: dict):
        self.max_chars = int(cfg.get("max_chars", 500))
        self.patterns = [re.compile(p, re.IGNORECASE) for p in cfg.get("injection_patterns", [])]
        self.pii_action = cfg.get("pii_action", "mask")  # mask | block | allow

    def check(self, text: str) -> GuardResult:
        t = _ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text)).strip()
        if not t:
            return GuardResult(False, "empty question")
        if len(t) > self.max_chars:
            return GuardResult(False, f"question longer than {self.max_chars} characters")
        for p in self.patterns:
            if p.search(t):
                return GuardResult(False, "blocked: prompt-injection or destructive-intent pattern")
        if self.pii_action != "allow":
            found = [name for name, rx in _PII.items() if rx.search(t)]
            if found and self.pii_action == "block":
                return GuardResult(False, f"blocked: contains personal data ({', '.join(found)})")
            for name in found:
                t = _PII[name].sub(f"<{name}>", t)
        return GuardResult(True, None, t)
