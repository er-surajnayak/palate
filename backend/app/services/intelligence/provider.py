"""Provider abstraction and resilient Gemini Flash implementation for conversational AI."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
import json
from pathlib import Path
import time
from typing import Any, Protocol, Type, TypeVar

from google import genai
from google.genai import errors, types
import httpx
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class ProviderUnavailableError(RuntimeError):
    """Raised when the AI provider is unconfigured, timed out, or exhausted retries."""


@dataclass
class ProviderCallResult:
    parsed: Any
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cache_hit: bool
    attempts: int


class IntelligenceProvider(Protocol):
    model_name: str
    embedding_model: str

    def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        schema: Type[T],
        cache_namespace: str,
        max_output_tokens: int = 1024,
    ) -> ProviderCallResult: ...

    def embed_texts(self, texts: list[str]) -> tuple[list[list[float]], float]: ...


class GeminiIntelligenceProvider:
    """Production Gemini provider with bounded retries, disk cache, and quota/error handling."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-2.5-flash",
        embedding_model: str = "gemini-embedding-001",
        cache_dir: Path = Path(".cache/intelligence"),
        max_retries: int = 2,
        prompt_version: str = "4b-v1",
    ) -> None:
        if not api_key:
            raise ProviderUnavailableError("GEMINI_API_KEY is not configured.")
        self.model_name = model_name
        self.embedding_model = embedding_model
        self.cache_dir = cache_dir
        self.max_retries = max(1, min(2, max_retries))
        self.prompt_version = prompt_version
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=4500, retry_options=types.HttpRetryOptions(attempts=1)
        ))

    def _cache_file(self, namespace: str, key_text: str) -> Path:
        digest = hashlib.sha256(f"{self.model_name}:{self.prompt_version}:{key_text}".encode("utf-8")).hexdigest()
        return self.cache_dir / f"{namespace}_{digest}.json"

    def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        schema: Type[T],
        cache_namespace: str,
        max_output_tokens: int = 1024,
    ) -> ProviderCallResult:
        # Conversation outputs can contain private customer preferences and
        # messages. Never read or write the disk cache for these namespaces.
        private_turn = cache_namespace == "4b_intent" or cache_namespace.startswith("4b_waiter_")
        cfile = self._cache_file(cache_namespace, f"{system_instruction}\n---\n{prompt}\n---{schema.__name__}")
        if not private_turn and cfile.exists():
            cached = json.loads(cfile.read_text(encoding="utf-8"))
            return ProviderCallResult(
                parsed=schema.model_validate(cached["parsed"]),
                input_tokens=cached.get("input_tokens", 0),
                output_tokens=cached.get("output_tokens", 0),
                latency_ms=cached.get("latency_ms", 0.0),
                cache_hit=True,
                attempts=0,
            )

        for attempt in range(1, self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = self._client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=0.1,
                        max_output_tokens=max_output_tokens,
                    ),
                )
                latency_ms = (time.perf_counter() - t0) * 1000.0
                if resp.parsed is not None and isinstance(resp.parsed, schema):
                    parsed = resp.parsed
                elif resp.text:
                    parsed = schema.model_validate_json(resp.text)
                else:
                    raise ProviderUnavailableError("Empty structured response from Gemini.")

                usage = getattr(resp, "usage_metadata", None)
                in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
                if not private_turn:
                    cfile.write_text(
                        json.dumps(
                            {
                                "parsed": parsed.model_dump(mode="json"),
                                "input_tokens": in_tok,
                                "output_tokens": out_tok,
                                "latency_ms": round(latency_ms, 2),
                            }
                        ),
                        encoding="utf-8",
                    )
                return ProviderCallResult(
                    parsed=parsed,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    latency_ms=latency_ms,
                    cache_hit=False,
                    attempts=attempt,
                )
            except Exception as exc:
                status = exc.code if isinstance(exc, errors.APIError) else None
                logging.getLogger(__name__).warning(
                    "provider failure attempt=%d elapsed_ms=%.2f upstream_status=%s exception_type=%s cause_type=%s",
                    attempt, (time.perf_counter() - t0) * 1000, status, type(exc).__name__,
                    type(exc.__cause__).__name__ if exc.__cause__ else None,
                )
                if status not in {500, 503} or attempt == self.max_retries:
                    raise ProviderUnavailableError("AI provider temporarily unavailable") from exc
                time.sleep(0.2)

        raise ProviderUnavailableError("AI provider temporarily unavailable")

    def embed_texts(self, texts: list[str]) -> tuple[list[list[float]], float]:
        if not texts:
            return [], 0.0
        t0 = time.perf_counter()
        vectors: list[list[float]] = []
        try:
            for start in range(0, len(texts), 50):
                batch = texts[start : start + 50]
                resp = self._client.models.embed_content(model=self.embedding_model, contents=batch)
                for emb in resp.embeddings or []:
                    vectors.append(list(emb.values or []))
        except Exception as exc:
            raise ProviderUnavailableError("Embedding provider unavailable") from exc
        elapsed = (time.perf_counter() - t0) * 1000.0
        logging.getLogger(__name__).info("embedding count=%d latency_ms=%.2f", len(vectors), elapsed)
        return vectors, elapsed


