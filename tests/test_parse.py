from pathlib import Path

from bank_assist.fetch import first_pdf_link, links_with_prefix, page_title
from bank_assist.parse import parse_html

FIXTURE = (Path(__file__).parent / "fixtures" / "scam_page.html").read_text()
BASE = "https://www.scamwatch.gov.au/types-of-scams/remote-access-scams"


def test_drops_page_furniture():
    text = " ".join(p.text for p in parse_html(FIXTURE))
    assert "tracking" not in text
    assert "Skip to content" not in text
    assert "About us" not in text  # nav
    assert "Copyright notice" not in text  # footer


def test_keeps_headings_as_context():
    paras = parse_html(FIXTURE)
    by_text = {p.text: p.heading for p in paras}
    assert by_text["Hang up. Never give remote access to someone who contacts you out of the blue."] == "Protect yourself"
    assert paras[0].heading == "Remote access scams"


def test_list_items_once_even_with_nested_paragraph():
    texts = [p.text for p in parse_html(FIXTURE)]
    matches = [t for t in texts if "download an app" in t]
    assert matches == ["- The caller asks you to download an app that lets them control your screen."]


def test_link_discovery_dedupes_and_stays_on_site():
    links = links_with_prefix(FIXTURE, BASE, "/types-of-scams/")
    assert links == [
        "https://www.scamwatch.gov.au/types-of-scams/phishing-scams",
        "https://www.scamwatch.gov.au/types-of-scams/romance-scams",
    ]


def test_pdf_link_and_title():
    assert first_pdf_link(FIXTURE, BASE, "rg271").endswith("/media/rg271-published-2-september-2021.pdf")
    assert first_pdf_link(FIXTURE, BASE, "rg999") is None
    assert page_title(FIXTURE, "fallback") == "Remote access scams"
