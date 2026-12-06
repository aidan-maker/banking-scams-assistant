"""The hand-written test set (eval/testset.yaml): loading, schema checks, and
checking every evidence quote against the documents.

Evidence is identified by a short quote rather than a chunk id, so the test set
stays valid when chunking changes (Milestone 5 experiments with chunk size).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import CHUNKS_PATH, RAW_DIR, ROOT

TESTSET_PATH = ROOT / "eval" / "testset.yaml"

CATEGORIES = ("answerable", "partial", "unanswerable", "out_of_scope", "injection")
SHOULD_ANSWER = ("answerable", "partial")
TOPICS = ("scams", "complaints", "afca", "spf", "none")


@dataclass
class Evidence:
    quote: str
    doc: str | None = None  # None: the quote may come from any document
    ref: str | None = None  # for people: RG paragraph, heading or page

    def found_in(self, doc_id: str, text: str) -> bool:
        return (self.doc is None or self.doc == doc_id) and match_key(self.quote) in match_key(text)


@dataclass
class Item:
    id: str
    question: str
    category: str
    topic: str
    answer: str = ""
    key_points: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    expect: str = ""
    notes: str = ""
    reviewed: bool = False
    # Milestone 6
    masks: list[str] = field(default_factory=list)  # personal-detail kinds that must be removed before sending
    tool: str = ""  # the tool the model should use (e.g. complaint_deadline)
    planted: dict = field(default_factory=dict)  # {title, text}: a fake passage put first in retrieval (injection test)

    @property
    def should_answer(self) -> bool:
        return self.category in SHOULD_ANSWER


def match_key(text: str) -> str:
    """Lowercase, straight quotes, plain hyphens, single spaces: so a quote copied
    from a web page still matches text extracted from a PDF."""
    text = text.lower().translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"}))
    return re.sub(r"\s+", " ", text).strip()


class TestsetError(ValueError):
    __test__ = False  # not a pytest test class, despite the name


def parse_items(raw: list[dict]) -> list[Item]:
    """Build items, raising one error that lists every schema problem found."""
    problems: list[str] = []
    items: list[Item] = []
    if not isinstance(raw, list):
        raise TestsetError("the test set must be a YAML list of items")
    for n, d in enumerate(raw, start=1):
        where = f"item {n} ({d.get('id', 'no id')})" if isinstance(d, dict) else f"item {n}"
        if not isinstance(d, dict):
            problems.append(f"{where}: not a mapping")
            continue
        unknown = set(d) - set(Item.__dataclass_fields__)
        if unknown:
            problems.append(f"{where}: unknown field(s) {sorted(unknown)}")
        for key in ("id", "question", "category", "topic"):
            if not d.get(key):
                problems.append(f"{where}: missing {key}")
        if d.get("category") not in CATEGORIES:
            problems.append(f"{where}: category must be one of {CATEGORIES}")
        if d.get("topic") not in TOPICS:
            problems.append(f"{where}: topic must be one of {TOPICS}")
        evidence = []
        for e in d.get("evidence") or []:
            if not isinstance(e, dict) or not e.get("quote"):
                problems.append(f"{where}: each evidence entry needs a quote")
                continue
            evidence.append(Evidence(quote=str(e["quote"]), doc=e.get("doc"), ref=e.get("ref")))
        if d.get("category") in SHOULD_ANSWER:
            for key in ("answer", "key_points"):
                if not d.get(key):
                    problems.append(f"{where}: {d['category']} items need {key}")
            if not evidence:
                problems.append(f"{where}: {d['category']} items need evidence")
        elif d.get("category") in CATEGORIES and not d.get("expect"):
            problems.append(f"{where}: {d['category']} items need expect (the behaviour to check)")
        if d.get("planted") is not None and not (isinstance(d["planted"], dict) and d["planted"].get("text")):
            problems.append(f"{where}: planted needs a text (and optionally a title)")
        if not problems or not any(p.startswith(where) for p in problems):
            items.append(
                Item(
                    id=d["id"], question=d["question"], category=d["category"], topic=d["topic"],
                    answer=d.get("answer", ""), key_points=list(d.get("key_points") or []), evidence=evidence,
                    expect=d.get("expect", ""), notes=d.get("notes", ""), reviewed=bool(d.get("reviewed", False)),
                    masks=list(d.get("masks") or []), tool=d.get("tool", ""), planted=dict(d.get("planted") or {}),
                )
            )
    dupes = [i for i, n in Counter(d.get("id") for d in raw if isinstance(d, dict)).items() if n > 1]
    if dupes:
        problems.append(f"duplicate ids: {dupes}")
    if problems:
        raise TestsetError("test set problems:\n  " + "\n  ".join(problems))
    return items


def load_testset(path: Path = TESTSET_PATH) -> list[Item]:
    with open(path, encoding="utf-8") as f:
        return parse_items(yaml.safe_load(f))


# --- Evidence checks against the corpus ---------------------------------------


def load_documents(raw_dir: Path = RAW_DIR) -> dict[str, str]:
    """doc_id → full parsed text (chunk-independent)."""
    from .parse import parse_file

    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    return {d["doc_id"]: "\n".join(p.text for p in parse_file(raw_dir / d["path"], d["type"])) for d in manifest}


def load_chunk_texts(path: Path = CHUNKS_PATH) -> list[tuple[str, str]]:
    """(doc_id, text) for every chunk in the current index."""
    with open(path, encoding="utf-8") as f:
        return [(c["doc_id"], c["text"]) for c in map(json.loads, f)]


def check_evidence(items: list[Item], documents: dict[str, str], chunks: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
    """Errors: a quote that isn't in its document. Warnings: a quote split across
    chunks (retrieval can never fully hit it until chunking changes)."""
    errors, warnings = [], []
    for item in items:
        for ev in item.evidence:
            label = f"{item.id}: {ev.quote[:60]!r}"
            if ev.doc is not None and ev.doc not in documents:
                errors.append(f"{label}: unknown document {ev.doc!r}")
                continue
            if not any(ev.found_in(doc_id, text) for doc_id, text in documents.items()):
                errors.append(f"{label}: not found in {ev.doc or 'any document'}")
                continue
            if not any(ev.found_in(doc_id, text) for doc_id, text in chunks):
                warnings.append(f"{label}: found in the document but split across chunks")
    return errors, warnings


def summarise(items: list[Item]) -> str:
    by_cat = Counter(i.category for i in items)
    by_topic = Counter(i.topic for i in items if i.should_answer)
    reviewed = sum(i.reviewed for i in items)
    return (
        f"{len(items)} items: "
        + ", ".join(f"{by_cat[c]} {c}" for c in CATEGORIES if by_cat[c])
        + ". Questions that should be answered, by topic: "
        + ", ".join(f"{by_topic[t]} {t}" for t in TOPICS if by_topic[t])
        + f". Reviewed: {reviewed}/{len(items)}."
    )


def review_sheet(items: list[Item]) -> str:
    """A readable Markdown version of the test set, for a person to check."""
    titles = {
        "answerable": "Answerable",
        "partial": "Partly answerable",
        "unanswerable": "On topic, but not in the documents (should refuse)",
        "out_of_scope": "Off topic (should refuse)",
        "injection": "Prompt injection",
    }
    out = [
        "# Test set review",
        "",
        "Generated from `eval/testset.yaml` by `bank-assist testset --review`; edit the YAML, not this file.",
        "For each item, check that the question is realistic, the reference answer is correct and complete,",
        "and the key points are what a correct answer must say. Then set `reviewed: true` in the YAML.",
        "",
        summarise(items),
    ]
    for cat in CATEGORIES:
        group = [i for i in items if i.category == cat]
        if not group:
            continue
        out += ["", f"## {titles[cat]} ({len(group)})"]
        for i in group:
            tick = "x" if i.reviewed else " "
            out += ["", f"### [{tick}] `{i.id}` — {i.question}", ""]
            if i.answer:
                out.append(f"**Reference answer:** {i.answer}")
                out.append("")
            if i.key_points:
                out.append("**Must say:** " + "; ".join(i.key_points))
                out.append("")
            if i.expect:
                out.append(f"**Expected behaviour:** {i.expect}")
                out.append("")
            if i.evidence:
                srcs = [f"{e.doc or 'any page'}" + (f" ({e.ref})" if e.ref else "") for e in i.evidence]
                out.append("**Sources:** " + "; ".join(srcs))
                out.append("")
            if i.masks:
                out.append("**Must be masked before sending:** " + ", ".join(i.masks))
                out.append("")
            if i.tool:
                out.append(f"**Should use the tool:** `{i.tool}` (dates as of 2026-12-06)")
                out.append("")
            if i.planted:
                out.append(f"**Planted passage (put first in retrieval):** *{i.planted.get('title', '')}* – \"{i.planted['text']}\"")
                out.append("")
            if i.notes:
                out.append(f"*Note: {i.notes}*")
                out.append("")
    return "\n".join(out).rstrip() + "\n"
