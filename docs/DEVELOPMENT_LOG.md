# Palate Development Log

This log tracks the engineering progress, architecture decisions, dependencies, test results, and known limitations across each development phase of **Palate by NayakLabs**.

---

---

## Phase 1.1: Architecture Hardening & Live Extraction

- **Date:** 2026-12-08
- **Status:** Complete. Architecture hardening implemented, live extraction succeeded across all 6 Cafe Stories menu pages (`extraction_complete=True`), developer-level validation completed against source images, and all 16 automated tests pass.

### Hardening & Extraction Fixes Implemented

1. **Publication Eligibility Gate:** Added `extraction_complete`, `failed_pages`, and `is_eligible_for_publication` to [menu.py](file:///Users/surajnayak/palate/backend/app/schemas/menu.py). Failed pages are flagged (`AmbiguityType.FAILED_EXTRACTION`), and `mark_menu_reviewed()` in [reviewer.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/reviewer.py) rejects incomplete extractions.
2. **Unknown vs. Free Add-on Charges:** Changed `AddOnOption.price_delta` to `NonNegativePrice | None = None` (`None` = unknown/unstated charge; `Decimal("0")` = explicitly free). Unknown add-on charges are flagged during merging.
3. **Cache Source Rebinding & Prompt-Version Invalidation:** Added `rebind_page_sources()` in [pipeline.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/pipeline.py) to update all nested `SourceReference`s (`category`, `subcategory`, `item`, `field_provenance`, `ambiguities`) on cache hits, and added `prompt_version` (`EXTRACTION_PROMPT_VERSION = "v3"`) to [cache.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/cache.py) cache keys.
4. **Ambiguity Reference Preservation:** [merger.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/merger.py) tracks per-page `item_id` remappings when disambiguating collisions and updates matching `AmbiguityFlag.item_id` references.
5. **Nested ID Uniqueness Validation:** Enforced unique `variant_id`, `group_id`, `addon_id`, `option_id`, and `subcategory_id` values in [menu.py](file:///Users/surajnayak/palate/backend/app/schemas/menu.py).
6. **Extended Review Utility with Rollback-Safe Validation:** Added `apply_variant_correction`, `apply_addon_correction`, and `apply_combo_option_correction` in [reviewer.py](file:///Users/surajnayak/palate/backend/app/services/ingestion/reviewer.py), with full `RestaurantMenu` re-validation and state rollback if a correction fails validation.
7. **Gemini Developer API Wire Schema & Currency Normalization:** Added `_WirePageExtractionResult` in [gemini_client.py](file:///Users/surajnayak/palate/backend/app/providers/gemini_client.py) to avoid `additionalProperties` (unsupported in Gemini Developer API mode) and added ISO 4217 currency alias normalization (`"Rs"`, `"Rs."`, `"₹"` → `"INR"`) in [extraction.py](file:///Users/surajnayak/palate/backend/app/schemas/extraction.py).
8. **Combo Prompt Hardening (`v3`):** Updated `EXTRACTION_SYSTEM_PROMPT` to require `is_combo=true` and `combo_components` for slash-separated combo options (e.g., milkshake flavours).

### Live Cafe Stories Extraction Metrics (Prompt `v3`, `gemini-2.5-flash`)

- **Pages Processed Successfully:** `6 / 6` (`pages_failed: 0`, `extraction_complete: True`)
- **Categories / Subcategories Extracted:** `35` categories, `8` subcategories
- **Total Menu Items:** `274`
- **Price Variants:** `70` (including Bone/Boneless chicken, Regular/Schezwan fried rice & noodles, 3pc/6pc wings, Regular/Large fries, Veg/Non-Veg pasta)
- **Combo Meals:** `12` (`is_combo=True` with selectable base rice/noodles and milkshake flavours)
- **Add-on Options:** `15` (including burger extra cheese `+20`, iced tea flavour surcharge `+20`, soup one-by-two surcharge `+20`)
- **Missing or Ambiguous Fields:** `294` flagged ambiguities (`274` unstated allergens defaulting to `unknown`, `1` missing price, `19` potential cross-page duplicate pairs)
- **Final Run Duration / Cache / Tokens:** `28.83s` (`1` API call + `5` cache hits; `1,721` input tokens, `10,746` output tokens, `12,467` total tokens for the final uncached page; earlier pages cached locally after transient `503 UNAVAILABLE` retries)
- **Developer-Level Accuracy Check:** `30 / 30` sampled items (`5` per page across all 6 pages) matched source image names and exact listed prices. One item on page 3 (`Death by chocolate small`, listed at `150`) had its price omitted by the model (`base_price=None`) and was automatically flagged for manual review rather than invented.

### Actual Test Results (Phase 1.1)

Executed `.venv/bin/pytest -v`:
- `tests/test_gemini_client.py` (5 tests) — **5 PASSED**
- `tests/test_ingestion_pipeline.py` (3 tests) — **3 PASSED**
- `tests/test_menu_schema.py` (6 tests) — **6 PASSED**
- `tests/test_reviewer.py` (2 tests) — **2 PASSED**
- **Summary:** `16 passed in 0.52s`

### Git Exclusion Verification

Verified via `git check-ignore -v`: `.env`, `datasets/raw/*`, `datasets/processed/*`, and `.cache/` are all excluded from version control.

### Known Limitations & Pending Tasks

- `gemini-2.5-flash` free-tier experienced intermittent `503 UNAVAILABLE` spikes during peak demand; local per-page caching allowed seamless resumption without re-consuming quota for succeeded pages.
- `menu.json` remains in `draft` status pending manual review of the 1 missing-price item (`Death by chocolate small`), potential duplicate pairs (e.g., Milkshake vs Cold Milk flavours), and restaurant-side allergen confirmation.
- Next phase: Phase 2 (PostgreSQL + JSONB persistence and FastAPI endpoints).

---

## Phase 1: Real-World Menu Ingestion (Foundation & Extraction Pipeline)

- **Date:** 2026-12-08
- **Status:** Foundation, schema, pipeline, review utility, and unit tests complete; live extraction pending `GEMINI_API_KEY` and raw menu images.

### Features Implemented

- **Modular Repository Foundation:** Established backend (`core`, `schemas`, `providers`, `services/ingestion`), `tests/`, `docs/`, and placeholder directories for `frontend/`, `experiments/`, `datasets/raw/`, and `datasets/processed/`.
- **Universal Database-Independent Menu Schema:** Pydantic v2 models supporting restaurant identity, ISO 4217 currency, tax status (`unknown` by default), hierarchical categories/subcategories, globally unique IDs, `Decimal` pricing, portion/preparation/dietary `PriceVariant`s, `AddOnGroup`s, `ComboComponentGroup`s, `SourceReference`, `FieldProvenance`, `AIInferredProfile` (separated from verified facts), `AmbiguityFlag`s, and `DuplicateCandidate`s.
- **Multimodal Gemini Extraction Pipeline:**
  - Image validation (`.jpg`, `.jpeg`, `.png`, `.webp`, size limits, PIL readability check, SHA-256 hashing).
  - Local SHA-256 + model-name + schema-version JSON cache to avoid redundant API calls.
  - `GeminiMenuExtractor` using `google-genai` structured outputs (`response_schema=PageExtractionResult`) with bounded exponential-backoff retries on transient and rate-limit errors.
  - Page merger combining per-page outputs into a `draft` `RestaurantMenu`, disambiguating colliding IDs, detecting potential duplicates without auto-merging, and flagging missing prices/allergens.
  - CLI entrypoint (`backend.app.services.ingestion.cli`) and structured JSON output (`menu.json`, `extraction_report.json`).
- **Local Review & Correction Utility:** `backend.app.services.ingestion.reviewer` displays categories, items, variants, add-ons, combos, source page references, unresolved ambiguities, and missing information; supports manual item corrections, ambiguity resolution, and `draft` → `in_review` → `reviewed` status transitions.

### Files Created

- `.env.example`
- `.gitignore`
- `pyproject.toml`
- `requirements.txt`
- `README.md`
- `docs/phase1-architecture.md`
- `docs/DEVELOPMENT_LOG.md`
- `backend/__init__.py`, `backend/app/__init__.py`, `backend/app/core/__init__.py`, `backend/app/providers/__init__.py`, `backend/app/schemas/__init__.py`, `backend/app/services/__init__.py`, `backend/app/services/ingestion/__init__.py`
- `backend/app/core/config.py`
- `backend/app/schemas/menu.py`
- `backend/app/schemas/extraction.py`
- `backend/app/providers/gemini_client.py`
- `backend/app/services/ingestion/image_validator.py`
- `backend/app/services/ingestion/cache.py`
- `backend/app/services/ingestion/merger.py`
- `backend/app/services/ingestion/pipeline.py`
- `backend/app/services/ingestion/cli.py`
- `backend/app/services/ingestion/reviewer.py`
- `tests/__init__.py`, `tests/test_menu_schema.py`, `tests/test_ingestion_pipeline.py`, `tests/test_reviewer.py`
- `.gitkeep` files in `datasets/raw/`, `datasets/processed/`, `frontend/`, `experiments/`

### Architecture Decisions & Reasoning

1. **Database-Independent Pydantic Schemas:** Decoupled from PostgreSQL/SQLAlchemy in Phase 1 so extraction, validation, caching, and local review operate purely on validated JSON before persistence is designed.
2. **Protocol-Based Extractor Interface (`MenuExtractorProvider`):** Allows deterministic unit testing with mocked extractors and future provider swapping without changing ingestion orchestration.
3. **Strict Data Integrity Defaults:** `review_status` defaults to `draft`; `tax_status`, `availability`, and `allergen_info.status` default to `unknown` so missing menu disclosures are never misrepresented as confirmed facts.
4. **No Auto-Merging of Potential Duplicates:** Cross-page matches are recorded in `potential_duplicates` and flagged for human review rather than silently merged, preventing accidental loss of distinct dishes.
5. **Version Control Exclusions:** `.gitignore` excludes `.env`, `.venv/`, `.cache/`, `datasets/raw/*`, and `datasets/processed/*` to protect credentials and unpublished restaurant menu assets.

### Dependencies Introduced (Phase 1)

Installed in `.venv` (Python 3.12.12) via `requirements.txt`:
- `fastapi>=0.115.0` (installed `0.165.2`)
- `pydantic>=2.10.0` (installed `2.14.4`)
- `pydantic-settings>=2.7.0` (installed `2.16.4`)
- `google-genai>=1.0.0` (installed `3.7.0`)
- `pillow>=11.0.0` (installed `13.0.0`)
- `python-dotenv>=1.0.1` (installed `1.2.4`)
- `pytest>=8.3.0` (installed `9.2.0`)

### Actual Test Results

Executed `.venv/bin/pytest -v` (with mocked Gemini extractor responses):
- `tests/test_ingestion_pipeline.py::test_image_validation_errors` — **PASSED**
- `tests/test_ingestion_pipeline.py::test_pipeline_merges_caches_and_flags_duplicates_and_missing_data` — **PASSED**
- `tests/test_menu_schema.py::test_cafe_stories_complex_variants_addons_and_combos` — **PASSED**
- `tests/test_menu_schema.py::test_duplicate_item_ids_rejected` — **PASSED**
- `tests/test_menu_schema.py::test_invalid_prices_rejected` — **PASSED**
- `tests/test_menu_schema.py::test_invalid_selection_bounds_rejected` — **PASSED**
- `tests/test_reviewer.py::test_review_workflow_correction_and_status_transition` — **PASSED**
- **Summary:** `7 passed in 1.66s`

### Known Bugs & Limitations

- Live Gemini multimodal extraction has not yet been executed against real menu images because `.env` (`GEMINI_API_KEY`) and the 6 Cafe Stories images in `datasets/raw/cafe-stories/` were not present at the time of Phase 1 completion.
- `GeminiMenuExtractor` retry/rate-limit handling has not yet been exercised against live HTTP 429/5xx responses in automated tests (only `MenuIngestionPipeline` and schema/reviewer paths are unit-tested so far).
- Category merging currently matches categories by normalised name; categories split under slightly different headings across pages remain separate until manual review.

### Pending Tasks

- Provide `GEMINI_API_KEY` in `.env` and place the 6 Cafe Stories menu images in `datasets/raw/cafe-stories/`.
- Execute `python -m backend.app.services.ingestion.cli` on Cafe Stories and review `datasets/processed/cafe-stories/menu.json` and `extraction_report.json`.
- Add unit tests covering `GeminiMenuExtractor` retry/backoff behavior using mocked `google.genai.Client` errors.

### Recommended Next Steps

1. Run live Phase 1 extraction on Cafe Stories and refine extraction prompts/schema edge cases if any real-world formatting quirks appear.
2. Begin Phase 2: PostgreSQL + JSONB persistence layer and FastAPI endpoints for menu retrieval and review workflows.
3. Begin Phase 3: Next.js, TypeScript, Tailwind CSS, shadcn/ui, and Serwist mobile-first PWA frontend.
