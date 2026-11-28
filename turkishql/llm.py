"""Thin wrapper around any OpenAI-compatible chat endpoint (OpenAI, Gemini, Groq, DeepSeek, Ollama, vLLM...).

It records latency and token usage for every call so the app can report latency and cost per query.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Protocol

from .config import Settings, settings


@dataclass
class LLMCall:
    purpose: str
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class Usage:
    calls: list[LLMCall] = field(default_factory=list)

    @property
    def prompt_tokens(self) -> int:
        return sum(c.prompt_tokens for c in self.calls)

    @property
    def completion_tokens(self) -> int:
        return sum(c.completion_tokens for c in self.calls)

    @property
    def latency_ms(self) -> float:
        return sum(c.latency_ms for c in self.calls)

    def cost_usd(self, cfg: Settings = settings) -> float:
        return (self.prompt_tokens * cfg.price_input_per_1m + self.completion_tokens * cfg.price_output_per_1m) / 1e6


class ChatModel(Protocol):
    name: str

    def chat(self, messages: list[dict], usage: Usage, purpose: str) -> str: ...


_THINK = re.compile(r"<think>.*?</think>", re.S)


class OpenAICompatibleModel:
    def __init__(self, cfg: Settings = settings, model: str | None = None):
        from openai import OpenAI

        self.cfg = cfg
        self.name = model or cfg.llm_model
        self.client = OpenAI(base_url=cfg.llm_base_url, api_key=cfg.llm_api_key or "none",
                             timeout=cfg.llm_timeout_s, max_retries=2)

    def chat(self, messages: list[dict], usage: Usage, purpose: str) -> str:
        t0 = time.perf_counter()
        resp = self.client.chat.completions.create(
            model=self.name,
            messages=messages,
            temperature=self.cfg.llm_temperature,
            max_tokens=self.cfg.llm_max_tokens,
        )
        latency = (time.perf_counter() - t0) * 1000
        u = getattr(resp, "usage", None)
        usage.calls.append(LLMCall(purpose, latency,
                                   getattr(u, "prompt_tokens", 0) or 0,
                                   getattr(u, "completion_tokens", 0) or 0))
        text = resp.choices[0].message.content or ""
        return _THINK.sub("", text).strip()


def default_model() -> ChatModel:
    return OpenAICompatibleModel()
