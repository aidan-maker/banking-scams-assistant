"""Embedding models behind one small interface.

The real model runs locally (no API key, no cost). Tests use HashEmbedder so
they run in milliseconds without downloading anything.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from .config import SETTINGS


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = SETTINGS.embedding_model, query_prefix: str = SETTINGS.query_prefix):
        from sentence_transformers import SentenceTransformer  # heavy import, done lazily
        from transformers.utils import logging as hf_logging

        hf_logging.disable_progress_bar()  # "Loading weights" bar on every command

        self.name = model_name
        self.query_prefix = query_prefix
        self.model = SentenceTransformer(model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vecs = self.model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=True)
        return vecs.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.model.encode(self.query_prefix + text, normalize_embeddings=True).tolist()


class HashEmbedder:
    """Deterministic bag-of-words embedder for tests. Shares words → similar vectors."""

    name = "hash-test"

    def __init__(self, dims: int = 256):
        self.dims = dims

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dims
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            h = int(hashlib.md5(word.encode()).hexdigest(), 16)
            vec[h % self.dims] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)
