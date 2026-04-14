#!/usr/bin/env python3
"""
eval_ragas.py — RAGAS evaluation: HyperGraphRAG vs Naive RAG

Compares three RAGAS metrics across two retrieval strategies:
  HyperGraphRAG  – hyperedge-based context retrieval (our method)
  Naive RAG      – plain vector-similarity chunk retrieval (baseline)

RAGAS metrics used (no ground-truth required):
  • Faithfulness                          — does the answer stay within the context?
  • Answer Relevancy                      — does the answer address the question?
  • LLM Context Precision (no reference) — is the most useful context ranked first?

Usage:
    python3 eval_ragas.py
    python3 eval_ragas.py --judge-model qwen3-coder:30b --top-k 8
    python3 eval_ragas.py --working-dir output/hypergraphrag_qwen3_2papers --out results/ragas_eval.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import sys
import time
import warnings
from functools import partial
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)

PROJECT_ROOT = Path(__file__).resolve().parent
PACKAGE_ROOT = PROJECT_ROOT / "HyperGraphRAG"
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import config  # noqa: F401 — sets OPENAI_* env vars from .env
from hypergraphrag import HyperGraphRAG, QueryParam
from hypergraphrag.llm import openai_complete, openai_embedding
from hypergraphrag.utils import EmbeddingFunc

# ── RAGAS imports ──────────────────────────────────────────────────────────────
from ragas import evaluate
from ragas.metrics._faithfulness import Faithfulness
from ragas.metrics._answer_relevance import AnswerRelevancy
from ragas.metrics._context_precision import LLMContextPrecisionWithoutReference
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.dataset_schema import SingleTurnSample, EvaluationDataset
from ragas.run_config import RunConfig
from langchain_ollama import ChatOllama, OllamaEmbeddings

# ── Defaults ───────────────────────────────────────────────────────────────────
OLLAMA_BASE = "http://127.0.0.1:11434"
DEFAULT_WORKING_DIR = "output/hypergraphrag_qwen3_2papers"
DEFAULT_JUDGE_MODEL = "gemma3:4b"
DEFAULT_TOP_K = 5
DEFAULT_RAGAS_TIMEOUT = 300
DEFAULT_RAGAS_MAX_WORKERS = 1
DEFAULT_RAGAS_BATCH_SIZE = 1
DEFAULT_RAGAS_MAX_CONTEXT_CHARS = 1200
DEFAULT_JUDGE_REQUEST_TIMEOUT = 240  # ollama HTTP stream timeout (seconds)

# ── Evaluation questions (multi-factor, mental health chatbot domain) ──────────
# These are deliberately multi-entity queries that expose HyperGraphRAG's
# n-ary advantage: a naive chunk search must stitch multiple independent chunks
# together, while HyperGraphRAG retrieves pre-bound hyperedges directly.
TEST_QUESTIONS = [
    (
        "Q1_Woebot_CBT_Crisis",
        "In studies where Woebot delivers CBT-based sessions to college students with depression, "
        "how is crisis detection integrated with the therapeutic dialogue strategy?",
    ),
    (
        "Q2_PHQ9_RCT_Outcomes",
        "What outcome measures and engagement patterns are reported in RCTs evaluating "
        "AI chatbot interventions for mild-to-moderate depression using PHQ-9?",
    ),
    (
        "Q3_MultiCondition_Anxiety",
        "In RCTs targeting university students with anxiety symptoms measured by GAD-7, "
        "what safety mechanisms and CBT-based therapeutic frameworks have been evaluated "
        "simultaneously within the same trial?",
    ),
    (
        "Q4_Personalization_Safety",
        "How do adaptive personalization algorithms such as contextual bandit approaches "
        "interact with safety guardrails and crisis detection in mental health chatbot systems?",
    ),
    (
        "Q5_LLM_vs_RuleBased",
        "How do rule-based chatbots compare to LLM-powered chatbots in clinical safety, "
        "therapeutic alliance, and measurable symptom improvement as assessed in peer-reviewed trials?",
    ),
]

NAIVE_RAG_SYSTEM_PROMPT = (
    "You are a research assistant specializing in mental health chatbot interventions. "
    "Answer the question using only the information provided in the context. "
    "Be specific and evidence-based."
)


# ── Argument parsing ───────────────────────────────────────────────────────────
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="RAGAS evaluation: HyperGraphRAG vs Naive RAG")
    p.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL,
                   help="Ollama model used as RAGAS judge LLM (default: gemma4:26b)")
    p.add_argument("--judge-base-url", default=OLLAMA_BASE,
                   help="Base URL for the judge LLM/embedding backend (default: http://127.0.0.1:11434)")
    p.add_argument(
        "--judge-embedding-model",
        default=os.environ.get("RAGAS_EMBEDDING_MODEL")
        or os.environ.get("EMBEDDING_MODEL", "nomic-embed-text:latest"),
        help=(
            "Embedding model used by RAGAS answer relevancy. "
            "Must exist on the same backend as --judge-base-url."
        ),
    )
    p.add_argument("--working-dir", default=DEFAULT_WORKING_DIR,
                   help="Path to existing HyperGraphRAG index directory")
    p.add_argument("--top-k", type=int, default=DEFAULT_TOP_K,
                   help="Number of chunks to retrieve for naive RAG baseline")
    p.add_argument("--question-limit", type=int, default=None,
                   help="Only evaluate the first N questions (useful for quick debugging)")
    p.add_argument("--ragas-timeout", type=int, default=DEFAULT_RAGAS_TIMEOUT,
                   help="Per-metric timeout in seconds for RAGAS judge calls (default: 900)")
    p.add_argument("--ragas-max-workers", type=int, default=DEFAULT_RAGAS_MAX_WORKERS,
                   help="Max concurrent RAGAS workers (default: 1 for slow local Ollama judges)")
    p.add_argument("--ragas-batch-size", type=int, default=DEFAULT_RAGAS_BATCH_SIZE,
                   help="Batch size passed to RAGAS evaluate() (default: 1)")
    p.add_argument("--ragas-max-context-chars", type=int, default=DEFAULT_RAGAS_MAX_CONTEXT_CHARS,
                   help="Trim each retrieved context to this many characters before RAGAS scoring (default: 1200)")
    p.add_argument("--judge-request-timeout", type=int, default=DEFAULT_JUDGE_REQUEST_TIMEOUT,
                   help="HTTP stream timeout for judge Ollama calls in seconds (default: 240)")
    p.add_argument("--out", default="results/ragas_eval.json",
                   help="Output JSON path for detailed results")
    return p.parse_args()


# ── HyperGraphRAG setup ────────────────────────────────────────────────────────
def build_rag(working_dir: str) -> HyperGraphRAG:
    """Load an existing HyperGraphRAG index (no insert)."""
    embed_func = EmbeddingFunc(
        embedding_dim=768,
        max_token_size=8192,
        func=partial(
            openai_embedding,
            model=os.environ["EMBEDDING_MODEL"],
            base_url=os.environ["EMBEDDING_API_BASE"],
            api_key=os.environ["OPENAI_API_KEY"],
        ),
    )
    return HyperGraphRAG(
        working_dir=working_dir,
        llm_model_func=openai_complete,
        llm_model_name=os.environ["OPENAI_MODEL"],
        llm_model_kwargs={
            "base_url": os.environ["OPENAI_API_BASE"],
            "api_key": os.environ["OPENAI_API_KEY"],
        },
        embedding_func=embed_func,
        llm_model_max_async=1,
        entity_extract_max_gleaning=0,
        enable_llm_cache=False,  # eval must always hit the LLM fresh — no cached answers
    )


# ── Query functions ────────────────────────────────────────────────────────────
def _strip_think_tags(text: str) -> str:
    """Remove <think>...</think> blocks emitted by qwen3-coder thinking model."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def _extract_hypergraph_source_contexts(context_raw: str) -> list[str]:
    """
    RAGAS works best on the supporting passages, not the full entity/edge dump.

    HyperGraphRAG context blocks contain multiple sections; we extract just the
    ``-----Sources-----`` payload and split it into per-source passages.
    """
    match = re.search(
        r"-----Sources-----\s*```csv\s*id,\tcontent\s*(.*?)```",
        context_raw,
        flags=re.DOTALL,
    )
    if not match:
        return []

    body = match.group(1).strip()
    rows = re.split(r"(?m)^(?=\d+,\t)", body)
    contexts: list[str] = []
    for row in rows:
        row = row.strip()
        if not row:
            continue
        parts = row.split(",\t", 1)
        if len(parts) != 2:
            continue
        content = parts[1].strip()
        if content:
            contexts.append(content)
    return contexts


