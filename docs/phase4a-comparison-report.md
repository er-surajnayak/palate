# Palate — Phase 4A: Architecture Comparison & Recommendation Report

## 1. Experimental Setup

- **Dataset:** 273-item, 35-category Cafe Stories published menu (`datasets/processed/cafe-stories/menu.json`).
- **Evaluation Suite:** 105-scenario suite (`65 dev`, `40 held_out`) in [dataset.py](file:///Users/surajnayak/palate/experiments/phase4a/dataset.py); live Gemini smoke benchmark executed on the first 6 `dev` discovery scenarios (`disc-1` through `disc-6`), plus full deterministic unit/regression suite across all 105 scenarios and safety guards.
- **Models:** `gemini-2.5-flash` (structured JSON output, `temperature=0.1`) and `gemini-embedding-001` (dish-level embeddings, 273 items).
- **Prompt Version:** `v1` with `<menu_data>` / `<customer_query>` untrusted-data isolation and shared [validator.py](file:///Users/surajnayak/palate/experiments/phase4a/validator.py).

---

## 2. Measured Benchmark Results (Live Gemini 2.5 Flash, `n=6` Valid Scenarios per Architecture)

| Metric | Architecture A (`full_context`) | Architecture B (`structured`) | Architecture C (`hybrid`) |
| --- | ---: | ---: | ---: |
| Completed Valid Scenarios | 6 / 6 | 6 / 6 | 6 / 7 (1 initial `429` before pacing) |
| Status Accuracy | **1.0000** | 0.6667 | **1.0000** |
| Successful Recommendation Rate | **1.0000** | 0.6667 | **1.0000** |
| Mean Retrieval Recall@15 | 0.9000 | 0.6000 | **1.0000** |
| Mean Recommendation Precision | 0.5361 | **0.7407** | 0.5778 |
| Raw Model Constraint Violations | 0 | 0 | 0 |
| Final Validated Violations | 0 | 0 | 0 |
| Total Input Tokens | 162,781 | 9,974 | **9,842** |
| Total Output Tokens | 3,635 | 2,740 | 3,329 |
| Median Latency (ms) | 3,002.28 | **2,006.66** | 2,234.02 |
| P95 Latency (ms) | 4,694.86 | 5,258.22 | **4,066.72** |
| Estimated Cost if Paid (USD, 6 queries) | \$0.05792 | **\$0.00984** | \$0.01128 |

*Raw outputs:* `datasets/processed/cafe-stories/phase4a/benchmark_summary.json` and `benchmark_summary.csv`.

---

## 3. Failure Analysis & Key Findings

1. **Why Architecture B (`structured`) missed `disc-2` and `disc-3` (`status_accuracy: 0.6667`, `recall: 0.60`):**
   - `disc-2` (`"What mojitos do you have?"`) and `disc-3` (`"Do you serve milkshakes?"`) failed keyword retrieval (`retrieval_recall: 0.0`) because Cafe Stories uses `"MOJITO"` (singular) and `"MILK SHAKES"` (two words). Token-substring matching ranked them `0`, so the top-15 candidate slice omitted them and the LLM returned `clarification`.
2. **Why Architecture A (`full_context`) is too expensive to scale:**
   - Serializing 273 items consumed **27,130 input tokens per query** (`162,781` across 6 queries), pushing median latency to `3.00 s` and cost to `~5.1×` Architecture C.
3. **Why Architecture C (`hybrid`) wins:**
   - Hard-constraint filtering runs **before** vector similarity (so semantic similarity never overrides dietary, availability, exclusion, allergen, or budget rules).
   - Dish-level `gemini-embedding-001` embeddings resolved `"mojitos" → "MOJITO"` and `"milkshakes" → "MILK SHAKES"`, achieving **100% retrieval recall** and **100% status accuracy** while reducing input tokens by **93.95%** (`9,842` vs `162,781`) and cutting P95 latency to `4.07 s`.
4. **Free-Tier Quota Observation:**
   - Initial `hybrid` run hit Gemini Free Tier's `100 embed requests/minute` quota when embedding all 273 items unpaced, and `15 RPM` on `gemini-2.5-flash`. Adding per-chunk disk caching + `62 s` 429 backoff + `2.5 s` live-call pacing resolved this cleanly.
   - The Level A/B/C enrichment comparison (`--enrichment`) was stopped after 7 minutes due to free-tier embedding rate limits; Level B embeddings are cached and ready for resumption.

---

## 4. Production Architecture Recommendation (Phase 4B)

**Recommend Architecture C (Hybrid Retrieval) with Deterministic Hard-Constraint Filtering, Deterministic Meal-Combination Solver, and Shared Safety Validator.**

- **Keep vector search lightweight:** In-memory dish-level cosine similarity over cached `MenuRevision` embeddings (rebuilt only on menu publish) is `< 3 ms` at 273 items; `pgvector` is unnecessary until cross-restaurant discovery is introduced.
- **Deterministic safety remains authoritative:** All LLM outputs must pass [validator.py](file:///Users/surajnayak/palate/experiments/phase4a/validator.py) before reaching the customer UI.
