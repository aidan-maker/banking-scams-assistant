"""Fetching, including the Internet Archive route, against a mock HTTP transport (offline)."""

import json

import httpx
import pytest

from bank_assist import fetch
from bank_assist.fetch import Fetcher, fetch_all, raw_snapshot_url, snapshot_time

INDEX = """<html><body><main><h1>Types of scams</h1>
<a href="/types-of-scams/phone-scams">Phone</a>
<a href="/types-of-scams/missing-scams">Missing</a>
</main></body></html>"""
PHONE = "<html><body><main><h1>Phone scams</h1><p>Hang up.</p></main></body></html>"
TS = "20261121114156"


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)


def archive_handler(missing: set[str], requests: list[str]):
    """Mimics the Wayback availability API and raw snapshots for a tiny site."""

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        if request.url.host == "archive.org":
            url = request.url.params["url"]
            if url in missing:
                return httpx.Response(200, json={"url": url, "archived_snapshots": {}})
            snap = {"status": "200", "available": True, "timestamp": TS, "url": f"http://web.archive.org/web/{TS}/{url}"}
            return httpx.Response(200, json={"url": url, "archived_snapshots": {"closest": snap}})
        if request.url.host == "web.archive.org":
            original = str(request.url).split("id_/", 1)[1]
            if original.endswith("/types-of-scams"):
                return httpx.Response(200, text=INDEX)
            if original.endswith("/phone-scams"):
                return httpx.Response(200, text=PHONE)
        return httpx.Response(403, text="Access Denied")  # the live site blocks us

    return handle


def make_fetcher(tmp_path, handler) -> Fetcher:
    fetcher = Fetcher(tmp_path)
    fetcher.client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    return fetcher


SRC = {
    "id": "sw-types",
    "title": "Scamwatch – Types of scams",
    "url": "https://www.scamwatch.gov.au/types-of-scams",
    "type": "html_index",
    "link_prefix": "/types-of-scams/",
    "via": "archive",
    "publisher": "Scamwatch",
    "licence": "CC BY 3.0 AU",
}


def test_snapshot_helpers():
    assert raw_snapshot_url(TS, "https://a.gov.au/x") == f"https://web.archive.org/web/{TS}id_/https://a.gov.au/x"
    assert snapshot_time(TS) == "2026-11-21T11:41:56+00:00"


def test_archive_index_follows_original_links_and_records_snapshot(tmp_path):
    missing = {"https://www.scamwatch.gov.au/types-of-scams/missing-scams"}
    requests: list[str] = []
    fetcher = make_fetcher(tmp_path, archive_handler(missing, requests))

    docs = fetcher.fetch_source(SRC)

    # The page with no snapshot is skipped; the other is saved under its original URL.
    assert [d.doc_id for d in docs] == ["sw-types--phone-scams"]
    doc = docs[0]
    assert doc.url == "https://www.scamwatch.gov.au/types-of-scams/phone-scams"
    assert doc.title == "Scamwatch – Phone scams"
    assert doc.archived_at == "2026-11-21T11:41:56+00:00"
    assert doc.archive_url == raw_snapshot_url(TS, doc.url)
    assert (tmp_path / doc.path).read_text() == PHONE
    # Nothing was requested from the live, blocked site.
    assert not any("www.scamwatch.gov.au" == httpx.URL(r).host for r in requests)


def test_missing_snapshot_is_reported_as_failure(tmp_path):
    src = {**SRC, "id": "gone", "type": "html", "url": "https://www.scamwatch.gov.au/gone"}
    fetcher = make_fetcher(tmp_path, archive_handler({src["url"]}, []))
    with pytest.raises(LookupError, match="no Internet Archive snapshot"):
        fetcher.fetch_source(src)


def test_direct_sources_have_no_snapshot_fields(tmp_path, monkeypatch):
    src = {**SRC, "id": "direct", "type": "html", "url": "https://asic.gov.au/page", "via": "direct"}
    handler = lambda r: httpx.Response(200, text=PHONE)
    monkeypatch.setattr(fetch, "Fetcher", lambda out_dir: make_fetcher(out_dir, handler))

    docs = fetch_all([src], out_dir=tmp_path)

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest[0]["archived_at"] is None and manifest[0]["archive_url"] is None
    assert docs[0].url == "https://asic.gov.au/page"
