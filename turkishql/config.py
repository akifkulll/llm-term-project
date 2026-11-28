"""Central configuration. Every value can be overridden with an environment variable (or .env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # --- LLM (any OpenAI-compatible endpoint: OpenAI, Gemini, Groq, DeepSeek, Ollama, vLLM ...) ---
    llm_base_url: str = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
    llm_api_key: str = os.getenv("LLM_API_KEY", "ollama")
    llm_model: str = os.getenv("LLM_MODEL", "qwen2.5-coder:7b")
    llm_temperature: float = _float("LLM_TEMPERATURE", 0.0)
    llm_max_tokens: int = _int("LLM_MAX_TOKENS", 800)
    llm_timeout_s: float = _float("LLM_TIMEOUT_S", 120.0)
    # USD per 1M tokens, used only to estimate cost per query (set them for your provider)
    price_input_per_1m: float = _float("LLM_PRICE_INPUT_PER_1M", 0.0)
    price_output_per_1m: float = _float("LLM_PRICE_OUTPUT_PER_1M", 0.0)

    # --- Database ---
    db_path: Path = Path(os.getenv("TURKISHQL_DB_PATH", str(ROOT_DIR / "data" / "turkishql.db")))
    # The demo data ends on this date. "Bugün", "geçen ay" ... are interpreted relative to it,
    # which keeps the evaluation deterministic.
    reference_date: str = os.getenv("TURKISHQL_REFERENCE_DATE", "2026-11-30")

    # --- Pipeline ---
    max_correction_attempts: int = _int("TURKISHQL_MAX_CORRECTIONS", 2)
    max_rows: int = _int("TURKISHQL_MAX_ROWS", 1000)
    query_timeout_ms: int = _int("TURKISHQL_QUERY_TIMEOUT_MS", 5000)
    few_shot_k: int = _int("TURKISHQL_FEW_SHOT_K", 4)


settings = Settings()
