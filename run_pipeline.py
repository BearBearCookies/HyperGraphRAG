#!/usr/bin/env python3
"""Build a HyperGraphRAG index from synced Zotero full-text contexts."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from functools import partial
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
PACKAGE_ROOT = PROJECT_ROOT / "HyperGraphRAG"
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import config  # noqa: F401  # Import side effects configure Ollama/OpenAI env vars.
from hypergraphrag import HyperGraphRAG
from hypergraphrag.llm import openai_complete, openai_embedding
from hypergraphrag.operate import (
    chunking_by_token_size,
    prepare_academic_text_for_extraction,
)
from hypergraphrag.utils import EmbeddingFunc


DEFAULT_CONTEXTS = PROJECT_ROOT / "paper-source" / "fulltext_contexts.json"
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "output"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Insert synced Zotero full-text contexts into HyperGraphRAG."
    )
    parser.add_argument(
        "--contexts",
        type=Path,
        default=DEFAULT_CONTEXTS,
        help="Path to fulltext_contexts.json.",
    )
    parser.add_argument(
        "--working-dir",
        type=Path,
        default=None,
        help="Output directory for HyperGraphRAG artifacts. Defaults to a model-specific folder under output/.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Only process first N documents (0 = all). Useful for testing.",
    )
    parser.add_argument(
        "--max-async",
        type=int,
        default=1,
        help="Max concurrent LLM calls. Match to OLLAMA_NUM_PARALLEL.",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override LLM model (e.g. gemma3:4b for fast test runs).",
    )
    parser.add_argument(
        "--gleaning",
        type=int,
        default=0,
        help="Entity extraction gleaning rounds. 0=fast (1 LLM call/chunk), 1-2=thorough.",
    )
    return parser.parse_args()


def build_embedding_func() -> EmbeddingFunc:
    return EmbeddingFunc(
        embedding_dim=768,
        max_token_size=8192,
        func=partial(
            openai_embedding,
            model=os.environ["EMBEDDING_MODEL"],
            base_url=os.environ["EMBEDDING_API_BASE"],
            api_key=os.environ["OPENAI_API_KEY"],
        ),
    )


def load_contexts(path: Path) -> list[str]:
    if not path.exists():
        raise SystemExit(f"Contexts file not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not all(isinstance(item, str) for item in payload):
        raise SystemExit(f"Contexts file must be a JSON list of strings: {path}")
    contexts = [item.strip() for item in payload if item.strip()]
    if not contexts:
        raise SystemExit(f"No usable contexts found in {path}")
    return contexts


def sanitize_model_name(model: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", model).strip("_").lower()
    return slug or "model"


def resolve_working_dir(requested_dir: Path | None, model: str, limit: int, gleaning: int) -> Path:
    if requested_dir is not None:
        return requested_dir

    scope = f"{limit}docs" if limit > 0 else "all_docs"
    model_slug = sanitize_model_name(model)
    return DEFAULT_OUTPUT_ROOT / f"hypergraphrag_{model_slug}_{scope}_g{gleaning}"


def estimate_chunk_count(contexts: list[str]) -> int:
    chunk_count = 0
    for context in contexts:
        prepared = prepare_academic_text_for_extraction(context)
        chunk_count += len(
            chunking_by_token_size(
                prepared,
                overlap_token_size=200,
                max_token_size=1600,
                tiktoken_model="gpt-4o-mini",
            )
        )
    return chunk_count


def main() -> int:
    args = parse_args()
    contexts = load_contexts(args.contexts)

    if args.limit > 0:
        contexts = contexts[: args.limit]
        print(f"[Test mode] Using first {len(contexts)} document(s) only.")

    model = args.model or os.environ["OPENAI_MODEL"]
    working_dir = resolve_working_dir(args.working_dir, model, args.limit, args.gleaning)
    estimated_chunks = estimate_chunk_count(contexts)
    base_llm_calls = estimated_chunks * (1 + args.gleaning)
    extra_loop_checks = estimated_chunks * max(args.gleaning - 1, 0)

    print(f"Model: {model}  |  gleaning: {args.gleaning}  |  max_async: {args.max_async}")
    print(f"Working dir: {working_dir}")
    if extra_loop_checks:
        print(
            f"Estimated entity-extraction LLM calls: ~{base_llm_calls}-{base_llm_calls + extra_loop_checks} "
            f"across {estimated_chunks} chunks"
        )
    else:
        print(
            f"Estimated entity-extraction LLM calls: ~{base_llm_calls} across {estimated_chunks} chunks"
        )
    if "qwen3-coder:30b" in model:
        print(
            "Note: qwen3-coder:30b is slow on entity extraction. Progress may stay at 0% until the first chunk finishes."
        )

    working_dir.mkdir(parents=True, exist_ok=True)

    rag = HyperGraphRAG(
        working_dir=str(working_dir),
        llm_model_func=openai_complete,
        llm_model_name=model,
        llm_model_kwargs={
            "base_url": os.environ["OPENAI_API_BASE"],
            "api_key": os.environ["OPENAI_API_KEY"],
        },
        embedding_func=build_embedding_func(),
        # 並行控制：與 Ollama OLLAMA_NUM_PARALLEL 匹配
        llm_model_max_async=args.max_async,
        # --- 針對 mental health chatbot 論文的客製化 ---
        entity_extract_max_gleaning=args.gleaning,
        # 加大 chunk 讓論文段落更完整（減少總 chunk 數 → 減少 LLM 呼叫次數）
        chunk_token_size=1600,
        chunk_overlap_token_size=200,
        addon_params={
            "language": "English",
            "academic_text_mode": True,
            "mindmap_taxonomy_mode": True,
            # 只用 1 個 example（原本 3 個 sci-fi 範例太長、太無關）
            "example_number": 1,
            # 針對 mental health chatbot 研究的 entity types（對齊研究主題 → 維度 → 子領域）
            "entity_types": [
                "system",                # Woebot, Wysa, specific chatbot implementations
                "model_type",            # LLM, generative AI, rule-based chatbot, hybrid system
                "training_adaptation",   # QLoRA, LoRA, RLHF, domain adaptation, safety tuning
                "interaction_design",    # contextual bandit, multi-turn dialogue, personalization
                "deployment_setting",    # mobile app, web platform, EHR integration
                "target_condition",      # MDD, GAD, subclinical distress, emotional support
                "therapeutic_framework", # CBT, mindfulness, behavioral activation, alliance
                "outcome_measure",       # PHQ-9, GAD-7, adherence, engagement, well-being
                "study_design",          # RCT, active control, waitlist, adaptive trial
                "intervention_framework",# DMHI, DTx, stepped care, MTSS
                "evaluation_dimension",  # efficacy, effectiveness, usability, human-AI comparison
                "risk_stratification",   # suicide risk tiers, symptom thresholds, triage
                "safety_framework",      # MIND, guardrails, crisis response, fairness mitigation
                "governance_standard",   # clinical safety guidelines, regulation, standards
                "use_case_tag",          # psychoeducation, self-help, triage tool, companion chatbot
                "concept",               # cross-cutting concepts that need deterministic taxonomy mapping
            ],
        },
    )

    import time
    t0 = time.time()
    rag.insert(contexts)
    elapsed = time.time() - t0

    print(
        f"\nInserted {len(contexts)} document(s) into HyperGraphRAG at {working_dir}"
    )
    print(f"Total time: {elapsed/60:.1f} min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