def _normalize_eval_contexts(contexts: list[str], max_chars: int) -> list[str]:
    normalized: list[str] = []
    for context in contexts:
        text = str(context).strip()
        if not text:
            continue
        if max_chars > 0 and len(text) > max_chars:
            text = text[:max_chars].rstrip() + "\n...[truncated for RAGAS]"
        normalized.append(text)
    return normalized or ["[No context retrieved]"]


def hypergraph_query(rag: HyperGraphRAG, question: str) -> tuple[str, list[str]]:
    """
    Run HyperGraphRAG hybrid query.
    Returns (answer, contexts) where contexts are the retrieved hyperedge passages.
    """
    answer = _strip_think_tags(str(rag.query(question, QueryParam(mode="hybrid"))))
    context_raw = rag.query(question, QueryParam(mode="hybrid", only_need_context=True))
    contexts: list[str] = []
    if isinstance(context_raw, str) and context_raw.strip():
        contexts = _extract_hypergraph_source_contexts(context_raw)
        if not contexts:
            contexts = [context_raw.strip()]
    elif isinstance(context_raw, (list, tuple)):
        contexts = [str(c) for c in context_raw if c]
    if not contexts:
        contexts = ["[No context retrieved]"]
    return answer, contexts


async def get_naive_rag_result(
    rag: HyperGraphRAG, question: str, top_k: int
) -> tuple[str, list[str]]:
    """
    Naive RAG: cosine-similarity chunk retrieval + LLM generation.
    Uses the same vector store and LLM as HyperGraphRAG — the only difference
    is that we retrieve raw text chunks instead of structured hyperedges.
    """
    import httpx

    # 1. Embed query and retrieve top-k text chunks by cosine similarity
    chunks_results = await rag.chunks_vdb.query(question, top_k=top_k)
    if not chunks_results:
        return "[No relevant context found]", []

    chunk_ids = [r["id"] for r in chunks_results]
    chunks = await rag.text_chunks.get_by_ids(chunk_ids, fields={"content"})
    contexts = [c["content"] for c in chunks if c and "content" in c]
    if not contexts:
        return "[Could not retrieve chunk content]", []

    # 2. Call LLM with the retrieved chunks as plain context (no graph structure)
    context_block = "\n\n---\n\n".join(contexts)
    user_prompt = (
        f"Context:\n{context_block}\n\n"
        f"Question: {question}\n\n"
        "Based only on the context above, provide a detailed and specific answer."
    )
    payload = {
        "model": rag.llm_model_name,
        "messages": [
            {"role": "system", "content": NAIVE_RAG_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
    }
    async with httpx.AsyncClient(timeout=180) as client:
        resp = await client.post(
            f"{os.environ['OPENAI_API_BASE']}/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
            json=payload,
        )
        resp.raise_for_status()
        answer = resp.json()["choices"][0]["message"]["content"]

    answer = _strip_think_tags(answer)
    return answer, contexts


def run_async_safely(coro):
    """Run an async coroutine from synchronous code, reusing the current event loop."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("loop is closed")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


# ── RAGAS setup ────────────────────────────────────────────────────────────────
def preflight_judge_backend(
    judge_model: str, judge_base_url: str, judge_embedding_model: str
) -> None:
    """
    Fail fast if the judge LLM or embedding backend is unreachable.

    RAGAS converts metric exceptions into NaN by default, which makes connectivity
    problems look like valid-but-empty results. We surface those issues up front.
    """
    try:
        ChatOllama(
            model=judge_model,
            base_url=judge_base_url,
            temperature=0,
        ).invoke("Reply with exactly OK.")
    except Exception as exc:
        raise RuntimeError(
            "Judge LLM preflight failed for "
            f"model='{judge_model}' at '{judge_base_url}'. "
            "If you are running inside a sandbox, local Ollama access to 127.0.0.1 "
            "may be blocked. Otherwise verify that the model is pulled and the "
            "Ollama server is running."
        ) from exc

    try:
        OllamaEmbeddings(
            model=judge_embedding_model,
            base_url=judge_base_url,
        ).embed_query("health check")
    except Exception as exc:
        raise RuntimeError(
            "Judge embedding preflight failed for "
            f"model='{judge_embedding_model}' at '{judge_base_url}'. "
            "Use --judge-embedding-model to point RAGAS at an embedding model that "
            "actually exists on that backend."
        ) from exc


def setup_ragas_metrics(
    judge_model: str, judge_base_url: str, judge_embedding_model: str,
    request_timeout: int = DEFAULT_JUDGE_REQUEST_TIMEOUT,
):
    """Configure RAGAS metrics to use a local Ollama model as the judge."""
    judge_llm = LangchainLLMWrapper(
        ChatOllama(
            model=judge_model,
            base_url=judge_base_url,
            temperature=0,
            timeout=request_timeout,
        )
    )
    judge_embed = LangchainEmbeddingsWrapper(
        OllamaEmbeddings(
            model=judge_embedding_model,
            base_url=judge_base_url,
        )
    )
    faithfulness = Faithfulness(llm=judge_llm)
    answer_relevancy = AnswerRelevancy(llm=judge_llm, embeddings=judge_embed)
    context_precision = LLMContextPrecisionWithoutReference(llm=judge_llm)
    return [faithfulness, answer_relevancy, context_precision]


def run_ragas_evaluation(
    samples: list[SingleTurnSample],
    metrics: list,
    ragas_timeout: int,
    ragas_max_workers: int,
    ragas_batch_size: int | None,
    raise_exceptions: bool = True,
) -> list[dict]:
    """Evaluate a list of samples with RAGAS metrics."""
    dataset = EvaluationDataset(samples=samples)
    result = evaluate(
        dataset,
        metrics=metrics,
        show_progress=True,
        allow_nest_asyncio=True,
        raise_exceptions=raise_exceptions,
        batch_size=ragas_batch_size,
        run_config=RunConfig(
            timeout=ragas_timeout,
            max_workers=ragas_max_workers,
        ),
    )
    try:
        return result.to_pandas().to_dict(orient="records")
    except Exception:
        # Fallback: extract scores manually
        return [dict(s) for s in result.scores] if hasattr(result, "scores") else [{}]


def avg_score(score_rows: list[dict], key: str) -> float:
    vals: list[float] = []
    for row in score_rows:
        if key not in row or row[key] is None:
            continue
        value = float(row[key])
        if math.isnan(value):
            continue
        vals.append(value)
    return sum(vals) / len(vals) if vals else float("nan")


def format_score(value: float) -> str:
    return "n/a" if math.isnan(value) else f"{value:.4f}"


def json_score(value: float) -> float | None:
    return None if math.isnan(value) else round(value, 4)


# ── Main ───────────────────────────────────────────────────────────────────────
def main() -> None:
    args = parse_args()

    working_dir = str(PROJECT_ROOT / args.working_dir)
    out_path = PROJECT_ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"[eval_ragas] Working dir  : {working_dir}")
    print(f"[eval_ragas] Query model  : {os.environ.get('OPENAI_MODEL', '?')}")
    print(f"[eval_ragas] Judge model  : {args.judge_model}")
    print(f"[eval_ragas] Judge URL    : {args.judge_base_url}")
    print(f"[eval_ragas] Judge embed  : {args.judge_embedding_model}")
    print(f"[eval_ragas] Naive top-k  : {args.top_k}")
    print(f"[eval_ragas] Questions    : {args.question_limit or len(TEST_QUESTIONS)}")
    print(f"[eval_ragas] RAGAS timeout: {args.ragas_timeout}s")
    print(f"[eval_ragas] RAGAS workers: {args.ragas_max_workers}")
    print(f"[eval_ragas] RAGAS batch  : {args.ragas_batch_size}")
    print(f"[eval_ragas] RAGAS ctx max: {args.ragas_max_context_chars}")
    print()

    rag = build_rag(working_dir)
    preflight_judge_backend(
        judge_model=args.judge_model,
        judge_base_url=args.judge_base_url,
        judge_embedding_model=args.judge_embedding_model,
    )
    metrics = setup_ragas_metrics(
        judge_model=args.judge_model,
        judge_base_url=args.judge_base_url,
        judge_embedding_model=args.judge_embedding_model,
        request_timeout=args.judge_request_timeout,
    )
    metric_names = [m.name for m in metrics]
    questions = TEST_QUESTIONS[: args.question_limit] if args.question_limit else TEST_QUESTIONS

    hg_samples: list[SingleTurnSample] = []
    naive_samples: list[SingleTurnSample] = []
    per_question_data: list[dict] = []

    # ── Data collection ────────────────────────────────────────────────────────
    for qid, question in questions:
        print(f"\n{'─'*65}")
        print(f"[{qid}]")
        print(f"  Q: {question[:90]}...")

        # HyperGraphRAG query
        print("  → HyperGraphRAG ...", flush=True)
        t0 = time.time()
        hg_answer, hg_contexts = hypergraph_query(rag, question)
        hg_time = time.time() - t0
        print(f"     done in {hg_time:.1f}s  |  {len(hg_contexts)} context block(s)")

        # Naive RAG query
        print("  → Naive RAG      ...", flush=True)
        t0 = time.time()
        naive_answer, naive_contexts = run_async_safely(
            get_naive_rag_result(rag, question, args.top_k)
        )
        naive_time = time.time() - t0
        print(f"     done in {naive_time:.1f}s  |  {len(naive_contexts)} chunk(s) retrieved")
        hg_eval_contexts = _normalize_eval_contexts(
            hg_contexts, args.ragas_max_context_chars
        )
        naive_eval_contexts = _normalize_eval_contexts(
            naive_contexts, args.ragas_max_context_chars
        )

        hg_samples.append(SingleTurnSample(
            user_input=question,
            response=hg_answer,
            retrieved_contexts=hg_eval_contexts,
        ))
        naive_samples.append(SingleTurnSample(
            user_input=question,
            response=naive_answer,
            retrieved_contexts=naive_eval_contexts,
        ))
        per_question_data.append({
            "qid": qid,
            "question": question,
            "hypergraph": {
                "answer": hg_answer,
                "contexts": hg_eval_contexts,
                "query_time_s": round(hg_time, 2),
            },
            "naive": {
                "answer": naive_answer,
                "contexts": naive_eval_contexts,
                "query_time_s": round(naive_time, 2),
            },
        })

    # ── RAGAS evaluation ───────────────────────────────────────────────────────
    print(f"\n{'='*65}")
    print("[eval_ragas] Running RAGAS on HyperGraphRAG answers...")
    hg_scores = run_ragas_evaluation(
        hg_samples,
        metrics,
        ragas_timeout=args.ragas_timeout,
        ragas_max_workers=args.ragas_max_workers,
        ragas_batch_size=args.ragas_batch_size,
    )

    print("[eval_ragas] Running RAGAS on Naive RAG answers...")
    naive_scores = run_ragas_evaluation(
        naive_samples,
        metrics,
        ragas_timeout=args.ragas_timeout,
        ragas_max_workers=args.ragas_max_workers,
        ragas_batch_size=args.ragas_batch_size,
    )

    # ── Print comparison table ─────────────────────────────────────────────────
    print(f"\n{'='*65}")
    print(f"  RAGAS Comparison: HyperGraphRAG vs Naive RAG")
    print(f"  Index  : {args.working_dir}")
    print(f"  Judge  : {args.judge_model}  |  n={len(questions)} questions")
    print(f"{'─'*65}")
    print(f"  {'Metric':<45} {'HyperGraphRAG':>10} {'Naive RAG':>10}")
    print(f"{'─'*65}")
    for name in metric_names:
        hg_val = avg_score(hg_scores, name)
        naive_val = avg_score(naive_scores, name)
        delta = hg_val - naive_val
        if math.isnan(hg_val) or math.isnan(naive_val):
            arrow = "?"
        else:
            arrow = "▲" if delta > 0.01 else ("▽" if delta < -0.01 else "≈")
        print(f"  {name:<45} {format_score(hg_val):>10} {format_score(naive_val):>10}  {arrow}")
    print(f"{'='*65}\n")

    # ── Save results ───────────────────────────────────────────────────────────
    output = {
        "config": {
            "working_dir": working_dir,
            "query_model": os.environ.get("OPENAI_MODEL", ""),
            "judge_model": args.judge_model,
            "judge_base_url": args.judge_base_url,
            "judge_embedding_model": args.judge_embedding_model,
            "naive_top_k": args.top_k,
            "n_questions": len(questions),
            "ragas_timeout": args.ragas_timeout,
            "ragas_max_workers": args.ragas_max_workers,
            "ragas_batch_size": args.ragas_batch_size,
            "ragas_max_context_chars": args.ragas_max_context_chars,
        },
        "summary": {
            name: {
                "hypergraph": json_score(avg_score(hg_scores, name)),
                "naive_rag": json_score(avg_score(naive_scores, name)),
                "delta": json_score(avg_score(hg_scores, name) - avg_score(naive_scores, name)),
            }
            for name in metric_names
        },
        "per_question": per_question_data,
        "ragas_scores": {
            "hypergraph": hg_scores,
            "naive_rag":  naive_scores,
        },
    }
    out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False))
    print(f"[eval_ragas] Results saved → {out_path}")


if __name__ == "__main__":
    main()
