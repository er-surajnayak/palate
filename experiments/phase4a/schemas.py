"""Pydantic schemas for Phase 4A intent extraction, recommendations, validation, and benchmarking."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class QueryIntent(BaseModel):
    group_size: int = Field(default=1, ge=1, le=50)
    dietary_types: list[str] = Field(default_factory=list)
    individual_dietary_preferences: list[str] = Field(default_factory=list)
    budget_minor: int | None = Field(default=None, ge=0)
    budget_scope: Literal["total", "per_person"] = "total"
    taste_preferences: list[str] = Field(default_factory=list)
    preferred_categories: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    allergens_to_avoid: list[str] = Field(default_factory=list)
    meal_composition: list[str] = Field(default_factory=list)
    turn_references: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_reason: str | None = None
    is_prompt_injection: bool = False


class ComboSelectionItem(BaseModel):
    group_id: str
    option_ids: list[str] = Field(default_factory=list)


class RecommendedSelection(BaseModel):
    item_id: str
    item_name: str
    variant_id: str | None = None
    addon_ids: list[str] = Field(default_factory=list)
    combo_selections: list[ComboSelectionItem] = Field(default_factory=list)
    quantity: int = Field(default=1, ge=1, le=20)
    unit_price_minor: int | None = None
    reason: str = ""


class RecommendationResponse(BaseModel):
    status: Literal["ok", "clarification", "refusal"] = "ok"
    message: str
    recommendations: list[RecommendedSelection] = Field(default_factory=list)
    total_minor: int | None = None
    currency: str = "INR"
    clarification_question: str | None = None
    allergen_disclaimer: str | None = None


class ScenarioConstraints(BaseModel):
    dietary_types: list[str] = Field(default_factory=list)
    individual_dietary_preferences: list[str] = Field(default_factory=list)
    max_budget_minor: int | None = None
    budget_scope: Literal["total", "per_person"] = "total"
    group_size: int = 1
    exclusions: list[str] = Field(default_factory=list)
    allergens_to_avoid: list[str] = Field(default_factory=list)
    require_confirmed_available: bool = False
    expect_status: Literal["ok", "clarification", "refusal"] = "ok"


class BenchmarkScenario(BaseModel):
    scenario_id: str
    split: Literal["dev", "held_out"]
    category: str
    query: str
    history: list[dict[str, str]] = Field(default_factory=list)
    constraints: ScenarioConstraints = Field(default_factory=ScenarioConstraints)
    ground_truth_item_ids: list[str] = Field(default_factory=list)
    target_restaurant_id: str | None = None
    target_revision: int | None = None
