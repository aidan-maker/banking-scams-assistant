"""Structure-aware parsing: regulatory guide paragraphs, PDF clean-up, transcripts, nested lists."""

from bank_assist.chunk import chunk_paragraphs
from bank_assist.config import Settings
from bank_assist.parse import _is_regulatory_guide, _join_lines, _parse_regulatory_guide, normalise, parse_html
from bank_assist.store import Hit


def rg_pages() -> list[list[str]]:
    """A miniature regulatory guide, as lines per page (headers already removed)."""
    numbered = [f"RG 999.{n} Filler paragraph number {n} about complaints." for n in range(3, 25)]
    return [
        ["REGULATORY GUIDE 999 Test guide", "About this guide", "This guide is for testing."],
        ["About ASIC regulatory documents", "Regulatory guides: give guidance to regulated entities by:"],
        ["Contents", "A Overview ........ 4"],
        [
            "A Overview",
            "Key points",
            "Firms must have an IDR procedure.",
            "Maximum timeframes",
            "When a response is due",
            "Enforceable paragraphs: RG 999.1–RG 999.2",
            "(including note)",
            "RG 999.1 A firm must respond no later than 30 calendar days after",
            "receiving the complaint. Exceptions apply: see",
            "RG 999.86 and RG 999.91 for credit complaints.",
            "RG 999.2 Different timeframes apply to:",
            "(a) trustees; and",
            "(b) credit providers.",
            "Table 1: Timeframes",
            "Standard complaints 30 days RG 999.1",
            *numbered[:2],
        ],
        ["No charges", *numbered[2:], "Related information", "Headnotes", "AFCA, complaints"],
    ]


def test_detects_regulatory_guide():
    assert _is_regulatory_guide(rg_pages())
    assert not _is_regulatory_guide([["Just some text.", "RG 999.1 One mention."]])


def test_numbered_paragraphs_headings_and_tables():
    paras = _parse_regulatory_guide(rg_pages())
    by_ref = {p.ref: p for p in paras if p.ref}

    # Every paragraph found once, in order; a cross-reference at line start is not a new paragraph.
    assert list(by_ref) == [f"RG 999.{n}" for n in range(1, 25)]
    assert "RG 999.86 and RG 999.91" in by_ref["RG 999.1"].text

    # Stacked headings are joined; the "Enforceable paragraphs" note and its wrapped line are dropped.
    assert by_ref["RG 999.1"].heading == "Maximum timeframes › When a response is due"
    assert "Enforceable" not in by_ref["RG 999.1"].text and "(including note)" not in by_ref["RG 999.1"].text
    assert by_ref["RG 999.1"].page == 4

    # List items keep their own lines.
    assert by_ref["RG 999.2"].text == "Different timeframes apply to:\n(a) trustees; and\n(b) credit providers."

    # A table is its own unnumbered paragraph, and the section heading returns after it.
    table = next(p for p in paras if p.heading == "Table 1: Timeframes")
    assert table.ref is None and "Standard complaints" in table.text
    assert by_ref["RG 999.3"].heading == "Maximum timeframes › When a response is due"

    # Section headings with "Key points", and a heading found across a page break.
    assert any(p.heading == "A Overview › Key points" for p in paras)
    assert by_ref["RG 999.5"].heading == "No charges"


def test_front_and_back_matter_dropped():
    text = " ".join(p.text for p in _parse_regulatory_guide(rg_pages()))
    assert "This guide is for testing." in text  # page 1 summary is kept
    assert "give guidance to regulated entities" not in text
    assert "........" not in text
    assert "Headnotes" not in text and "AFCA, complaints" not in text


def test_chunks_carry_refs_and_cut_cleanly_between_paragraphs():
    paras = _parse_regulatory_guide(rg_pages())
    small = Settings(chunk_words=40, overlap_words=10, min_chunk_words=5)
    chunks = chunk_paragraphs(paras, doc_id="rg", title="RG 999", url="u", settings=small)
    numbered = [c for c in chunks if c.heading == "No charges"]
    assert len(numbered) > 1
    for a, b in zip(numbered, numbered[1:]):
        assert b.ref_start != a.ref_end  # no paragraph is split across, so no overlap
        assert not b.text.startswith(a.text.split()[-1])


def test_citation_prefers_paragraph_numbers():
    hit = Hit("id", 1.0, "t", "ASIC RG 271", "u", "H", 21, 22, "RG 271.56", "RG 271.60")
    assert hit.citation() == "ASIC RG 271, RG 271.56–271.60 (pp. 21–22)"
    hit = Hit("id", 1.0, "t", "ASIC RG 271", "u", "H", 39, 39, "RG 271.141", "RG 271.141")
    assert hit.citation() == "ASIC RG 271, RG 271.141 (p. 39)"
    assert Hit("id", 1.0, "t", "Scamwatch", "u", "Signs", None, None).citation() == "Scamwatch › Signs"


def test_pdf_symbol_font_bullets_become_list_items():
    assert normalise(" explaining how ASIC interprets") == "• explaining how ASIC interprets"
    assert _join_lines(["Guides:", "• one", "• two that wraps", "onto a second line"]) == (
        "Guides:\n- one\n- two that wraps onto a second line"
    )


def test_nested_list_items_stay_separate():
    html = """<main><h2>Warning signs</h2><ul>
      <li>The caller asks for:<ul><li>your password</li><li>a one-time code</li></ul></li>
      <li>They want remote access</li></ul></main>"""
    assert [p.text for p in parse_html(html)] == [
        "- The caller asks for:",
        "  - your password",
        "  - a one-time code",
        "- They want remote access",
    ]


def test_video_transcript_keeps_section_heading():
    html = """<main><h2>Bank impersonation scams</h2><p>Scammers pretend to be your bank.</p>
      <div class="card panel"><div class="panel-heading"><a><h3>Show transcript</h3></a></div>
        <div class="panel-collapse"><p>Ashley gets a text that looks like it is from his bank.</p></div></div>
      <p>Hang up and call your bank.</p><h2>Protect yourself</h2><p>Never share codes.</p></main>"""
    headings = {p.text: p.heading for p in parse_html(html)}
    assert headings["Ashley gets a text that looks like it is from his bank."] == (
        "Bank impersonation scams – video transcript"
    )
    assert headings["Hang up and call your bank."] == "Bank impersonation scams"
    assert headings["Never share codes."] == "Protect yourself"
