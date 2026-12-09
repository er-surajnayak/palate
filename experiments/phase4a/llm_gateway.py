"""Gemini Flash structured-output & embedding gateway with disk caching and bounded retries."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Protocol, Type, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMCallResult:
    parsed: Any
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cache_hit: bool
    attempts: int


class LLMGateway(Protocol):
    model_name: str
    embedding_model: str

    def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        schema: Type[T],
        cache_namespace: str,
    ) -> LLMCallResult: ...

    def embed_texts(self, texts: list[str], *, cache_namespace: str) -> tuple[list[list[float]], float, bool]: ...


class GeminiGateway:
    """Free-tier-friendly Gemini gateway with SHA-256 disk caching and bounded retries."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-2.5-flash",
        embedding_model: str = "gemini-embedding-001",
        cache_dir: Path = Path(".cache/phase4a"),
        max_retries: int = 3,
        prompt_version: str = "v1",
    ) -> None:
        self.model_name = model_name
        self.embedding_model = embedding_model
        self.cache_dir = cache_dir
        self.max_retries = max(1, max_retries)
        self.prompt_version = prompt_version
        self._last_live_call_ts: float = 0.0
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._client = genai.Client(api_key=api_key)

    def _cache_path(self, namespace: str, payload: str) -> Path:
        digest = hashlib.sha256(f"{self.model_name}:{self.prompt_version}:{payload}".encode("utf-8")).hexdigest()
        return self.cache_dir / f"{namespace}_{digest}.json"

    def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        schema: Type[T],
        cache_namespace: str,
    ) -> LLMCallResult:
        cache_file = self._cache_path(cache_namespace, f"{system_instruction}\n---\n{prompt}\n---{schema.__name__}")
        if cache_file.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            return LLMCallResult(
                parsed=schema.model_validate(cached["parsed"]),
                input_tokens=cached.get("input_tokens", 0),
                output_tokens=cached.get("output_tokens", 0),
                latency_ms=cached.get("latency_ms", 0.0),
                cache_hit=True,
                attempts=0,
            )

        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            elapsed = time.perf_counter() - self._last_live_call_ts
            if self._last_live_call_ts > 0 and elapsed < 2.5:
                time.sleep(2.5 - elapsed)
            t0 = time.perf_counter()
            try:
                self._last_live_call_ts = t0
                resp = self._client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=0.1,
                    ),
                )
                latency_ms = (time.perf_counter() - t0) * 1000.0
                if resp.parsed is not None and isinstance(resp.parsed, schema):
                    parsed = resp.parsed
                elif resp.text:
                    parsed = schema.model_validate_json(resp.text)
                else:
                    raise ValueError("Gemini returned empty structured response.")

                usage = getattr(resp, "usage_metadata", None)
                in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)

                cache_file.write_text(
                    json.dumps(
                        {
                            "parsed": parsed.model_dump(mode="json"),
                            "input_tokens": in_tok,
                            "output_tokens": out_tok,
                            "latency_ms": round(latency_ms, 2),
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                return LLMCallResult(
                    parsed=parsed,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    latency_ms=latency_ms,
                    cache_hit=False,
                    attempts=attempt,
                )
            except Exception as exc:
                last_err = exc
                msg = str(exc).lower()
                transient = any(k in msg for k in ("429", "rate", "quota", "503", "500", "unavailable", "timeout"))
                if not transient or attempt == self.max_retries:
                    raise
                time.sleep(min(2.0 ** attempt, 8.0))

        raise RuntimeError(f"Gemini call failed after {self.max_retries} attempts: {last_err}")

    def embed_texts(self, texts: list[str], *, cache_namespace: str) -> tuple[list[list[float]], float, bool]:
        """Batch-embed texts with per-chunk disk caching and 429 quota pacing."""
        key_payload = json.dumps({"model": self.embedding_model, "texts": texts}, ensure_ascii=False)
        cache_file = self._cache_path(f"emb_{cache_namespace}", key_payload)
        if cache_file.exists():
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            return data["vectors"], float(data.get("latency_ms", 0.0)), True

        t0 = time.perf_counter()
        vectors: list[list[float]] = []
        chunk_size = 80
        for start in range(0, len(texts), chunk_size):
            batch = texts[start : start + chunk_size]
            chunk_cache = self._cache_path(
                f"emb_chunk_{cache_namespace}",
                json.dumps({"model": self.embedding_model, "batch": batch}, ensure_ascii=False),
            )
            if chunk_cache.exists():
                vectors.extend(json.loads(chunk_cache.read_text(encoding="utf-8"))["vectors"])
                continue

            for attempt in range(1, 5):
                try:
                    resp = self._client.models.embed_content(
                        model=self.embedding_model,
                        contents=batch,
                    )
                    batch_vecs = [list(emb.values or []) for emb in (resp.embeddings or [])]
                    chunk_cache.write_text(json.dumps({"vectors": batch_vecs}), encoding="utf-8")
                    vectors.extend(batch_vecs)
                    break
                except Exception as exc:
                    msg = str(exc).lower()
                    if ("429" in msg or "quota" in msg or "resource_exhausted" in msg) and attempt < 4:
                        time.sleep(62.0)
                        continue
                    raise

        latency_ms = (time.perf_counter() - t0) * 1000.0
        cache_file.write_text(
            json.dumps({"vectors": vectors, "latency_ms": round(latency_ms, 2)}),
            encoding="utf-8",
        )
        return vectors, latency_ms, False
