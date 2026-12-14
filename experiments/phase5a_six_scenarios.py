"""Run bounded live Phase 5A acceptance scenarios; keep detailed output private."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from fastapi.testclient import TestClient

from backend.app.api.main import create_app
from backend.app.core.config import get_settings
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.services.intelligence.provider import GeminiIntelligenceProvider, ProviderUnavailableError

PROMPTS = [
    "Suggest affordable snacks under ₹100",
    "We are 3 people, one is vegetarian",
    "Our total budget is ₹800",
    "I am not sure what to order, what do you recommend?",
    "Compare Veg Sandwich and Paneer Tikka Sandwich",
    "Replace the sandwich with something spicy and a drink",
]


class DiagnosticProvider(GeminiIntelligenceProvider):
    failures: list[str] = []

    def generate_structured(self, **kwargs):
        try:
            return super().generate_structured(**kwargs)
        except ProviderUnavailableError as exc:
            cause = exc.__cause__
            status = getattr(cause, "code", None)
            message = str(cause).lower()
            if status == 429:
                category = "quota_or_rate_limit"
            elif "empty structured response" in message:
                category = "empty_response"
            else:
                category = "provider_or_validation_error:" + type(cause).__name__ + f":status={status}"
            self.failures.append(category)
            raise


def main() -> None:
    cfg = get_settings()
    if not ("localhost" in cfg.database_url or "127.0.0.1" in cfg.database_url):
        raise RuntimeError("Evaluation requires a local database.")
    engine = create_db_engine(cfg)
    provider = DiagnosticProvider(api_key=cfg.gemini_api_key, model_name=cfg.gemini_model, max_retries=1)
    app = create_app(settings=cfg, session_factory=create_session_factory(engine), intelligence_provider=provider)
    client = TestClient(app)
    root = "/api/v1/public/restaurants/cafe-stories-dev/conversations"
    results = []
    try:
        continuous = None
        modes = (("independent",) if os.getenv("PHASE5A_INDEPENDENT_ONLY") == "1" else
                 ("continuous",) if os.getenv("PHASE5A_CONTINUOUS_ONLY") == "1" else
                 ("independent", "continuous"))
        for mode in modes:
            for i, prompt in enumerate(PROMPTS):
                if mode == "independent" and i < int(os.getenv("PHASE5A_START_TURN", "1")) - 1:
                    continue
                if mode == "independent" or continuous is None:
                    session = client.post(root, json={})
                    if session.status_code != 201:
                        results.append({"mode": mode, "turn": i + 1, "session_http": session.status_code})
                        break
                    token = session.json()["session_token"]
                    if mode == "continuous":
                        continuous = token
                else:
                    token = continuous
                started = time.perf_counter()
                response = client.post(f"{root}/messages", headers={"X-Palate-Session-Token": token},
                                       json={"message": prompt})
                elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
                entry = {"mode": mode, "turn": i + 1, "http": response.status_code, "api_elapsed_ms": elapsed_ms}
                if response.status_code == 200:
                    data = response.json()
                    entry.update({"status": data["status"], "cards": data.get("recommendations", []),
                                  "comparison": data.get("comparison"), "budget": data.get("budget_summary"),
                                  "preferences": data.get("preferences"), "telemetry": data.get("telemetry")})
                results.append(entry)
                if response.status_code == 503:
                    entry["provider_failures"] = provider.failures[-2:]
                    break
    finally:
        engine.dispose()
    path = Path(".cache/phase5a-six-scenarios-continuous-recheck.json" if os.getenv("PHASE5A_CONTINUOUS_ONLY") == "1" else
                ".cache/phase5a-six-scenarios-independent.json" if os.getenv("PHASE5A_INDEPENDENT_ONLY") == "1" else
                ".cache/phase5a-six-scenarios-retry.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps([{"mode": r["mode"], "turn": r["turn"], "http": r.get("http", r.get("session_http")),
                       "status": r.get("status"), "card_count": len(r.get("cards", [])),
                       "provider_failures": r.get("provider_failures"),
                       "api_elapsed_ms": r.get("api_elapsed_ms"),
                       "latency_ms": (r.get("telemetry") or {}).get("latency_ms"),
                       "violations": len((r.get("telemetry") or {}).get("final_violations", []))}
                      for r in results]))


if __name__ == "__main__":
    main()
