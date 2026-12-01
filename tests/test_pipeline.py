"""End-to-end: fixture documents → chunks → Chroma → search, using the test embedder."""

import json
import shutil
from pathlib import Path

from bank_assist.embed import HashEmbedder
from bank_assist.ingest import build_chunks, summarise
from bank_assist.parse import parse_pdf
from bank_assist.store import VectorStore

FIXTURES = Path(__file__).parent / "fixtures"


def _make_pdf(path: Path) -> None:
    """Write a tiny two-page PDF with a running footer, without extra dependencies."""
    pages = [
        "Complaints to your bank. A firm must respond to a standard complaint within 30 calendar days.",
        "If you are unhappy with the response you can complain to AFCA. AFCA is free for consumers.",
    ]
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for i, text in enumerate(pages):
        content = f"BT /F1 11 Tf 50 750 Td ({text}) Tj 0 -20 Td (Regulatory Guide Test) Tj ET"
        objs.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
        content_id = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>"

    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)


def _raw_dir(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    raw.mkdir()
    shutil.copy(FIXTURES / "scam_page.html", raw / "sw-remote.html")
    _make_pdf(raw / "rg-test.pdf")
    manifest = [
        {"doc_id": "sw-remote", "title": "Scamwatch – Remote access scams", "url": "https://x/remote",
         "type": "html", "path": "sw-remote.html", "publisher": "ACCC", "licence": "CC BY 3.0 AU",
         "retrieved_at": "2026-11-27T00:00:00+00:00", "sha256": "x"},
        {"doc_id": "rg-test", "title": "Test RG", "url": "https://x/rg.pdf",
         "type": "pdf", "path": "rg-test.pdf", "publisher": "ASIC", "licence": "CC BY 4.0",
         "retrieved_at": "2026-11-27T00:00:00+00:00", "sha256": "y"},
    ]
    (raw / "manifest.json").write_text(json.dumps(manifest))
    return raw


def test_pdf_pages_are_tracked(tmp_path):
    path = tmp_path / "t.pdf"
    _make_pdf(path)
    paras = parse_pdf(path)
    assert {p.page for p in paras} == {1, 2}
    assert any("30 calendar days" in p.text for p in paras)


def test_build_search_and_cite(tmp_path):
    chunks = build_chunks(_raw_dir(tmp_path))
    assert {c.doc_id for c in chunks} == {"sw-remote", "rg-test"}
    assert "chunks from 2 documents" in summarise(chunks)

    store = VectorStore(HashEmbedder(), path=tmp_path / "chroma", collection="test")
    store.add(chunks)
    assert store.count() == len(chunks)

    top = store.search("how many days does a bank have to respond to a complaint", k=1)[0]
    assert top.title == "Test RG"
    assert top.citation().startswith("Test RG, p. 1")

    top = store.search("caller wants remote access to my computer screen", k=1)[0]
    assert top.title.startswith("Scamwatch")


def test_reset_rebuilds_cleanly(tmp_path):
    chunks = build_chunks(_raw_dir(tmp_path))
    store = VectorStore(HashEmbedder(), path=tmp_path / "chroma", collection="test")
    store.add(chunks)
    store.reset()
    assert store.count() == 0
    store.add(chunks)
    assert store.count() == len(chunks)
