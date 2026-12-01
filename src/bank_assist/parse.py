"""Turn raw HTML and PDF files into clean paragraphs that keep their context.

Each paragraph remembers the heading it sat under (HTML) or the page it came
from (PDF), so answers can cite something more specific than a whole document.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup, Tag
from pypdf import PdfReader

# Page furniture that never contains answer content.
DROP_TAGS = ["script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "button", "iframe"]
DROP_CLASS_HINTS = ("breadcrumb", "skip-link", "visually-hidden", "sr-only", "share", "feedback", "menu")
HEADINGS = {"h1", "h2", "h3", "h4"}
BLOCKS = {"p", "li", "dt", "dd", "blockquote", "td", "th", "figcaption"}


@dataclass
class Paragraph:
    text: str
    heading: str | None = None
    page: int | None = None


def normalise(text: str) -> str:
    text = text.replace(" ", " ").replace("­", "")
    return re.sub(r"\s+", " ", text).strip()


def _is_furniture(tag: Tag) -> bool:
    if tag.attrs is None:
        return False
    classes = " ".join(tag.get("class", [])).lower()
    ident = (tag.get("id") or "").lower()
    return any(h in classes or h in ident for h in DROP_CLASS_HINTS)


def parse_html(html: str) -> list[Paragraph]:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(DROP_TAGS):
        t.decompose()
    for t in soup.find_all(_is_furniture):
        t.decompose()

    root = soup.find("main") or soup.find(attrs={"role": "main"}) or soup.find("article") or soup.body or soup

    paragraphs: list[Paragraph] = []
    heading: str | None = None
    for el in root.find_all(list(HEADINGS | BLOCKS)):
        # Skip blocks nested in another block we already take (e.g. <p> inside <li>).
        if el.find_parent(list(BLOCKS)) is not None:
            continue
        text = normalise(el.get_text(" ", strip=True))
        if not text:
            continue
        if el.name in HEADINGS:
            heading = text
            continue
        if el.name == "li":
            text = f"- {text}"
        paragraphs.append(Paragraph(text=text, heading=heading))
    return paragraphs


def _repeated_lines(pages: list[list[str]], threshold: float = 0.5) -> set[str]:
    """Lines that appear on most pages are running headers/footers."""
    if len(pages) < 4:
        return set()
    counts = Counter(line for lines in pages for line in set(lines))
    return {line for line, n in counts.items() if n / len(pages) >= threshold}


def _strip_page_number(line: str) -> str:
    # e.g. "© Australian Securities and Investments Commission September 2021 Page 12"
    return re.sub(r"\bPage \d+\b", "", line).strip()


def parse_pdf(path: Path) -> list[Paragraph]:
    reader = PdfReader(str(path))
    pages = []
    for page in reader.pages:
        raw = page.extract_text() or ""
        pages.append([_strip_page_number(normalise(l)) for l in raw.splitlines() if normalise(l)])

    furniture = _repeated_lines(pages)
    paragraphs: list[Paragraph] = []
    for page_no, lines in enumerate(pages, start=1):
        body = [l for l in lines if l and l not in furniture]
        # Join lines into paragraphs: a line ending a sentence closes the paragraph.
        buf: list[str] = []
        for line in body:
            if buf and buf[-1].endswith("-") and not buf[-1].endswith(" -"):
                buf[-1] = buf[-1][:-1] + line  # re-join hyphenated words
            else:
                buf.append(line)
            if re.search(r"[.:;?!]$", line) and len(" ".join(buf).split()) >= 8:
                paragraphs.append(Paragraph(text=" ".join(buf), page=page_no))
                buf = []
        if buf:
            paragraphs.append(Paragraph(text=" ".join(buf), page=page_no))
    return paragraphs


def parse_file(path: Path, kind: str) -> list[Paragraph]:
    if kind == "pdf":
        return parse_pdf(path)
    if kind == "html":
        return parse_html(path.read_text(encoding="utf-8", errors="replace"))
    raise ValueError(f"unknown document type: {kind}")
