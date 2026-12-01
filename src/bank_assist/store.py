"""Chroma vector store: write chunks, search them."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import chromadb

from .chunk import Chunk
from .config import CHROMA_DIR, SETTINGS
from .embed import Embedder


@dataclass
class Hit:
    chunk_id: str
    score: float  # cosine similarity, 1.0 = identical
    text: str
    title: str
    url: str
    heading: str | None
    page_start: int | None
    page_end: int | None
    ref_start: str | None = None
    ref_end: str | None = None

    def pages(self) -> str:
        if not self.page_start:
            return ""
        if self.page_end and self.page_end != self.page_start:
            return f"pp. {self.page_start}–{self.page_end}"
        return f"p. {self.page_start}"

    def refs(self) -> str:
        """"RG 271.56" or "RG 271.56–271.60" (the guide number is not repeated)."""
        if not self.ref_start:
            return ""
        if self.ref_end and self.ref_end != self.ref_start:
            return f"{self.ref_start}–{self.ref_end.rsplit(' ', 1)[-1]}"
        return self.ref_start

    def citation(self) -> str:
        """Most precise location available: paragraph numbers, then pages, then heading."""
        if self.refs():
            return f"{self.title}, {self.refs()} ({self.pages()})" if self.pages() else f"{self.title}, {self.refs()}"
        if self.pages():
            return f"{self.title}, {self.pages()}"
        if self.heading:
            return f"{self.title} › {self.heading}"
        return self.title


def _clean_meta(chunk: Chunk) -> dict:
    # Chroma metadata values must be str/int/float/bool – no None.
    meta = {k: v for k, v in chunk.to_dict().items() if k not in ("text", "chunk_id")}
    return {k: v for k, v in meta.items() if v is not None}


class VectorStore:
    def __init__(self, embedder: Embedder, path: Path = CHROMA_DIR, collection: str = SETTINGS.collection):
        self.embedder = embedder
        self.client = chromadb.PersistentClient(path=str(path))
        self.collection_name = collection
        self.collection = self.client.get_or_create_collection(
            collection, metadata={"hnsw:space": "cosine", "embedding_model": embedder.name}
        )

    def reset(self) -> None:
        """Drop and recreate the collection, so a rebuild never mixes old and new chunks."""
        self.client.delete_collection(self.collection_name)
        self.collection = self.client.get_or_create_collection(
            self.collection_name, metadata={"hnsw:space": "cosine", "embedding_model": self.embedder.name}
        )

    def add(self, chunks: list[Chunk], batch_size: int = 128) -> None:
        for i in range(0, len(chunks), batch_size):
            batch = chunks[i : i + batch_size]
            self.collection.upsert(
                ids=[c.chunk_id for c in batch],
                documents=[c.text for c in batch],
                embeddings=self.embedder.embed_documents([c.embed_text() for c in batch]),
                metadatas=[_clean_meta(c) for c in batch],
            )

    def count(self) -> int:
        return self.collection.count()

    def search(self, query: str, k: int = 5) -> list[Hit]:
        res = self.collection.query(
            query_embeddings=[self.embedder.embed_query(query)],
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )
        hits = []
        for cid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
            hits.append(
                Hit(
                    chunk_id=cid,
                    score=1.0 - dist,
                    text=doc,
                    title=meta.get("title", ""),
                    url=meta.get("url", ""),
                    heading=meta.get("heading"),
                    page_start=meta.get("page_start"),
                    page_end=meta.get("page_end"),
                    ref_start=meta.get("ref_start"),
                    ref_end=meta.get("ref_end"),
                )
            )
        return hits
