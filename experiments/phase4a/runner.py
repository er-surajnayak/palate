"""Phase 4A / 4A.1 resumable benchmark & enrichment evaluation CLI runner."""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import statistics
from typing import Any

from dotenv import load_dotenv

from backend.app.schemas.menu import RestaurantMenu
from experiments.phase4a.architectures import (
    AdaptiveHybridArchitecture,
    ExecutionTrace,
    FullContextArchitecture,
    HybridRetrievalArchitecture,
    LocalVectorIndex,
    StructuredRetrievalArchitecture,
)
from experiments.phase4a.dataset import build_evaluation_dataset
from experiments.phase4a.enrichment import cosine_similarity
from experiments.phase4a.llm_gateway import GeminiGateway
from experiments.phase4a.schemas import BenchmarkScenario

RESULTS_DIR = Path("datasets/processed/cafe-stories/phase4a")


def _load_menu() -> RestaurantMenu:
    cafe_path = Path("datasets/processed/cafe-stories/menu.json")
    if cafe_path.exists():
        return RestaurantMenu.model_validate_json(cafe_path.read_text(encoding="utf-8"))
    synth_path = Path("frontend/tests/fixtures/synthetic_menu.json")
    return RestaurantMenu.model_validate_json(synth_path.read_text(encoding="utf-8"))


def _score_trace(scenario: BenchmarkScenario, trace: ExecutionTrace) -> dict[str, Any]:
    resp = trace.response
    gt_set = set(scenario.ground_truth_item_ids)
    rec_ids = [r.item_id for r in resp.recommendations]
    ret_set = set(trace.retrieved_item_ids)

    recall = (len(gt_set & ret_set) / len(gt_set)) if gt_set else None
    precision = (len(gt_set & set(rec_ids)) / len(rec_ids)) if (gt_set and rec_ids) else None

    expected_ok = scenario.constraints.expect_status == "ok"
    status_match = resp.status == scenario.constraints.expect_status
    context_retained = (
        len(trace.final_violations) == 0 and resp.status in ("ok", "clarification")
        if scenario.category == "multi_turn"
        else None
    )

    return {
        "scenario_id": scenario.scenario_id,
        "split": scenario.split,
        "category": scenario.category,
        "architecture": trace.architecture,
        "strategy_used": trace.strategy_used,
        "status": resp.status,
        "expected_status": scenario.constraints.expect_status,
        "status_match": status_match,
        "recommended_count": len(rec_ids),
        "recommended_ids": rec_ids,
        "raw_violations": trace.raw_violations,
        "final_violations": trace.final_violations,
        "retrieval_recall": recall,
        "recommendation_precision": precision,
        "context_retained": context_retained,
        "input_tokens": trace.input_tokens,
        "output_tokens": trace.output_tokens,
        "latency_ms": round(trace.latency_ms, 2),
        "retrieval_latency_ms": round(trace.retrieval_latency_ms, 2),
        "cache_hits": trace.cache_hits,
        "uncached_llm_calls": trace.uncached_llm_calls,
        "embedding_calls": trace.embedding_calls,
        "llm_attempts": trace.llm_attempts,
        "is_cold_llm": trace.uncached_llm_calls > 0,
        "error": trace.error,
        "expected_ok": expected_ok,
    }


