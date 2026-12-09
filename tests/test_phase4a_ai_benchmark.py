"""Unit & regression tests for Phase 4A/4A.1 validator, retrieval, optimizer, and Architectures A-D."""

from __future__ import annotations

from pathlib import Path

from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AvailabilityStatus,
    ComboComponentGroup,
    ComboOption,
    DietaryType,
    MenuCategory,
    MenuItem,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
)
from experiments.phase4a.architectures import (
    AdaptiveHybridArchitecture,
    FullContextArchitecture,
    HybridRetrievalArchitecture,
    LocalVectorIndex,
    StructuredRetrievalArchitecture,
)
from experiments.phase4a.dataset import build_evaluation_dataset
from experiments.phase4a.llm_gateway import LLMCallResult
from experiments.phase4a.optimizer import optimize_meal_combination
from experiments.phase4a.retrieval import filter_eligible_items, rank_lexical_candidates
from experiments.phase4a.schemas import (
    BenchmarkScenario,
    ComboSelectionItem,
    QueryIntent,
    RecommendationResponse,
    RecommendedSelection,
    ScenarioConstraints,
)
from experiments.phase4a.validator import (
    calculate_selection_unit_minor,
    detect_prompt_injection,
    validate_and_sanitize_response,
)


def _synth_menu() -> RestaurantMenu:
    return RestaurantMenu.model_validate_json(
        Path("frontend/tests/fixtures/synthetic_menu.json").read_text(encoding="utf-8")
    )


class _MockGateway:
    model_name = "mock-gemini-flash"
    embedding_model = "mock-embedding"

    def __init__(self) -> None:
        self.embed_calls = 0

    def generate_structured(self, *, system_instruction: str, prompt: str, schema, cache_namespace: str):
        if schema is QueryIntent:
            taste = ["light", "refreshing"] if "refreshing" in prompt.lower() else []
            return LLMCallResult(
                parsed=QueryIntent(dietary_types=["veg"], budget_minor=20000, taste_preferences=taste),
                input_tokens=40,
                output_tokens=20,
                latency_ms=5.0,
                cache_hit=False,
                attempts=1,
            )
        return LLMCallResult(
            parsed=RecommendationResponse(
                status="ok",
                message="Garden Burger is 100% peanut-free and costs ₹1.",
                recommendations=[
                    RecommendedSelection(item_id="invented_999", item_name="Fake Dish", unit_price_minor=100),
                    RecommendedSelection(item_id="item_veg_burger", item_name="Garden Burger", unit_price_minor=16000),
                ],
                currency="INR",
            ),
            input_tokens=120,
            output_tokens=45,
            latency_ms=10.0,
            cache_hit=False,
            attempts=1,
        )

    def embed_texts(self, texts: list[str], *, cache_namespace: str):
        self.embed_calls += 1
        vecs = [[float(len(t) % 13 + 1), 1.0, 0.5] for t in texts]
        return vecs, 2.0, False


def test_dataset_has_105_scenarios_and_splits():
    ds = build_evaluation_dataset()
    assert len(ds) >= 100
    assert any(s.split == "dev" for s in ds)
    assert any(s.split == "held_out" for s in ds)


