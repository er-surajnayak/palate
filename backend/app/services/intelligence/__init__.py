"""Production schemas and contracts for Palate Conversational AI (Phase 4B)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, Field


class DinerProfile(BaseModel):
    """Dietary and allergy restrictions assigned to an individual diner."""

    diner_label: str = Field(default="Diner 1", max_length=40)
    dietary_types: list[str] = Field(default_factory=list)
    allergens_to_avoid: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)


class DiningPreferences(BaseModel):
    """Persistent structured dining constraints retained across conversation turns."""

    group_size: int = Field(default=1, ge=1, le=50)
    diners: list[DinerProfile] = Field(default_factory=list)
    budget_minor: int | None = Field(default=None, ge=0)
    budget_scope: Literal["total", "per_person"] = "total"
    exclusions: list[str] = Field(default_factory=list)
    allergens_to_avoid: list[str] = Field(default_factory=list)
    taste_preferences: list[str] = Field(default_factory=list)
    preferred_categories: list[str] = Field(default_factory=list)
    meal_composition: list[str] = Field(default_factory=list)
    require_confirmed_available: bool = False


class ExtractedTurnIntent(BaseModel):
    """Structured intent extracted from a single customer turn + conversation context."""

    action: Literal["discover", "compare", "meal_plan", "replace_item", "clarify"] = "discover"
    group_size: int | None = Field(default=None, ge=1, le=50)
    diners: list[DinerProfile] = Field(default_factory=list)
    dietary_types: list[str] = Field(default_factory=list)
    budget_minor: int | None = Field(default=None, ge=0)
    budget_scope: Literal["total", "per_person"] | None = None
    taste_preferences: list[str] = Field(default_factory=list)
    preferred_categories: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    allergens_to_avoid: list[str] = Field(default_factory=list)
    meal_composition: list[str] = Field(default_factory=list)
    replace_target_name: str | None = None
    reset_preferences: bool = False
    needs_clarification: bool = False
    clarification_reason: str | None = None
    is_prompt_injection: bool = False


class ComboSelectionKV(BaseModel):
    group_id: str
    option_ids: list[str] = Field(default_factory=list)


class LLMSelectionProposal(BaseModel):
    item_id: str
    variant_id: str | None = None
    addon_ids: list[str] = Field(default_factory=list)
    combo_selections: list[ComboSelectionKV] = Field(default_factory=list)
    quantity: int = Field(default=1, ge=1, le=20)
    assigned_diner: str | None = None
    explanation: str = ""


class LLMRecommendationDraft(BaseModel):
    status: Literal["ok", "clarification", "refusal"] = "ok"
    waiter_note: str = ""
    selections: list[LLMSelectionProposal] = Field(default_factory=list)
    clarification_question: str | None = None
    clarification_options: list[str] = Field(default_factory=list)


class RecommendationCard(BaseModel):
    item_id: str
    name: str
    category: str
    subcategory: str | None = None
    variant_id: str | None = None
    variant_label: str | None = None
    addon_ids: list[str] = Field(default_factory=list)
    addon_labels: list[str] = Field(default_factory=list)
    combo_selections: list[ComboSelectionKV] = Field(default_factory=list)
    combo_labels: list[str] = Field(default_factory=list)
    quantity: int = 1
    unit_price_minor: int | None = None
    price_display: str
    dietary_type: str
    availability: str
    allergen_status: str
    declared_allergens: list[str] = Field(default_factory=list)
    assigned_diner: str | None = None
    explanation: str = ""


class DishComparisonCard(BaseModel):
    title: str
    items: list[RecommendationCard] = Field(default_factory=list)


class MealCombinationCard(BaseModel):
    title: str
    items: list[RecommendationCard] = Field(default_factory=list)
    total_minor: int | None = None
    total_display: str
    is_partial_match: bool = False
    partial_match_note: str | None = None


class BudgetSummaryCard(BaseModel):
    budget_minor: int | None = None
    budget_display: str | None = None
    estimated_total_minor: int | None = None
    estimated_total_display: str
    within_budget: bool | None = None


class IntelligenceTelemetry(BaseModel):
    architecture: str
    strategy_used: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    retrieval_latency_ms: float = 0.0
    embedding_calls: int = 0
    cache_hits: int = 0
    llm_attempts: int = 0
    raw_violations: list[str] = Field(default_factory=list)
    final_violations: list[str] = Field(default_factory=list)


class ConversationalTurnResponse(BaseModel):
    session_token: str
    status: Literal["ok", "clarification", "refusal"]
    message: str
    recommendations: list[RecommendationCard] = Field(default_factory=list)
    comparison: DishComparisonCard | None = None
    meal_combination: MealCombinationCard | None = None
    budget_summary: BudgetSummaryCard | None = None
    clarification_options: list[str] = Field(default_factory=list)
    safety_warnings: list[str] = Field(default_factory=list)
    preferences: DiningPreferences
    menu_id: uuid.UUID
    revision_number: int
    published_at: datetime | None = None
    telemetry: IntelligenceTelemetry | None = None
