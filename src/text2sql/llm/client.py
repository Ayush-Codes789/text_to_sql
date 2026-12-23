"""LLM backends behind one interface.

openai : any OpenAI-compatible server (vLLM, Ollama, llama.cpp server) via LangChain ChatOpenAI
gemini : Gemini API via LangChain (closed-source quality/cost baseline)
hf     : local Hugging Face Transformers model (also the 'plain Transformers' serving baseline)
"""
from __future__ import annotations

import time

from text2sql.config import Settings
from text2sql.llm.base import Generator, GenResult


class LangChainGenerator:
    """Wraps any LangChain chat model."""

    def __init__(self, chat_model):
        self.model = chat_model

    def generate(self, messages: list[dict]) -> GenResult:
        t0 = time.perf_counter()
        out = self.model.invoke(messages)
        dt = time.perf_counter() - t0
        content = out.content
        if not isinstance(content, str):  # list of content parts
            content = "".join(p if isinstance(p, str) else p.get("text", "") for p in content)
        usage = getattr(out, "usage_metadata", None) or {}
        return GenResult(content, dt, usage.get("input_tokens"), usage.get("output_tokens"))


def make_generator(
    backend: str,
    settings: Settings,
    model: str | None = None,
    load_in_4bit: bool | None = None,
) -> Generator:
    if backend == "openai":
        from langchain_openai import ChatOpenAI

        chat = ChatOpenAI(
            model=model or settings.llm_model,
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            temperature=0,
            max_tokens=settings.max_new_tokens,
            timeout=120,
            max_retries=1,
        )
        return LangChainGenerator(chat)
    if backend == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        chat = ChatGoogleGenerativeAI(
            model=model or settings.gemini_model,
            google_api_key=settings.google_api_key or None,
            temperature=0,
            max_output_tokens=settings.max_new_tokens,
        )
        return LangChainGenerator(chat)
    if backend == "hf":
        from text2sql.llm.hf_local import HFGenerator

        path = model or settings.hf_model_path
        if not path:
            raise ValueError("backend=hf needs --model or T2S_HF_MODEL_PATH")
        use_4bit = settings.hf_load_in_4bit if load_in_4bit is None else load_in_4bit
        return HFGenerator(path, settings.max_new_tokens, load_in_4bit=use_4bit)
    raise ValueError(f"unknown backend: {backend}")
