"""Turn raw HTML and PDF files into clean paragraphs that keep their context.

Each paragraph remembers the heading it sat under and, for PDFs, the page it
came from, so answers can cite something more specific than a whole document.
ASIC regulatory guides go further: every paragraph there is numbered
("RG 271.56"), and those numbers are kept so answers can cite them exactly.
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
LISTS = ["ul", "ol"]
# Headings that are interface labels, not topics: the paragraphs under them are a
# video transcript, which belongs to the section the video sits in.
TRANSCRIPT_LABEL = re.compile(r"^(show|hide|view|read)?\s*(the\s+)?(video\s+)?transcript$", re.I)

# Legal notices that answer no question but match many weakly.
BOILERPLATE = re.compile(
    r"©|this work is copyright|it may contain generalisations|guarantees regarding the accuracy", re.I
)


@dataclass
class Paragraph:
    text: str
    heading: str | None = None
    page: int | None = None
    ref: str | None = None  # numbered paragraph, e.g. "RG 271.56"


# PDF fonts map some symbols to Unicode's private use area.  is a bullet
# (Wingdings via Symbol); the rest are table rules and decorations.
_PRIVATE_USE = re.compile(r"[-]")


def normalise(text: str) -> str:
    text = text.replace(" ", " ").replace("­", "").replace("", "•")
    text = _PRIVATE_USE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


# --- HTML -------------------------------------------------------------------


def _is_furniture(tag: Tag) -> bool:
    if tag.attrs is None:
        return False
    classes = " ".join(tag.get("class", [])).lower()
    ident = (tag.get("id") or "").lower()
    return any(h in classes or h in ident for h in DROP_CLASS_HINTS)


def _is_collapsible_box(tag: Tag) -> bool:
    """The whole show/hide box (Bootstrap card or panel), not just its header."""
    return bool({"card", "panel", "accordion-item"} & set(tag.get("class") or []))


def _own_text(el: Tag) -> str:
    """Text of an element without the lists nested inside it (those are emitted separately)."""
    if el.find(LISTS) is None:
        return el.get_text(" ", strip=True)
    parts = []
    for node in el.descendants:
        if isinstance(node, str) and not any(p.name in LISTS for p in node.parents if p is not el and el in p.parents):
            parts.append(node)
    return " ".join(s.strip() for s in parts if s.strip())


def _list_depth(el: Tag) -> int:
    return len(el.find_parents("li"))


def parse_html(html: str) -> list[Paragraph]:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(DROP_TAGS):
        t.decompose()
    for t in soup.find_all(_is_furniture):
        t.decompose()

    root = soup.find("main") or soup.find(attrs={"role": "main"}) or soup.find("article") or soup.body or soup

    paragraphs: list[Paragraph] = []
    heading: str | None = None
    transcript_panel: Tag | None = None  # the collapsible box holding a transcript
    for el in root.find_all(list(HEADINGS | BLOCKS)):
        # Skip blocks nested in another block we already take (e.g. <p> inside <li>),
        # but not list items inside list items: each nested item is its own line.
        parent_block = el.find_parent(list(BLOCKS))
        if parent_block is not None and not (el.name == "li" and parent_block.name == "li"):
            continue
        text = normalise(_own_text(el) if el.name == "li" else el.get_text(" ", strip=True))
        if not text:
            continue
        if el.name in HEADINGS:
            if TRANSCRIPT_LABEL.match(text):
                transcript_panel = el.find_parent(_is_collapsible_box) or el.parent
            else:
                heading = text
            continue
        if el.name == "li":
            text = "  " * _list_depth(el) + f"- {text}"
        para_heading = heading
        if transcript_panel is not None and transcript_panel in el.parents:
            para_heading = f"{heading} – video transcript" if heading else "Video transcript"
        paragraphs.append(Paragraph(text=text, heading=para_heading))
    return paragraphs


# --- PDF --------------------------------------------------------------------


def _repeated_lines(pages: list[list[str]], threshold: float = 0.5) -> set[str]:
    """Lines that appear on most pages are running headers/footers."""
    if len(pages) < 4:
        return set()
    counts = Counter(line for lines in pages for line in set(lines))
    return {line for line, n in counts.items() if n / len(pages) >= threshold}


def _strip_page_number(line: str) -> str:
    # e.g. "© Australian Securities and Investments Commission September 2021 Page 12"
    return re.sub(r"\bPage \d+\b", "", line).strip()


def _pdf_pages(path: Path) -> list[list[str]]:
    """Each page's lines, normalised, with running headers and footers removed."""
    reader = PdfReader(str(path))
    pages = []
    for page in reader.pages:
        raw = page.extract_text() or ""
        pages.append([_strip_page_number(normalise(l)) for l in raw.splitlines() if normalise(l)])
    furniture = _repeated_lines(pages)
    return [[l for l in lines if l and l not in furniture] for lines in pages]


def _join_lines(lines: list[str]) -> str:
    """Join wrapped lines; re-join hyphenated words; keep list items on their own line."""
    out: list[str] = []
    for line in lines:
        if out and out[-1].endswith("-") and not out[-1].endswith(" -"):
            out[-1] = out[-1][:-1] + line
        elif out and not re.match(r"^(\([a-z]{1,4}\)|\([ivx]+\)|•|Note:|Example)", line):
            out[-1] += " " + line
        else:
            out.append(line)
    return "\n".join(l.replace("• ", "- ", 1) if l.startswith("•") else l for l in out)


