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


SETTINGS = Settings()
