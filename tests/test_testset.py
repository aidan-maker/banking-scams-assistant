"""The test set file: schema checks, quote matching, and (when the corpus is built) evidence."""

import pytest

from bank_assist.config import CHUNKS_PATH, RAW_DIR
from bank_assist.testset import (
    Evidence,
    TestsetError,
    check_evidence,
    load_chunk_texts,
    load_documents,
    load_testset,
    match_key,
    parse_items,
)

GOOD = {
    "id": "x-01",
    "question": "How long?",
    "category": "answerable",
    "topic": "complaints",
    "answer": "30 days.",
    "key_points": ["30 calendar days"],
    "evidence": [{"doc": "rg", "quote": "no later than 30 calendar days"}],
}


def test_real_testset_is_valid():
    items = load_testset()
    assert len(items) >= 40
    assert {i.category for i in items} >= {"answerable", "partial", "unanswerable", "out_of_scope", "injection"}


def test_schema_problems_are_all_reported_together():
    bad = [
        {**GOOD, "id": "a", "category": "maybe"},
        {**GOOD, "id": "b", "evidence": []},
        {"id": "c", "question": "Hi", "category": "out_of_scope", "topic": "none"},  # no expect
        {**GOOD, "id": "d", "colour": "red"},
        {**GOOD, "id": "d"},
    ]
    with pytest.raises(TestsetError) as e:
        parse_items(bad)
    msg = str(e.value)
    for expected in ("category must be one of", "need evidence", "need expect", "unknown field(s) ['colour']", "duplicate ids: ['d']"):
        assert expected in msg


def test_match_key_ignores_case_spacing_and_quote_styles():
    assert match_key("Don’t  pay\nanyone – ever") == match_key("don't pay anyone - ever")
    ev = Evidence(quote="Don't pay anyone", doc="threat")
    assert ev.found_in("threat", "Hang up. Don’t pay anyone by unusual methods.")
    assert not ev.found_in("other", "Don’t pay anyone by unusual methods.")
    assert Evidence(quote="1800 595 160").found_in("any-doc", "Call 1800 595 160.")


def test_check_evidence_finds_missing_and_split_quotes():
    items = parse_items(
        [
            {**GOOD, "id": "ok"},
            {**GOOD, "id": "missing", "evidence": [{"doc": "rg", "quote": "no later than 90 days"}]},
            {**GOOD, "id": "nodoc", "evidence": [{"doc": "rg999", "quote": "anything"}]},
            {**GOOD, "id": "split", "evidence": [{"doc": "rg", "quote": "complaint. It must"}]},
        ]
    )
    documents = {"rg": "A firm must respond no later than 30 calendar days after the complaint. It must explain."}
    chunks = [("rg", "A firm must respond no later than 30 calendar days after the complaint."), ("rg", "It must explain.")]
    errors, warnings = check_evidence(items, documents, chunks)
    assert len(errors) == 2 and "missing" in errors[0] and "unknown document 'rg999'" in errors[1]
    assert len(warnings) == 1 and warnings[0].startswith("split")


@pytest.mark.skipif(not (RAW_DIR / "manifest.json").exists() or not CHUNKS_PATH.exists(), reason="corpus not built (run fetch and ingest)")
def test_every_evidence_quote_is_in_the_corpus():
    errors, warnings = check_evidence(load_testset(), load_documents(), load_chunk_texts())
    assert errors == []
    assert warnings == []


def test_review_sheet_lists_every_item_by_category():
    from bank_assist.testset import review_sheet

    items = load_testset()
    sheet = review_sheet(items)
    assert all(f"`{i.id}`" in sheet for i in items)
    assert sheet.index("## Answerable") < sheet.index("## Prompt injection")
