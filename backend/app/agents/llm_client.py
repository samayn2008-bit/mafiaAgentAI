"""Model access layer (Person 1). All provider-specific code lives here.

`LLMClient.generate` returns raw text; callers parse it with `extract_json` and
validate it. Providers:
  - `MockLLMClient`: offline and deterministic, obeys the strategic directive (tests, demos, CI).
  - `AnthropicClient`: hosted model via the `anthropic` SDK (imported lazily, so it is optional).
  - `GeminiClient`: Google Gemini via the `google-genai` SDK (imported lazily, so it is optional).
Configured from the variables documented in backend/.env.example:
MODEL_PROVIDER ("mock" | "anthropic" | "gemini"; empty = mock), MODEL_API_KEY, MODEL_NAME.
Usage (calls, tokens, latency, failures) is tracked on `client.usage`.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol

DEFAULT_MODEL = "claude-haiku-5-5"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"  # override with MODEL_NAME


class LLMError(RuntimeError):
    """Any model failure: transport, timeout, empty or unparsable output."""


@dataclass
class LLMUsage:
    calls: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_latency_s: float = 0.0

    @property
    def avg_latency_s(self) -> float:
        return self.total_latency_s / self.calls if self.calls else 0.0


class LLMClient(Protocol):
    usage: LLMUsage

    async def generate(self, system: str, user: str, *, context: dict[str, Any] | None = None) -> str: ...


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> dict[str, Any]:
    """First JSON object in `text`, tolerating code fences and surrounding chatter."""
    if not text or not text.strip():
        raise LLMError("empty model response")
    candidates = [text.strip()]
    m = _FENCE.search(text)
    if m:
        candidates.insert(0, m.group(1).strip())
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for c in candidates:
        try:
            data = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    raise LLMError(f"no valid JSON object in response: {text[:120]!r}")


class MockLLMClient:
    """Deterministic stand-in. `context` carries the directive, persona and target name."""

    def __init__(self, fail_every: int = 0):
        self.usage = LLMUsage()
        self.fail_every = fail_every  # >0: every Nth call returns unparsable text (robustness tests)

    async def generate(self, system: str, user: str, *, context: dict[str, Any] | None = None) -> str:
        from app.agents.templates import render_message
        self.usage.calls += 1
        if self.fail_every and self.usage.calls % self.fail_every == 0:
            self.usage.failures += 1
            return "I cannot answer in JSON right now."
        ctx = context or {}
        d = ctx["directive"]
        rng = random.Random(f"{ctx.get('seed', 0)}|{d['kind']}|{d['target_id']}")
        msg = render_message(d["kind"], ctx["personality"], ctx.get("target_name"), d["max_words"], rng,
                             d.get("extra", {}).get("contradiction"))
        return json.dumps({"message": msg, "emotion": d["emotion"], "belief_updates": [],
                           "intent_summary": f"[mock] {d['reason']}"})


class AnthropicClient:
    def __init__(self, model: str | None = None, api_key: str | None = None, timeout: float = 30.0,
                 retries: int = 2, max_tokens: int = 400):
        try:
            import anthropic
        except ImportError as exc:
            raise LLMError("The 'anthropic' package is required for MODEL_PROVIDER=anthropic (pip install anthropic)") from exc
        key = api_key or os.getenv("MODEL_API_KEY")
        if not key:
            raise LLMError("MODEL_API_KEY is not set")
        self.model = model or os.getenv("MODEL_NAME") or DEFAULT_MODEL
        self.timeout, self.retries, self.max_tokens = timeout, retries, max_tokens
        self._client = anthropic.AsyncAnthropic(api_key=key, max_retries=0)
        self.usage = LLMUsage()

    async def generate(self, system: str, user: str, *, context: dict[str, Any] | None = None) -> str:
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            t0 = time.monotonic()
            self.usage.calls += 1
            try:
                resp = await asyncio.wait_for(self._client.messages.create(
                    model=self.model, max_tokens=self.max_tokens, system=system,
                    messages=[{"role": "user", "content": user}]), timeout=self.timeout)
                self.usage.total_latency_s += time.monotonic() - t0
                self.usage.input_tokens += getattr(resp.usage, "input_tokens", 0)
                self.usage.output_tokens += getattr(resp.usage, "output_tokens", 0)
                return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            except Exception as exc:  # transport / rate limit / timeout; CancelledError is not an Exception
                self.usage.failures += 1
                self.usage.total_latency_s += time.monotonic() - t0
                last = exc
                if attempt < self.retries:
                    await asyncio.sleep(min(0.5 * 2 ** attempt, 4.0))
        raise LLMError(f"model call failed after {self.retries + 1} attempts: {last!r}")


class GeminiClient:
    """Google Gemini via the `google-genai` SDK (imported lazily, so it is optional)."""

    def __init__(self, model: str | None = None, api_key: str | None = None, timeout: float = 30.0,
                 retries: int = 2, max_tokens: int = 400):
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMError("The 'google-genai' package is required for MODEL_PROVIDER=gemini (pip install google-genai)") from exc
        key = api_key or os.getenv("MODEL_API_KEY")
        if not key:
            raise LLMError("MODEL_API_KEY is not set")
        self.model = model or os.getenv("MODEL_NAME") or DEFAULT_GEMINI_MODEL
        self.timeout, self.retries, self.max_tokens = timeout, retries, max_tokens
        self._types = types
        # Disable SDK retries so every network attempt is counted by our limiter.
        self._client = genai.Client(api_key=key, http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(attempts=1)))
        self.usage = LLMUsage()

    async def generate(self, system: str, user: str, *, context: dict[str, Any] | None = None) -> str:
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            from app.services.gemini_rate_limit import acquire
            await acquire()
            t0 = time.monotonic()
            self.usage.calls += 1
            try:
                cfg = self._types.GenerateContentConfig(system_instruction=system, max_output_tokens=self.max_tokens)
                resp = await asyncio.wait_for(
                    self._client.aio.models.generate_content(model=self.model, contents=user, config=cfg),
                    timeout=self.timeout)
                self.usage.total_latency_s += time.monotonic() - t0
                meta = getattr(resp, "usage_metadata", None)
                self.usage.input_tokens += getattr(meta, "prompt_token_count", 0) or 0
                self.usage.output_tokens += getattr(meta, "candidates_token_count", 0) or 0
                return resp.text or ""
            except Exception as exc:  # transport / rate limit / timeout
                self.usage.failures += 1
                self.usage.total_latency_s += time.monotonic() - t0
                last = exc
                if attempt < self.retries:
                    await asyncio.sleep(min(0.5 * 2 ** attempt, 4.0))
        raise LLMError(f"model call failed after {self.retries + 1} attempts: {last!r}")


def make_llm_client(provider: str | None = None) -> LLMClient:
    provider = (provider if provider is not None else os.getenv("MODEL_PROVIDER", "")).strip().lower() or "mock"
    if provider == "mock":
        return MockLLMClient()
    if provider == "anthropic":
        return AnthropicClient()
    if provider == "gemini":
        return GeminiClient()
    raise ValueError(f"unknown MODEL_PROVIDER {provider!r} (expected 'mock', 'anthropic' or 'gemini')")
