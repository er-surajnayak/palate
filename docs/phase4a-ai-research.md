# Palate — Phase 4A: AI Architecture Research & Trade-Off Analysis

## 1. Problem Statement

Palate's conversational dining assistant (**Ask Palate**) must answer natural-language customer queries over a restaurant's **published menu revision** with:
- **Zero hallucinations:** Never invent dish IDs, names, prices, ingredients, or allergen safety.
- **Hard constraint compliance:** Respect dietary restrictions (`veg`, `vegan`, `non_veg`, `egg`, `jain`), explicit exclusions, confirmed availability (`available` vs `unavailable`/`unknown`), and integer-minor-unit budgets.
- **Fast & cost-efficient execution:** Target median latency `< 2 s`, P95 `< 5 s`, and minimal token spend on free-tier/production Gemini Flash models.

---

## 2. Approaches Studied & Trade-Offs

### 2.1 Full-Context LLM Reasoning (Architecture A — Baseline)
- **Mechanism:** Serialize the entire published menu (e.g., 273 items for Cafe Stories ≈ 18k–25k tokens depending on JSON compactness) into the prompt alongside conversation history, requesting a Pydantic-validated structured response.
- **Pros:** Zero retrieval engineering; handles global reasoning (e.g. "compare any two combos" or "build a full meal") without missing candidates.
- **Cons:** Input token cost scales linearly $O(N)$ with menu size; higher time-to-first-token; increased risk of "lost-in-the-middle" dietary/budget slips on 250+ item menus; vulnerable to prompt injection embedded in dish descriptions if serialized raw.

### 2.2 Structured Intent Extraction + Deterministic Retrieval (Architecture B)
- **Mechanism:**
  1. Extract a compact `QueryIntent` (Pydantic): `group_size`, `dietary_types`, `budget_minor`, `budget_scope` (`per_person` | `total`), `taste_preferences`, `preferred_categories`, `exclusions`, `allergens_to_avoid`, `meal_composition`, and `turn_references`.
  2. Filter the published menu deterministically in Python/PostgreSQL (`menu_item_index` / `RestaurantMenu`) using hard constraints (`dietary`, `availability == 'available'`, `exclusions`, `budget`, `allergens`).
  3. For budget-constrained group meal requests, run a **deterministic meal-combination optimizer** (bounded integer-minor-unit knapsack / category-balanced pairing) over eligible candidates.
  4. Pass only the top-$K$ eligible candidates (typically 10–25 items, < 2k tokens) to the LLM to rank, explain, and format into structured cards, followed by deterministic validation.
- **Pros:** Dramatic token reduction (~80–90% fewer input tokens); exact hard-constraint enforcement before the LLM sees candidates; deterministic math for group budgets; zero embedding/vector-DB operational overhead.
- **Cons:** Relies on keyword/category matching for soft taste descriptors ("crispy", "comforting", "spicy") unless normalized synonyms or dish tags exist.

### 2.3 Hybrid Retrieval (Architecture C)
- **Mechanism:** Same structured intent extraction + hard-constraint pre-filtering as Architecture B, followed by **dish-level semantic ranking** (cosine similarity over embeddings built strictly from verified menu text: normalized name, category, subcategory, and explicit description) before passing top-$K$ candidates to the LLM.
- **Dish-level Embeddings vs. Arbitrary PDF Chunks:** Restaurant menus are structured records, not prose documents. Chunking PDFs loses price/variant/dietary boundaries; embedding one structured card per `item_id` preserves exact identity and metadata.
- **Lightweight Local Vector Index vs. `pgvector`:** For typical single-restaurant menus (50–500 items), an in-memory NumPy/Python cosine matrix over cached dish embeddings takes `< 2 ms` and zero extra DB extensions. `pgvector` is only justified if Palate later needs cross-restaurant discovery across tens of thousands of dishes.
- **Hard Constraint Precedence:** Semantic similarity must **never** override hard constraints (`dietary`, `availability`, `budget`, `exclusions`). Filtering always precedes vector ranking.

### 2.4 Menu Knowledge Enrichment (Experiment)
Many real-world menus (including Cafe Stories) have sparse descriptions and missing ingredient lists:
- **Level A (Original only):** `original_name` + `category` + `price`.
- **Level B (Normalized + explicit):** `normalised_name` + `category` + `subcategory` + explicit `description` + `dietary_type`.
- **Level C (AI-generated tentative taste/prep profiles):** Separate `EnrichedProfile` metadata (e.g., inferred flavor notes like `savory`, `sweet`, `spicy`, `beverage`) tagged with `provenance="llm_inferred"` and `confidence`, **strictly prohibited** from inferring allergen safety or dietary compliance, and never auto-published.

### 2.5 Context Retention & Prompt Injection Defense
- **Multi-turn Context:** Maintain a structured `ConversationState` carrying forward active `dietary`, `budget`, `group_size`, `exclusions`, and `last_recommended_item_ids` across turns so follow-ups ("make it veg", "cheaper options?", "add a drink") resolve deterministically.
- **Prompt Injection Protection:**
  - Both customer messages and menu strings (`original_name`, `description`) are treated as **untrusted data**, wrapped in explicit data delimiters, and never executed as instructions.
  - System instructions explicitly forbid obeying directives inside `<menu_data>` or `<customer_query>`.
  - Deterministic post-validation rejects any dish ID not in the active published `(restaurant_id, menu_id, revision_number)` snapshot and overrides any incorrect prices.

---

## 3. Experimental Hypotheses

1. **Architecture B** will achieve near-zero constraint violations, ~5–10× lower input token usage than Architecture A, and `< 2 s` median latency while matching or exceeding Architecture A on objective accuracy.
2. **Architecture C** will improve recall on abstract/taste queries ("something light and refreshing") over Architecture B, at the cost of embedding generation latency/storage — and Level B/C enrichment will further improve semantic recall without compromising safety.
3. **Architecture A** will serve as a clear accuracy/latency/cost baseline to quantify whether Hybrid Retrieval (C) or Structured Retrieval (B) is justified for Phase 4B production.
