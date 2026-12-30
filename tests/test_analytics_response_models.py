"""Verify all non-export analytics routes declare Pydantic response_model with extra='allow'."""

from __future__ import annotations

from fastapi.routing import APIRoute

from backend.app.api.routers.analytics import router as analytics_router


def test_analytics_non_export_routes_have_response_models() -> None:
    missing: list[str] = []
    checked = 0
    for route in analytics_router.routes:
        if not isinstance(route, APIRoute):
            continue
        if route.path.endswith("/analytics/export"):
            assert route.response_model is None
            continue
        checked += 1
        if route.response_model is None:
            missing.append(f"{sorted(route.methods)} {route.path}")
            continue
        assert route.response_model.model_config.get("extra") == "allow", (
            f"{route.path} response_model must use extra='allow'"
        )
    assert checked == 16
    assert missing == [], f"Analytics routes missing response_model: {missing}"
