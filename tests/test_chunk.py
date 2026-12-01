from bank_assist.chunk import chunk_paragraphs
from bank_assist.config import Settings
from bank_assist.parse import Paragraph

SMALL = Settings(chunk_words=50, overlap_words=10, min_chunk_words=8)


def words(n: int, tag: str) -> str:
    return " ".join(f"{tag}{i}" for i in range(n))


def make(paras, settings=SMALL):
    return chunk_paragraphs(paras, doc_id="d", title="Doc", url="u", settings=settings)


def test_chunks_respect_size_limit():
    paras = [Paragraph(words(20, f"p{i}w"), heading="H") for i in range(10)]
    chunks = make(paras)
    assert len(chunks) > 1
    assert all(c.n_words <= SMALL.chunk_words for c in chunks)


def test_no_text_lost():
    paras = [Paragraph(words(20, f"p{i}w"), heading="H") for i in range(10)]
    joined = " ".join(c.text for c in make(paras))
    for p in paras:
        for w in p.text.split():
            assert w in joined


def test_overlap_when_cut_for_size():
    paras = [Paragraph(words(30, f"p{i}w"), heading="H") for i in range(3)]
    a, b = make(paras)[:2]
    tail = a.text.split()[-SMALL.overlap_words:]
    assert b.text.split()[: SMALL.overlap_words] == tail


def test_new_heading_starts_new_chunk_without_overlap():
    paras = [Paragraph(words(20, "a"), heading="First"), Paragraph(words(20, "b"), heading="Second")]
    a, b = make(paras)
    assert a.heading == "First" and b.heading == "Second"
    assert "a0" not in b.text


def test_tiny_section_is_not_split_off():
    paras = [Paragraph("Too short.", heading="Intro"), Paragraph(words(20, "b"), heading="Body")]
    chunks = make(paras)
    assert len(chunks) == 1
    assert chunks[0].text.startswith("Too short.")


def test_long_paragraph_split_at_sentences():
    sentence = "This is a sentence of exactly ten words in total here."
    para = Paragraph(" ".join([sentence] * 12), heading="H")
    chunks = make([para])
    assert len(chunks) >= 3
    assert all(c.n_words <= SMALL.chunk_words for c in chunks)


def test_page_range_and_ids():
    paras = [Paragraph(words(30, f"p{i}w"), page=i + 1) for i in range(4)]
    chunks = make(paras)
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 4
    assert [c.chunk_id for c in chunks] == [f"d::{i:04d}" for i in range(len(chunks))]


def test_embed_text_includes_context():
    c = make([Paragraph(words(20, "x"), heading="Warning signs")])[0]
    assert c.embed_text().startswith("Doc – Warning signs\n")
