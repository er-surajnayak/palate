"""Probe Gemini with synthetic prompts and report only sanitized diagnostics."""

import json
import re

from google.genai import errors, types
from importlib.metadata import version
from pydantic import BaseModel

from backend.app.core.config import get_settings
from backend.app.services.intelligence.provider import GeminiIntelligenceProvider
from backend.app.services.intelligence.schemas import ExtractedTurnIntent, LLMRecommendationDraft
from backend.app.services.intelligence.service import INTENT_SYSTEM_PROMPT, WAITER_SYSTEM_PROMPT


class SimpleReply(BaseModel):
    answer: str


def safe_error(exc: errors.APIError) -> dict:
    body = exc.details if isinstance(exc.details, dict) else {}
    error = body.get("error", body)
    reasons, fields = set(), set()
    for detail in error.get("details", []):
        reason = detail.get("reason", "")
        if re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", reason):
            reasons.add(reason)
        for violation in detail.get("fieldViolations", []):
            field = violation.get("field", "")
            if re.fullmatch(r"(?:generation[_cC]onfig|model|contents|system[_iI]nstruction)[.\w\[\]]{0,160}", field):
                fields.add(field)
    message = (exc.message or "").lower()
    markers = (
        "unknown name", "unknown field", "not supported", "too many states",
        "maximum", "schema", "default", "additionalproperties", "maxlength",
        "max_output_tokens", "temperature", "api key", "model", "invalid argument",
    )
    return {
        "http_status": exc.code,
        "status": exc.status if re.fullmatch(r"[A-Z_]{1,50}", exc.status or "") else None,
        "reasons": sorted(reasons),
        "fields": sorted(fields),
        "message_markers": [marker for marker in markers if marker in message],
    }


def main() -> int:
    settings = get_settings()
    print(json.dumps({"model": settings.gemini_model, "key_configured": bool(settings.gemini_api_key),
                     "sdk_version": version("google-genai")}))
    if not settings.gemini_api_key:
        return 2
    try:
        provider = GeminiIntelligenceProvider(
            api_key=settings.gemini_api_key, model_name=settings.gemini_model, max_retries=1,
        )
    except ImportError as exc:
        print(json.dumps({"case": "client_initialization", "exception_type": type(exc).__name__,
                          "missing_socks_transport": "socksio" in str(exc)}))
        return 2
    cases = (
        ("plain", None, None, 512, "Reply with the word OK."),
        ("simple_json", SimpleReply, "Return the requested JSON.", 512, "Set answer to OK."),
        ("intent", ExtractedTurnIntent, INTENT_SYSTEM_PROMPT, 512,
         '<customer_query>Suggest a snack under ₹100.</customer_query>'),
        ("recommendation", LLMRecommendationDraft, WAITER_SYSTEM_PROMPT, 1024,
         '<menu_data>[{"item_id":"toast","name":"Toast","base_price":"45"}]</menu_data>\n'
         '<customer_query>Recommend a snack.</customer_query>'),
    )
    failed = False
    for name, schema, system_prompt, tokens, prompt in cases:
        try:
            if schema is None:
                response = provider._client.models.generate_content(
                    model=provider.model_name, contents=prompt,
                    config=types.GenerateContentConfig(max_output_tokens=tokens),
                )
                if not response.text:
                    raise ValueError("Empty response")
            else:
                provider.generate_structured(
                    system_instruction=system_prompt, prompt=prompt, schema=schema,
                    cache_namespace="4b_intent" if name != "recommendation" else "4b_waiter_probe",
                    max_output_tokens=tokens,
                )
            print(json.dumps({"case": name, "result": "passed"}))
        except Exception as exc:
            failed = True
            cause = exc.__cause__ or exc
            summary = safe_error(cause) if isinstance(cause, errors.APIError) else {
                "exception_type": type(cause).__name__,
            }
            print(json.dumps({"case": name, **summary}))
            if not isinstance(cause, errors.APIError) or cause.code in {401, 403, 429}:
                break
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
