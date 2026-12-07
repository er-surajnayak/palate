# Phase 1 Architecture & Data Integrity Notes

## Universal Menu Schema (`backend/app/schemas/menu.py`)

The schema is database-independent (ready for future PostgreSQL + JSONB persistence) and models:

- **Restaurant & Currency**: `restaurant_id`, `restaurant_name`, ISO 4217 `currency`, and `tax_status` (`unknown` by default).
- **Hierarchy**: `MenuCategory` -> optional `MenuSubcategory` -> `MenuItem`, with globally unique `category_id` and `item_id` validation.
- **Variants, Add-ons, and Combos**:
  - `PriceVariant` for portion sizes (`3 pcs` / `6 pcs`, `Regular` / `Large`), preparation (`bone` / `boneless`, `regular` / `schezwan`), and dietary variants (`veg` / `non_veg`).
  - `AddOnGroup` / `AddOnOption` for surcharges (e.g., extra cheese, flavoured iced tea).
  - `ComboComponentGroup` / `ComboOption` for selectable combo slots (e.g., rice vs. noodles, milkshake flavours).
- **Data Integrity & Provenance**:
  - `Decimal` prices validated as finite and non-negative.
  - Missing allergens default to `AllergenStatus.UNKNOWN` (never assumed allergen-free).
  - Availability defaults to `AvailabilityStatus.UNKNOWN`.
  - AI-inferred taste notes live in `AIInferredProfile`, separate from verified facts.
  - Extraction outputs start in `MenuReviewStatus.DRAFT` and record `SourceReference` + `FieldProvenance`.

## Ingestion Pipeline (`backend/app/services/ingestion/`)

1. `image_validator.py`: Verifies format (`.jpg`, `.jpeg`, `.png`, `.webp`), size, PIL readability, and SHA-256 hash.
2. `cache.py`: Caches validated `PageExtractionResult` JSON keyed by `(image_sha256, model_name, schema_version)`.
3. `gemini_client.py`: Calls `google-genai` with structured JSON output (`response_schema=PageExtractionResult`) and bounded exponential-backoff retries on transient/rate-limit errors.
4. `merger.py`: Combines pages into `RestaurantMenu`, disambiguates colliding IDs, detects potential duplicates without auto-merging, and flags missing prices/allergens.
5. `reviewer.py`: Displays categories, items, variants, add-ons, combos, source pages, ambiguities, and missing data; supports manual corrections and `DRAFT -> IN_REVIEW -> REVIEWED` transitions.

## Phase 1.3: Universal Ingestion & Intelligent Update Engine

1. **Format-Specific Adapters (`backend/app/services/ingestion/adapters/`):**
   - `ImageMenuAdapter`: Reuses `GeminiMenuExtractor` + SHA-256 `ExtractionCache` for `.jpg`, `.jpeg`, `.png`, `.webp`.
   - `PdfMenuAdapter`: Uses `pymupdf` to inspect each page independently — text-based pages use deterministic line/layout parsing (zero LLM calls); scanned pages render at 150 DPI and reuse `ImageMenuAdapter`.
   - `TabularMenuAdapter`: Parses `.csv` (encoding fallback + delimiter sniffing) and `.xlsx` (`openpyxl` `read_only=True, data_only=True`, no macro execution) with header alias detection and `ColumnMappingPreview` for ambiguous columns.
   - `JsonMenuAdapter`: Imports validated `RestaurantMenu` or `PageExtractionResult` JSON.
2. **Universal Router (`universal_ingestor.py`):** Accepts mixed-format files and manual items under `CREATE_NEW`, `MERGE_UPDATE`, or `FULL_REPLACEMENT` (rejecting incomplete extractions for `FULL_REPLACEMENT`).
3. **Stable Identity & Comparison (`identity.py`, `comparator.py`):** Preserves `item_id`, `variant_id`, `addon_id`, and `option_id` across price/name/category changes, flags fuzzy/cross-category ambiguities and multi-file conflicts, and protects verified/known fields from `UNKNOWN`/`None` overwrites.
4. **Typed Manual Updates & Atomic Change Application (`manual_updates.py`, `change_applier.py`):** 10 deterministic manual operations (zero LLM calls) plus `preview_change_set`, `approve_all_valid`, idempotent/atomic `apply_change_set`, and stale revision/content-hash rejection.

## Recommended Next Steps (Phase 2)

1. Design PostgreSQL + JSONB persistence and FastAPI endpoints for menu ingestion, change-set review, and manual updates.
2. Build the mobile-first Next.js + Tailwind + shadcn/ui + Serwist PWA menu experience backed by the verified `RestaurantMenu` JSON.
