"""Parse → chunk → embed → store, with a summary you can sanity-check."""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from .chunk import Chunk, chunk_paragraphs
from .config import CHUNKS_PATH, RAW_DIR, ROOT
from .embed import Embedder
from .parse import parse_file
from .store import VectorStore


def build_chunks(raw_dir: Path = RAW_DIR) -> list[Chunk]:
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    chunks: list[Chunk] = []
    for doc in manifest:
        paragraphs = parse_file(raw_dir / doc["path"], doc["type"])
        doc_chunks = chunk_paragraphs(
            paragraphs,
            doc_id=doc["doc_id"],
            title=doc["title"],
            url=doc["url"],
            publisher=doc["publisher"],
            licence=doc["licence"],
        )
        if not doc_chunks:
            print(f"  ! {doc['doc_id']}: no text extracted – check the page layout")
        chunks.extend(doc_chunks)
    return chunks


def write_chunks(chunks: list[Chunk], path: Path = CHUNKS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c.to_dict(), ensure_ascii=False) + "\n")


def write_attribution(raw_dir: Path = RAW_DIR, path: Path = ROOT / "ATTRIBUTION.md") -> None:
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    lines = [
        "# Sources and attribution",
        "",
        "This project indexes the public documents below, each used under the licence shown. "
        "Content is reproduced in chunked form for question answering; it is not endorsed by "
        "the publishers. ASIC material: © Australian Securities & Investments Commission: "
        "Reproduced with permission (CC BY 4.0).",
        "",
        "Documents marked † were downloaded from an Internet Archive snapshot, because "
        "the publisher's site blocks automated downloads; the date is when the snapshot was captured.",
        "",
        "| Document | Publisher | Licence | Retrieved |",
        "| --- | --- | --- | --- |",
    ]
    for d in manifest:
        if d.get("archived_at"):
            retrieved = f"[{d['archived_at'][:10]}]({d['archive_url']}) †"
        else:
            retrieved = d["retrieved_at"][:10]
        lines.append(f"| [{d['title']}]({d['url']}) | {d['publisher']} | {d['licence']} | {retrieved} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def summarise(chunks: list[Chunk]) -> str:
    if not chunks:
        return "No chunks."
    sizes = [c.n_words for c in chunks]
    docs = {c.doc_id for c in chunks}
    q = statistics.quantiles(sizes, n=10) if len(sizes) > 1 else sizes
    return (
        f"{len(chunks)} chunks from {len(docs)} documents. "
        f"Words per chunk: median {statistics.median(sizes):.0f}, "
        f"10th pct {q[0]:.0f}, 90th pct {q[-1]:.0f}, max {max(sizes)}."
    )


def ingest(embedder: Embedder, raw_dir: Path = RAW_DIR, store: VectorStore | None = None) -> list[Chunk]:
    print("Parsing and chunking …")
    chunks = build_chunks(raw_dir)
    write_chunks(chunks)
    print(summarise(chunks))

    print(f"Embedding with {embedder.name} and storing …")
    store = store or VectorStore(embedder)
    store.reset()
    store.add(chunks)
    print(f"Vector store now holds {store.count()} chunks.")
    return chunks
