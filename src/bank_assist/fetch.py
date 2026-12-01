"""Download the document set listed in sources.yaml into data/raw/.

Raw files are not committed to git: anyone can rebuild the corpus from the
manifest, and the repo only redistributes the chunked text with attribution.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
import yaml
from bs4 import BeautifulSoup

from .config import RAW_DIR, SOURCES_PATH

USER_AGENT = "bank-assist/0.1 (portfolio project; polite single-request crawler)"
DELAY_SECONDS = 1.0  # be gentle with government sites


@dataclass
class FetchedDoc:
    doc_id: str
    title: str
    url: str
    type: str  # "html" or "pdf"
    path: str  # relative to RAW_DIR
    publisher: str
    licence: str
    retrieved_at: str
    sha256: str


def load_sources(path: Path = SOURCES_PATH) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)["sources"]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def links_with_prefix(html: str, base_url: str, prefix: str) -> list[str]:
    """Absolute URLs of same-site links whose path starts with `prefix`, in page order."""
    soup = BeautifulSoup(html, "html.parser")
    host = urlparse(base_url).netloc
    self_url = base_url.split("#")[0].split("?")[0].rstrip("/")
    seen: dict[str, None] = {}
    for a in soup.find_all("a", href=True):
        url = urljoin(base_url, a["href"]).split("#")[0].split("?")[0].rstrip("/")
        parsed = urlparse(url)
        if url == self_url:  # skip-links and anchors point back at the page itself
            continue
        if parsed.netloc == host and parsed.path.startswith(prefix) and parsed.path.rstrip("/") != prefix.rstrip("/"):
            seen.setdefault(url, None)
    return list(seen)


def first_pdf_link(html: str, base_url: str, contains: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        url = urljoin(base_url, a["href"])
        if ".pdf" in url.lower() and contains.lower() in url.lower():
            return url
    return None


def page_title(html: str, fallback: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    return h1.get_text(" ", strip=True) if h1 else fallback


class Fetcher:
    def __init__(self, out_dir: Path = RAW_DIR):
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=30
        )

    def get(self, url: str) -> httpx.Response:
        time.sleep(DELAY_SECONDS)
        resp = self.client.get(url)
        resp.raise_for_status()
        return resp

    def save(self, src: dict, doc_id: str, title: str, url: str, kind: str, content: bytes) -> FetchedDoc:
        filename = f"{doc_id}.{kind}"
        (self.out_dir / filename).write_bytes(content)
        return FetchedDoc(
            doc_id=doc_id,
            title=title,
            url=url,
            type=kind,
            path=filename,
            publisher=src["publisher"],
            licence=src["licence"],
            retrieved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            sha256=hashlib.sha256(content).hexdigest(),
        )

    def fetch_source(self, src: dict) -> list[FetchedDoc]:
        kind = src["type"]
        resp = self.get(src["url"])

        if kind == "pdf":
            return [self.save(src, src["id"], src["title"], src["url"], "pdf", resp.content)]

        if kind == "html" and src.get("follow_pdf"):
            pdf_url = first_pdf_link(resp.text, src["url"], src["follow_pdf"])
            if not pdf_url:
                raise ValueError(f"no PDF link containing '{src['follow_pdf']}' on {src['url']}")
            pdf = self.get(pdf_url)
            return [self.save(src, src["id"], src["title"], pdf_url, "pdf", pdf.content)]

        if kind == "html":
            return [self.save(src, src["id"], src["title"], src["url"], "html", resp.content)]

        if kind == "html_index":
            docs = []
            for url in links_with_prefix(resp.text, src["url"], src["link_prefix"]):
                try:
                    page = self.get(url)
                except httpx.HTTPError as e:
                    print(f"  ! skipped {url}: {e}")
                    continue
                slug = slugify(urlparse(url).path.rsplit("/", 1)[-1])
                title = f"Scamwatch – {page_title(page.text, slug)}"
                docs.append(self.save(src, f"{src['id']}--{slug}", title, url, "html", page.content))
            return docs

        raise ValueError(f"unknown source type: {kind}")


def fetch_all(sources: list[dict] | None = None, out_dir: Path = RAW_DIR) -> list[FetchedDoc]:
    sources = sources if sources is not None else load_sources()
    fetcher = Fetcher(out_dir)
    docs: list[FetchedDoc] = []
    failures: list[str] = []
    for src in sources:
        print(f"Fetching {src['id']} …")
        try:
            got = fetcher.fetch_source(src)
            docs.extend(got)
            print(f"  ok: {len(got)} document(s)")
        except Exception as e:  # keep going; report at the end
            failures.append(f"{src['id']}: {e}")
            print(f"  ! failed: {e}")

    (out_dir / "manifest.json").write_text(
        json.dumps([asdict(d) for d in docs], indent=2), encoding="utf-8"
    )
    print(f"\nFetched {len(docs)} documents into {out_dir}")
    if failures:
        print("Failures (fix the URL in sources.yaml and re-run):")
        for f in failures:
            print(f"  - {f}")
    return docs