def parse_pdf(path: Path) -> list[Paragraph]:
    pages = _pdf_pages(path)
    if _is_regulatory_guide(pages):
        return _parse_regulatory_guide(pages)

    paragraphs: list[Paragraph] = []
    for page_no, lines in enumerate(pages, start=1):
        # Join lines into paragraphs: a line ending a sentence closes the paragraph.
        buf: list[str] = []
        for line in lines:
            buf.append(line)
            if re.search(r"[.:;?!]$", line) and len(" ".join(buf).split()) >= 8:
                paragraphs.append(Paragraph(text=_join_lines(buf), page=page_no))
                buf = []
        if buf:
            paragraphs.append(Paragraph(text=_join_lines(buf), page=page_no))
    return [p for p in paragraphs if not BOILERPLATE.search(p.text)]


# --- ASIC regulatory guides -------------------------------------------------
#
# Every paragraph of a regulatory guide starts on a new line with its number
# ("RG 271.56 A financial firm must …"). Section headings are short lines just
# before a numbered paragraph, an "Enforceable paragraph(s): …" note, or a
# "Key points" box. Tables start with "Table N:".

RG_MARKER = re.compile(r"^(RG \d+)\.(\d+) (?=[A-Z‘“'(])")
ENFORCEABLE = re.compile(r"^Enforceable paragraphs?:")
TABLE = re.compile(r"^Table \d+:")
BOILERPLATE_PAGE = {"About ASIC regulatory documents", "Contents"}
BACK_MATTER = "Related information"


def _is_regulatory_guide(pages: list[list[str]]) -> bool:
    return sum(bool(RG_MARKER.match(l)) for lines in pages for l in lines) >= 20


def _heading_candidate(line: str) -> bool:
    return (
        len(line.split()) <= 12
        and line[:1].isupper()
        and not re.search(r"[.,;:)–-]$", line)
        and not re.match(r"^(RG \d|Note|Table \d|Example|Enforceable)", line)
        and not re.search(r"\bRG \d+\.\d+", line)  # table rows cite paragraphs; headings never do
    )


def _parse_regulatory_guide(pages: list[list[str]]) -> list[Paragraph]:
    lines: list[tuple[int, str]] = []
    for page_no, page in enumerate(pages, start=1):
        if BOILERPLATE_PAGE & set(page):
            continue  # ASIC's standard "types of documents" page, and the contents
        if BACK_MATTER in page:
            lines.extend((page_no, l) for l in page[: page.index(BACK_MATTER)])
            break  # headnotes and lists of related guides and legislation
        lines.extend((page_no, l) for l in page)

    guide = Counter(m.group(1) for _, l in lines if (m := RG_MARKER.match(l))).most_common(1)[0][0]

    paragraphs: list[Paragraph] = []
    heading: str | None = None
    section_heading: str | None = None  # restored after a table ends
    buf: list[str] = []
    ref: str | None = None
    page: int | None = None
    last_num = 0
    skipping = False  # inside an "Enforceable paragraphs: …" note

    def marker(line: str) -> re.Match | None:
        # Cross-references can also start a line ("RG 271.86 and RG 271.91 …"),
        # so a real paragraph must be in this guide and later than the last one.
        m = RG_MARKER.match(line)
        return m if m and m.group(1) == guide and int(m.group(2)) > last_num else None

    def anchors_heading(line: str) -> bool:
        return bool(marker(line) or ENFORCEABLE.match(line) or line in ("Key points", "Key terms"))

    def flush() -> None:
        nonlocal buf
        if buf:
            paragraphs.append(Paragraph(text=_join_lines(buf), heading=heading, page=page, ref=ref))
        buf = []

    i = 0
    while i < len(lines):
        page_no, line = lines[i]

        if m := marker(line):
            flush()
            if section_heading is not None:  # a table ended
                heading, section_heading = section_heading, None
            ref, page, last_num, skipping = f"{guide}.{m.group(2)}", page_no, int(m.group(2)), False
            buf = [line[m.end():]]
            i += 1
            continue

        if ENFORCEABLE.match(line):
            flush()
            skipping = True  # its wrapped continuation lines are skipped too
            i += 1
            continue

        if line in ("Key points", "Key terms"):
            flush()
            heading, ref, page = (f"{heading} › {line}" if line == "Key points" and heading else line), None, page_no
            skipping = False
            i += 1
            continue

        if _heading_candidate(line):
            # Up to three stacked heading lines, e.g. "Maximum timeframes …" over
            # "When an IDR response must be provided by", then an anchor line.
            j = i
            while j < len(lines) and j - i < 3 and _heading_candidate(lines[j][1]) and not anchors_heading(lines[j][1]):
                j += 1
            if j > i and j < len(lines) and anchors_heading(lines[j][1]):
                flush()
                heading = " › ".join(l for _, l in lines[i:j])
                section_heading, ref, skipping = None, None, False
                i = j
                continue

        if TABLE.match(line):
            flush()
            section_heading = section_heading or heading
            heading, ref, page, skipping = line, None, page_no, False
            i += 1
            continue

        if not skipping:
            if not buf:
                page = page_no
            buf.append(line)
        i += 1

    flush()
    return [p for p in paragraphs if p.text.strip()]


def parse_file(path: Path, kind: str) -> list[Paragraph]:
    if kind == "pdf":
        return parse_pdf(path)
    if kind == "html":
        return parse_html(path.read_text(encoding="utf-8", errors="replace"))
    raise ValueError(f"unknown document type: {kind}")