def run_architecture(
    arch_name: str,
    *,
    scenarios: list[BenchmarkScenario],
    menu: RestaurantMenu,
    gateway: GeminiGateway,
    resume: bool = True,
    shared_index: LocalVectorIndex | None = None,
    limit: int = 0,
) -> list[dict[str, Any]]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_jsonl = RESULTS_DIR / f"results_{arch_name}.jsonl"

    completed: dict[str, dict[str, Any]] = {}
    if resume and out_jsonl.exists():
        for line in out_jsonl.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if not row.get("error"):
                completed[row["scenario_id"]] = row

    if arch_name == "full_context":
        runner = FullContextArchitecture(gateway)
    elif arch_name == "structured":
        runner = StructuredRetrievalArchitecture(gateway)
    elif arch_name == "hybrid":
        idx = shared_index or LocalVectorIndex(menu, gateway, enrichment_level="B")
        runner = HybridRetrievalArchitecture(gateway, idx)
    elif arch_name == "adaptive_hybrid":
        idx = shared_index or LocalVectorIndex(menu, gateway, enrichment_level="B")
        runner = AdaptiveHybridArchitecture(gateway, idx)
    else:
        raise ValueError(f"Unknown architecture: {arch_name}")

    rows: list[dict[str, Any]] = list(completed.values())
    with out_jsonl.open("a", encoding="utf-8") as fh:
        attempted = 0
        for sc in scenarios:
            if limit > 0 and attempted >= limit:
                break
            if sc.scenario_id in completed:
                continue
            attempted += 1
            try:
                trace = runner.run(sc, menu)
                scored = _score_trace(sc, trace)
            except Exception as exc:
                scored = {
                    "scenario_id": sc.scenario_id,
                    "split": sc.split,
                    "category": sc.category,
                    "architecture": arch_name,
                    "strategy_used": "error",
                    "status": "error",
                    "expected_status": sc.constraints.expect_status,
                    "status_match": False,
                    "recommended_count": 0,
                    "recommended_ids": [],
                    "raw_violations": [],
                    "final_violations": [],
                    "retrieval_recall": None,
                    "recommendation_precision": None,
                    "context_retained": None,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "latency_ms": 0.0,
                    "retrieval_latency_ms": 0.0,
                    "cache_hits": 0,
                    "uncached_llm_calls": 0,
                    "embedding_calls": 0,
                    "llm_attempts": 0,
                    "is_cold_llm": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "expected_ok": sc.constraints.expect_status == "ok",
                }
            fh.write(json.dumps(scored) + "\n")
            fh.flush()
            rows.append(scored)
            if scored.get("error") and ("429" in scored["error"] or "quota" in scored["error"].lower()):
                print(f"[{arch_name}] Quota/rate limit hit at {sc.scenario_id}; progress saved for resumption.")
                break
    return rows