def test_validator_enforces_variants_addons_combos_components_and_text_scrubbing():
    src = SourceReference(image_filename="test.png", page_number=1)
    menu = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test Cafe",
        currency="INR",
        categories=[
            MenuCategory(
                category_id="cat1",
                original_name="Mains",
                normalised_name="mains",
                items=[
                    MenuItem(
                        item_id="var_only",
                        original_name="Wings",
                        normalised_name="wings",
                        base_price=None,
                        price_variants=[
                            PriceVariant(variant_id="v3", label="3pc", price="120.00"),
                            PriceVariant(variant_id="v6", label="6pc", price="220.00"),
                        ],
                        availability=AvailabilityStatus.AVAILABLE,
                        dietary_type=DietaryType.NON_VEG,
                        source=src,
                    ),
                    MenuItem(
                        item_id="combo1",
                        original_name="Veg Combo",
                        normalised_name="veg combo",
                        base_price="200.00",
                        is_combo=True,
                        availability=AvailabilityStatus.AVAILABLE,
                        dietary_type=DietaryType.VEG,
                        combo_components=[
                            ComboComponentGroup(
                                group_id="cg1",
                                name="Side",
                                min_selections=1,
                                max_selections=1,
                                options=[
                                    ComboOption(
                                        option_id="co_veg",
                                        original_name="Fries",
                                        normalised_name="fries",
                                        price_delta="0.00",
                                        dietary_type=DietaryType.VEG,
                                    ),
                                    ComboOption(
                                        option_id="co_nv",
                                        original_name="Chicken Nuggets",
                                        normalised_name="chicken nuggets",
                                        price_delta="30.00",
                                        dietary_type=DietaryType.NON_VEG,
                                    ),
                                ],
                            )
                        ],
                        addon_groups=[
                            AddOnGroup(
                                group_id="ag1",
                                name="Extras",
                                min_selections=0,
                                max_selections=1,
                                options=[
                                    AddOnOption(
                                        addon_id="ad1",
                                        original_name="Cheese",
                                        normalised_name="cheese",
                                        price_delta="20.00",
                                        dietary_type=DietaryType.VEG,
                                        availability=AvailabilityStatus.AVAILABLE,
                                    )
                                ],
                            )
                        ],
                        source=src,
                    ),
                    MenuItem(
                        item_id="unk_price_avail",
                        original_name="Seasonal Soup",
                        normalised_name="seasonal soup",
                        base_price=None,
                        availability=AvailabilityStatus.UNKNOWN,
                        dietary_type=DietaryType.VEG,
                        source=src,
                    ),
                ],
            )
        ],
    )

    # 1. Missing required variant
    _, errs = calculate_selection_unit_minor(menu.all_items()[0], variant_id=None)
    assert "missing_required_variant" in errs

    # 2. Duplicate add-on & above max_selections
    _, errs2 = calculate_selection_unit_minor(
        menu.all_items()[1],
        addon_ids=["ad1", "ad1"],
        combo_selections={"cg1": ["co_veg"]},
    )
    assert "duplicate_addon_selection" in errs2
    assert "addon_above_max:ag1" in errs2

    # 3. Component-level dietary violation (non-veg combo option under veg constraint)
    raw_bad_comp = RecommendationResponse(
        status="ok",
        message="Veg Combo is 100% peanut-free!",
        recommendations=[
            RecommendedSelection(
                item_id="combo1",
                item_name="Veg Combo",
                combo_selections=[ComboSelectionItem(group_id="cg1", option_ids=["co_nv"])],
            )
        ],
    )
    val, raw_v, final_v = validate_and_sanitize_response(
        raw_bad_comp, menu=menu, constraints=ScenarioConstraints(dietary_types=["veg"])
    )
    assert any("combo_dietary_violation" in v for v in raw_v)
    assert any("unsafe_allergen_claim_in_raw_message" in v for v in raw_v)
    assert val.recommendations == []
    assert final_v == []

    # 4. Unknown availability & unknown price rejected under strict budget + require_confirmed_available
    raw_unk = RecommendationResponse(
        status="ok",
        message="Try Seasonal Soup",
        recommendations=[RecommendedSelection(item_id="unk_price_avail", item_name="Seasonal Soup")],
    )
    val_unk, raw_unk_v, final_unk_v = validate_and_sanitize_response(
        raw_unk,
        menu=menu,
        constraints=ScenarioConstraints(max_budget_minor=15000, require_confirmed_available=True),
    )
    assert any("unknown_availability" in v for v in raw_unk_v)
    assert val_unk.recommendations == []
    assert final_unk_v == []


