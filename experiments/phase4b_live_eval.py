"""Phase 4B Live Conversational AI Evaluation & Embedding Sync CLI."""

from __future__ import annotations

import argparse
import time
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.api.main import create_app
from backend.app.core.config import get_settings
from backend.app.db.models import Menu, MenuRevision, Restaurant
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.schemas.menu import RestaurantMenu
from backend.app.services.intelligence.provider import GeminiIntelligenceProvider
from backend.app.services.intelligence.retrieval import sync_menu_embeddings


def run_sync_embeddings(slug: str) -> dict:
    cfg = get_settings()
    engine = create_db_engine(cfg)
    sf = create_session_factory(engine)
    provider = GeminiIntelligenceProvider(
        api_key=cfg.gemini_api_key,
        model_name=cfg.gemini_model,
        cache_dir=cfg.palate_cache_dir / "intelligence",
        max_retries=min(cfg.palate_max_retries, 3),
    )
    try:
        with session_scope(sf) as session:
            rest = session.scalar(select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active"))
            if rest is None:
                raise RuntimeError(f"Restaurant slug '{slug}' not found.")
            menu_obj = session.scalar(
                select(Menu).where(Menu.restaurant_id == rest.id, Menu.current_published_revision_id.is_not(None))
            )
            if menu_obj is None or menu_obj.current_published_revision_id is None:
                raise RuntimeError(f"No published menu for '{slug}'.")
            rev = session.get(MenuRevision, menu_obj.current_published_revision_id)
            snapshot = RestaurantMenu.model_validate(rev.snapshot)
            revision_id = rev.id
            restaurant_id, menu_id = rest.id, menu_obj.id
        total = 0
        while True:
            with session_scope(sf) as session:
                current = session.scalar(select(Menu.current_published_revision_id).where(Menu.id == menu_id))
                if current != revision_id:
                    raise RuntimeError("Published menu changed. Resume synchronization on the new revision.")
                vecs, count = sync_menu_embeddings(
                    session, restaurant_id=restaurant_id, menu_id=menu_id, menu=snapshot,
                    provider=provider, batch_limit=40,
                )
            total += count
            if count < 40:
                return {"slug": slug, "total_items_indexed": len(vecs),
                        "newly_embedded_items": total, "model": provider.embedding_model}
            time.sleep(31)
    finally:
        engine.dispose()


def run_live_conversation(slug: str, *, output_path: Path | None = None) -> dict:
    cfg = get_settings()
    engine = create_db_engine(cfg)
    sf = create_session_factory(engine)
    provider = GeminiIntelligenceProvider(
        api_key=cfg.gemini_api_key,
        model_name=cfg.gemini_model,
        cache_dir=cfg.palate_cache_dir / "intelligence",
        max_retries=min(cfg.palate_max_retries, 3),
    )
    app = create_app(settings=cfg, session_factory=sf, intelligence_provider=provider)
    client = TestClient(app)

    turns = [
        "We are three people, and one is vegetarian.",
        "Our total budget is ₹800.",
        "Something spicy, with drinks.",
        "Replace the chicken burger with something lighter.",
    ]

    report_turns = []
    try:
        sess_res = client.post(f"/api/v1/public/restaurants/{slug}/conversations", json={"table_number": "EVAL-1"})
        if sess_res.status_code != 201:
            raise RuntimeError(f"Failed to create session: {sess_res.status_code}")
        token = sess_res.json()["session_token"]

        for idx, msg in enumerate(turns, start=1):
            r = client.post(
                f"/api/v1/public/restaurants/{slug}/conversations/messages",
            headers={"X-Palate-Session-Token": token},
                json={"message": msg},
            )
            if r.status_code != 200:
                raise RuntimeError(f"Turn {idx} failed: {r.status_code}")
            b = r.json()
            report_turns.append(
                {
                    "turn": idx,
                    "user_message": msg,
                    "status": b["status"],
                    "assistant_message": b["message"],
                    "recommended_items": [
                        {
                            "item_id": c["item_id"],
                            "name": c["name"],
                            "price_display": c["price_display"],
                            "dietary_type": c["dietary_type"],
                            "assigned_diner": c.get("assigned_diner"),
                        }
                        for c in b["recommendations"]
                    ],
                    "budget_summary": b.get("budget_summary"),
                    "safety_warnings": b.get("safety_warnings", []),
                    "telemetry": b.get("telemetry"),
                }
            )

        # Warm-cache repeat check on Turn 1 query in a fresh session
        sess2 = client.post(f"/api/v1/public/restaurants/{slug}/conversations", json={}).json()
        warm_r = client.post(
            f"/api/v1/public/restaurants/{slug}/conversations/messages",
            headers={"X-Palate-Session-Token": sess2['session_token']},
            json={"message": turns[0]},
        )
        warm_tel = warm_r.json().get("telemetry") if warm_r.status_code == 200 else None

        # SSE stream check
        sse_r = client.post(
            f"/api/v1/public/restaurants/{slug}/conversations/messages/stream",
            headers={"X-Palate-Session-Token": token},
            json={"message": "Any cold coffee or mojito?"},
        )
        sse_ok = sse_r.status_code == 200 and "event: validated_response" in sse_r.text and "event: done" in sse_r.text

        final_violations_total = sum(len((t.get("telemetry") or {}).get("final_violations", [])) for t in report_turns)
        summary = {
            "slug": slug,
            "model": provider.model_name,
            "architecture": cfg.palate_ai_architecture,
            "turns_completed": len(report_turns),
            "final_violations_total": final_violations_total,
            "sse_stream_verified": sse_ok,
            "warm_cache_telemetry": warm_tel,
            "turns": report_turns,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        return summary
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 4B Live Conversational AI Evaluation")
    parser.add_argument("--slug", default="cafe-stories-dev")
    parser.add_argument("--sync-embeddings", action="store_true")
    parser.add_argument("--live-chat", action="store_true")
    parser.add_argument("--output", default="datasets/processed/cafe-stories/phase4b_evaluation_report.json")
    args = parser.parse_args()

    if args.sync_embeddings:
        res = run_sync_embeddings(args.slug)
        print(json.dumps(res, indent=2))
    if args.live_chat:
        res = run_live_conversation(args.slug, output_path=Path(args.output))
        print(
            json.dumps(
                {
                    "slug": res["slug"],
                    "model": res["model"],
                    "architecture": res["architecture"],
                    "turns_completed": res["turns_completed"],
                    "final_violations_total": res["final_violations_total"],
                    "sse_stream_verified": res["sse_stream_verified"],
                    "turn_latencies_ms": [(t.get("telemetry") or {}).get("latency_ms") for t in res["turns"]],
                    "warm_cache_latency_ms": (res.get("warm_cache_telemetry") or {}).get("latency_ms"),
                    "warm_cache_hits": (res.get("warm_cache_telemetry") or {}).get("cache_hits"),
                },
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
