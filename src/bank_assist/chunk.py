"""Pack paragraphs into retrieval-sized chunks.

Rules (see docs/decision-log.md for why):
- Fill a chunk with whole paragraphs up to `chunk_words`.
- Start a fresh chunk at a new heading, unless the current one is still tiny.
- When a chunk is cut only because it is full, the next one repeats the last
  `overlap_words` words, so an answer split across the boundary is not lost.
- Paragraphs longer than a chunk are split at sentence boundaries.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .config import SETTINGS, Settings
from .parse import Paragraph


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    url: str
    heading: str | None
    page_start: int | None
    page_end: int | None
    text: str
    n_words: int
    publisher: str
    licence: str

    def embed_text(self) -> str:
        """Text sent to the embedder: the chunk plus where it came from.

        A paragraph that says "Contact them straight away" is much easier to
        retrieve when the embedder also sees "What to do if you've been scammed".
        """
        context = self.title if not self.heading else f"{self.title} – {self.heading}"
        return f"{context}\n{self.text}"

    def to_dict(self) -> dict:
        return asdict(self)


def _split_long(text: str, max_words: int) -> list[str]:
    """Split one over-long paragraph into pieces of at most max_words."""
    sentences = re.split(r"(?<=[.!?;])\s+", text)
    pieces, buf = [], []
    for s in sentences:
        words = s.split()
        if len(words) > max_words:  # a single enormous "sentence" (e.g. a table)
            if buf:
                pieces.append(" ".join(buf))
                buf = []
            for i in range(0, len(words), max_words):
                pieces.append(" ".join(words[i : i + max_words]))
            continue
        if len(buf) + len(words) > max_words and buf:
            pieces.append(" ".join(buf))
            buf = []
        buf.extend(words)
    if buf:
        pieces.append(" ".join(buf))
    return pieces


def chunk_paragraphs(
    paragraphs: list[Paragraph],
    *,
    doc_id: str,
    title: str,
    url: str,
    publisher: str = "",
    licence: str = "",
    settings: Settings = SETTINGS,
) -> list[Chunk]:
    # Expand over-long paragraphs first so every unit fits in a chunk.
    units: list[Paragraph] = []
    for p in paragraphs:
        if len(p.text.split()) > settings.chunk_words:
            units.extend(Paragraph(t, p.heading, p.page) for t in _split_long(p.text, settings.chunk_words))
        else:
            units.append(p)

    chunks: list[Chunk] = []
    buf: list[Paragraph] = []

    def words_in(ps: list[Paragraph]) -> int:
        return sum(len(p.text.split()) for p in ps)

    def flush() -> None:
        if not buf:
            return
        text = "\n".join(p.text for p in buf)
        pages = [p.page for p in buf if p.page is not None]
        headings = [p.heading for p in buf if p.heading]
        chunks.append(
            Chunk(
                chunk_id=f"{doc_id}::{len(chunks):04d}",
                doc_id=doc_id,
                title=title,
                url=url,
                heading=headings[0] if headings else None,
                page_start=min(pages) if pages else None,
                page_end=max(pages) if pages else None,
                text=text,
                n_words=len(text.split()),
                publisher=publisher,
                licence=licence,
            )
        )

    for unit in units:
        n = len(unit.text.split())
        current = words_in(buf)
        new_heading = bool(buf) and unit.heading != buf[-1].heading

        if buf and new_heading and current >= settings.min_chunk_words:
            flush()
            buf = []
        elif buf and current + n > settings.chunk_words:
            flush()
            # Carry the tail of the previous chunk forward as overlap.
            tail = " ".join(buf[-1].text.split()[-settings.overlap_words :])
            buf = [Paragraph(tail, buf[-1].heading, buf[-1].page)] if settings.overlap_words else []
            if words_in(buf) + n > settings.chunk_words:
                buf = []
        buf.append(unit)

    # A tiny final chunk is merged into the previous one rather than stored alone.
    if buf and chunks and words_in(buf) < settings.min_chunk_words:
        last = chunks.pop()
        tail_pages = [p.page for p in buf if p.page is not None]
        merged_text = last.text + "\n" + "\n".join(p.text for p in buf)
        last.text = merged_text
        last.n_words = len(merged_text.split())
        if tail_pages:
            last.page_end = max([last.page_end or 0, *tail_pages])
        chunks.append(last)
    else:
        flush()
    return chunks