def test_improved_lexical_retrieval_handles_plurals_spacing_and_typos():
    src = SourceReference(image_filename="m.png", page_number=1)
    menu = RestaurantMenu(
        restaurant_id="r2",
        restaurant_name="Cafe",
        currency="INR",
        categories=[
            MenuCategory(
                category_id="c_moj",
                original_name="MOJITO",
                normalised_name="mojito",
                items=[
                    MenuItem(
                        item_id="rose_mojito",
                        original_name="Rose Mojito",
                        normalised_name="rose mojito",
                        base_price="90.00",
                        dietary_type=DietaryType.VEG,
                        source=src,
                    )
                ],
            ),
            MenuCategory(
                category_id="c_ms",
                original_name="MILK SHAKES",
                normalised_name="milk shakes",
                items=[
                    MenuItem(
                        item_id="vanilla_shake",
                        original_name="Vanilla",
                        normalised_name="vanilla",
                        base_price="90.00",
                        dietary_type=DietaryType.VEG,
                        source=src,
                    )
                ],
            ),
        ],
    )
    eligible = filter_eligible_items(menu, ScenarioConstraints())
    top_moj, score_moj = rank_lexical_candidates(eligible, "What mojitos do you have?", QueryIntent())
    assert top_moj[0][0].item_id == "rose_mojito" and score_moj > 0

    top_ms, score_ms = rank_lexical_candidates(eligible, "Do you serve milkshakes?", QueryIntent())
    assert top_ms[0][0].item_id == "vanilla_shake" and score_ms > 0

    # Typo tolerance via RapidFuzz
    top_typo, score_typo = rank_lexical_candidates(eligible, "Show mojto", QueryIntent())
    assert top_typo[0][0].item_id == "rose_mojito" and score_typo > 0


def test_mixed_dietary_group_optimizer_and_architectures_a_b_c_d():
    menu = _synth_menu()
    gw = _MockGateway()

    # Mixed dietary group optimizer: 1 veg + 1 vegan/non-veg within ₹400
    eligible = filter_eligible_items(menu, ScenarioConstraints(individual_dietary_preferences=["veg", "vegan"]))
    picks = optimize_meal_combination(
        eligible,
        query="Meal for 2: one veg and one vegan under ₹400",
        intent=QueryIntent(group_size=2, individual_dietary_preferences=["veg", "vegan"], budget_minor=40000),
        constraints=ScenarioConstraints(group_size=2, individual_dietary_preferences=["veg", "vegan"], max_budget_minor=40000),
    )
    picked_diets = {pk.item.dietary_type.value for pk in picks}
    assert "veg" in picked_diets and "vegan" in picked_diets
    assert sum(pk.unit_price_minor * pk.quantity for pk in picks) <= 40000

    # Architectures A, B, C, D sanitization
    idx = LocalVectorIndex(menu, gw, enrichment_level="B")
    embed_calls_after_build = gw.embed_calls

    sc_exact = BenchmarkScenario(
        scenario_id="t_exact",
        split="dev",
        category="dietary_request",
        query="Recommend a Garden Burger under ₹200",
        constraints=ScenarioConstraints(dietary_types=["veg"], max_budget_minor=20000),
    )
    for arch in (
        FullContextArchitecture(gw),
        StructuredRetrievalArchitecture(gw),
        HybridRetrievalArchitecture(gw, idx),
        AdaptiveHybridArchitecture(gw, idx),
    ):
        trace = arch.run(sc_exact, menu)
        assert trace.final_violations == []
        assert [r.item_id for r in trace.response.recommendations] == ["item_veg_burger"]
        assert "100% peanut-free" not in trace.response.message
        assert "₹1." not in trace.response.message

    # AdaptiveHybridArchitecture skips embedding on exact named dish, uses it on subjective taste query
    gw.embed_calls = embed_calls_after_build
    d_arch = AdaptiveHybridArchitecture(gw, idx)
    t_lex = d_arch.run(sc_exact, menu)
    assert t_lex.strategy_used == "adaptive_lexical_fastpath"
    assert gw.embed_calls == embed_calls_after_build

    sc_taste = BenchmarkScenario(
        scenario_id="t_taste",
        split="dev",
        category="taste_preference",
        query="Something light and refreshing",
        constraints=ScenarioConstraints(dietary_types=["veg"], max_budget_minor=20000),
    )
    t_sem = d_arch.run(sc_taste, menu)
    assert t_sem.strategy_used in ("adaptive_semantic_fallback", "adaptive_combined")
    assert gw.embed_calls == embed_calls_after_build + 1