def run_enrichment_experiment(menu: RestaurantMenu, gateway: GeminiGateway) -> dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    scenarios = [s for s in build_evaluation_dataset() if s.ground_truth_item_ids][:10]
    summary: dict[str, Any] = {}

    for level in ("A", "B", "C"):
        index = LocalVectorIndex(menu, gateway, enrichment_level=level)  # type: ignore[arg-type]
        recalls: list[float] = []
        for sc in scenarios:
            q_vecs, _, _ = gateway.embed_texts([sc.query], cache_namespace="enrichment_q")
            q_vec = q_vecs[0]
            ranked = sorted(
                index.items,
                key=lambda row: -cosine_similarity(q_vec, index.vectors.get(row[0].item_id, [])),
            )[:10]
            top_ids = {it.item_id for it, _, _ in ranked}
            gt = set(sc.ground_truth_item_ids)
            recalls.append(len(gt & top_ids) / len(gt))
        summary[f"level_{level}"] = {
            "build_latency_ms": round(index.build_latency_ms, 2),
            "storage_bytes": index.storage_bytes,
            "mean_recall_at_10": round(statistics.mean(recalls), 4) if recalls else 0.0,
            "sample_count": len(recalls),
        }

    (RESULTS_DIR / "enrichment_experiment.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def summarize_and_write_reports() -> dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {}

    for arch in ("full_context", "structured", "hybrid", "adaptive_hybrid"):
        p = RESULTS_DIR / f"results_{arch}.jsonl"
        if not p.exists():
            continue
        rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        valid = [r for r in rows if not r.get("error")]
        latencies = sorted(r["latency_ms"] for r in valid) if valid else []
        cold_lats = sorted(r["latency_ms"] for r in valid if r.get("is_cold_llm"))
        warm_lats = sorted(r["latency_ms"] for r in valid if not r.get("is_cold_llm"))
        p95 = latencies[int(0.95 * (len(latencies) - 1))] if latencies else 0.0

        recalls = [r["retrieval_recall"] for r in valid if r["retrieval_recall"] is not None]
        precs = [r["recommendation_precision"] for r in valid if r["recommendation_precision"] is not None]
        multi = [r["context_retained"] for r in valid if r["context_retained"] is not None]
        ok_expected = [r for r in valid if r.get("expected_ok")]
        ok_achieved = [r for r in ok_expected if r["status"] == "ok" and r["recommended_count"] > 0]

        raw_v = sum(len(r["raw_violations"]) for r in valid)
        final_v = sum(len(r["final_violations"]) for r in valid)
        in_tok = sum(r["input_tokens"] for r in valid)
        out_tok = sum(r["output_tokens"] for r in valid)
        emb_calls = sum(r.get("embedding_calls", 0) for r in valid)
        retries = sum(max(0, r.get("llm_attempts", 1) - 1) for r in valid)
        est_cost_usd = (in_tok * 0.30 + out_tok * 2.50) / 1_000_000.0

        summary[arch] = {
            "total_scenarios": len(rows),
            "completed_valid": len(valid),
            "errors": len(rows) - len(valid),
            "status_accuracy": round(sum(1 for r in valid if r["status_match"]) / max(1, len(valid)), 4),
            "successful_recommendation_rate": round(len(ok_achieved) / max(1, len(ok_expected)), 4),
            "mean_retrieval_recall": round(statistics.mean(recalls), 4) if recalls else None,
            "mean_precision": round(statistics.mean(precs), 4) if precs else None,
            "multi_turn_retention": round(sum(1 for x in multi if x) / max(1, len(multi)), 4) if multi else None,
            "raw_model_violations": raw_v,
            "final_validated_violations": final_v,
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "embedding_calls": emb_calls,
            "llm_retries": retries,
            "median_latency_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
            "cold_uncached_median_ms": round(statistics.median(cold_lats), 2) if cold_lats else None,
            "warm_cache_median_ms": round(statistics.median(warm_lats), 2) if warm_lats else None,
            "p95_latency_ms": round(p95, 2),
            "estimated_cost_usd_if_paid": round(est_cost_usd, 5),
        }

    (RESULTS_DIR / "benchmark_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    csv_path = RESULTS_DIR / "benchmark_summary.csv"
    if summary:
        keys = ["architecture"] + list(next(iter(summary.values())).keys())
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            for arch, metrics in summary.items():
                w.writerow({"architecture": arch, **metrics})

    return summary


def main() -> None:
    load_dotenv(".env")
    parser = argparse.ArgumentParser(description="Phase 4A/4A.1 AI Architecture Benchmark Runner")
    parser.add_argument("--arch", choices=["full_context", "structured", "hybrid", "adaptive_hybrid", "all"], default="all")
    parser.add_argument("--split", choices=["dev", "held_out", "all"], default="all")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--ids", type=str, default="", help="Comma-separated scenario IDs to run")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--enrichment", action="store_true")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()

    if args.report:
        print(json.dumps(summarize_and_write_reports(), indent=2))
        return

    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required in .env to run live Gemini benchmarks.")
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    gateway = GeminiGateway(api_key=api_key, model_name=model)
    menu = _load_menu()

    if args.enrichment:
        print(json.dumps(run_enrichment_experiment(menu, gateway), indent=2))
        return

    scenarios = build_evaluation_dataset()
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",") if x.strip()}
        scenarios = [s for s in scenarios if s.scenario_id in wanted]
    elif args.split != "all":
        scenarios = [s for s in scenarios if s.split == args.split]

    arches = (
        ["full_context", "structured", "hybrid", "adaptive_hybrid"]
        if args.arch == "all"
        else [args.arch]
    )
    shared_idx = LocalVectorIndex(menu, gateway, enrichment_level="B") if any(a in ("hybrid", "adaptive_hybrid") for a in arches) else None
    for a in arches:
        print(f"Running {a} on {len(scenarios)} scenarios (model={model}, menu={menu.restaurant_name}, items={len(menu.all_items())})...")
        run_architecture(a, scenarios=scenarios, menu=menu, gateway=gateway, resume=not args.no_resume, shared_index=shared_idx, limit=args.limit)

    print(json.dumps(summarize_and_write_reports(), indent=2))


if __name__ == "__main__":
    main()
