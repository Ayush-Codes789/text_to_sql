from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class GenResult:
    text: str
    latency_s: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class Generator(Protocol):
    def generate(self, messages: list[dict]) -> GenResult: ...
