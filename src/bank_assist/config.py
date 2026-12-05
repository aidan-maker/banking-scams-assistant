"""Paths and settings in one place, so experiments change one file."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"            # downloaded files + metadata (not committed)
CHUNKS_PATH = DATA_DIR / "chunks.jsonl"  # parsed and chunked text, for inspection
CHROMA_DIR = DATA_DIR / "chroma"      # vector store
SOURCES_PATH = ROOT / "sources.yaml"


@dataclass(frozen=True)
class Settings:
    # Embedding model: small, strong on retrieval benchmarks, runs on a laptop CPU.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    # bge models retrieve better when queries (not passages) carry this prefix.
    query_prefix: str = "Represent this sentence for searching relevant passages: "
    # Chunk sizes are in words. ~220 words is roughly 300 tokens.
    chunk_words: int = 220
    overlap_words: int = 40
    min_chunk_words: int = 25
    collection: str = "bank_docs"
    # Answering (Milestone 2). The model is a setting because Gemini's free-tier
    # models and quotas change often: `bank-assist models` lists what your key can use.
    llm_model: str = "gemini-3.5-flash-lite"
    top_k: int = 5  # passages given to the model
    temperature: float = 0.0  # repeatable answers make evaluation meaningful
    # System prompt, by name in answer.PROMPTS. "complete" since Milestone 5 (decision log);
    # "baseline" is kept so the Milestone 4 numbers can be reproduced.
    prompt: str = "complete"
    # Evaluation (Milestone 4). The judge is the answering model itself: the free tier
    # allows newer Flash models ~20 requests a day (fewer than one run needs), and the
    # Gemma models were overloaded or looped. Self-grading may flatter the scores, so
    # the judge is calibrated (`bank-assist judge-check`) and its verdicts spot-checked by hand.
    judge_model: str = "gemini-3.5-flash-lite"
    requests_per_minute: int = 12  # stay under free-tier rate limits


# Paid-tier prices in US$ per million tokens (input, output), for a cost estimate.
# The free tier costs nothing. Source: Google DeepMind's Flash-Lite page and pricing
# aggregators, Dec 2026; check https://ai.google.dev/pricing before relying on them.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
}


SETTINGS = Settings()
