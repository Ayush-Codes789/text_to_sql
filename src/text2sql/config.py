"""Central settings. Every value can be overridden with a T2S_* environment variable."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="T2S_", extra="ignore")

    # data
    spider_dir: Path = Path("data/spider")

    # retrieval
    store: str = "pgvector"  # pgvector | chroma | memory
    pg_dsn: str = "postgresql://t2s:t2s@localhost:5432/t2s"
    chroma_dir: Path = Path("data/chroma")
    embed_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embed_dim: int = 384
    top_k_tables: int = 5
    search_pool: int = 20

    # LLM backend
    backend: str = "openai"  # openai | gemini | hf
    llm_base_url: str = "http://localhost:8000/v1"
    llm_model: str = "text2sql"
    llm_api_key: str = "EMPTY"
    gemini_model: str = "gemini-2.5-flash"
    google_api_key: str = ""
    hf_model_path: str = ""
    hf_load_in_4bit: bool = False
    max_new_tokens: int = 256

    # execution
    row_cap: int = 100
    timeout_s: float = 10.0
    max_attempts: int = 2  # 1 generation + 1 self-correction

    # optional Neo4j schema graph
    use_neo4j: bool = False
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "t2s-password"

    guard_config: Path = Path("configs/guard.yaml")


@lru_cache
def get_settings() -> Settings:
    return Settings()