class GroqIntelligenceProvider:
    """Lightweight Groq OpenAI-compatible provider for structured conversational AI."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "openai/gpt-oss-20b",
        max_retries: int = 2,
        gemini_api_key: str = "",
        embedding_model: str = "gemini-embedding-001",
    ) -> None:
        if not api_key:
            raise ProviderUnavailableError("GROQ_API_KEY is not configured.")
        self.api_key = api_key
        self.model_name = model_name
        self.embedding_model = embedding_model if gemini_api_key else "none"
        self.max_retries = max(1, min(2, max_retries))
        self._embed_client = (
            genai.Client(
                api_key=gemini_api_key,
                http_options=types.HttpOptions(timeout=4500, retry_options=types.HttpRetryOptions(attempts=1)),
            )
            if gemini_api_key
            else None
        )

    def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        schema: Type[T],
        cache_namespace: str,
        max_output_tokens: int = 1024,
    ) -> ProviderCallResult:
        del cache_namespace
        schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
        sys_msg = (
            f"{system_instruction}\n\n"
            "Return ONLY valid JSON matching this JSON Schema (no markdown fences):\n"
            f"{schema_json}"
        )
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.1,
            "max_tokens": max_output_tokens,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = httpx.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=12.0,
                )
                if resp.status_code in {429, 502, 503, 504}:
                    logging.getLogger(__name__).warning("Groq transient HTTP %s (attempt %d)", resp.status_code, attempt)
                    last_exc = ProviderUnavailableError(f"Groq HTTP {resp.status_code}")
                    if attempt < self.max_retries:
                        time.sleep(0.35 * attempt)
                        continue
                    break
                if resp.status_code >= 400:
                    logging.getLogger(__name__).warning("Groq HTTP %s", resp.status_code)
                    raise ProviderUnavailableError(f"Groq HTTP {resp.status_code}")
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                parsed = schema.model_validate_json(content)
                usage = data.get("usage") or {}
                return ProviderCallResult(
                    parsed=parsed,
                    input_tokens=int(usage.get("prompt_tokens") or 0),
                    output_tokens=int(usage.get("completion_tokens") or 0),
                    latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                    cache_hit=False,
                    attempts=attempt,
                )
            except ProviderUnavailableError:
                raise
            except Exception as exc:
                logging.getLogger(__name__).warning("Groq exception %s (attempt %d)", type(exc).__name__, attempt)
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.35 * attempt)
        raise ProviderUnavailableError(
            f"Groq provider unavailable: {type(last_exc).__name__ if last_exc else 'unknown'}"
        )

    def embed_texts(self, texts: list[str]) -> tuple[list[list[float]], float]:
        if self._embed_client is None:
            raise ProviderUnavailableError("Groq does not support embeddings; lexical retrieval active.")
        if not texts:
            return [], 0.0
        t0 = time.perf_counter()
        vectors: list[list[float]] = []
        try:
            for start in range(0, len(texts), 50):
                batch = texts[start : start + 50]
                resp = self._embed_client.models.embed_content(model=self.embedding_model, contents=batch)
                for emb in resp.embeddings or []:
                    vectors.append(list(emb.values or []))
        except Exception as exc:
            raise ProviderUnavailableError("Embedding provider unavailable") from exc
        return vectors, (time.perf_counter() - t0) * 1000.0


def resolve_intelligence_provider(request: Any) -> IntelligenceProvider | None:
    """Resolve the shared configured Gemini/Groq provider from FastAPI app state (zero duplicate keys)."""
    injected = getattr(request.app.state, "intelligence_provider", None)
    if injected is not None:
        return injected
    cfg = request.app.state.settings
    try:
        if cfg.gemini_api_key:
            provider: IntelligenceProvider = GeminiIntelligenceProvider(
                api_key=cfg.gemini_api_key,
                model_name=cfg.gemini_model,
                cache_dir=cfg.palate_cache_dir / "intelligence",
                max_retries=min(cfg.palate_max_retries, 3),
            )
        else:
            provider = GroqIntelligenceProvider(
                api_key=cfg.groq_api_key,
                model_name=cfg.groq_model_name,
                max_retries=min(cfg.palate_max_retries, 3),
                gemini_api_key=cfg.gemini_api_key,
            )
        request.app.state.intelligence_provider = provider
        return provider
    except ProviderUnavailableError:
        return None
