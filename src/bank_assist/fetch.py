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

# Some publishers (Scamwatch, ACCC) block all non-browser clients at their CDN.
# Sources marked `via: archive` are fetched from the Internet Archive instead.
ARCHIVE_LOOKUP = "https://archive.org/wayback/available"
ARCHIVE_DELAY_SECONDS = 2.0  # the Archive asks automated clients to go slowly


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
    # Set only for documents fetched through the Internet Archive.
    archived_at: str | None = None  # capture time of the snapshot (ISO 8601, UTC)
    archive_url: str | None = None  # the snapshot that was downloaded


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


def raw_snapshot_url(timestamp: str, url: str) -> str:
    """Wayback URL for the page exactly as captured: the `id_` flag skips the
    Archive's toolbar and link rewriting, so the HTML parses like the original."""
    return f"https://web.archive.org/web/{timestamp}id_/{url}"


def snapshot_time(timestamp: str) -> str:
    """Wayback timestamp (YYYYMMDDhhmmss) → ISO 8601 UTC."""
    return datetime.strptime(timestamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).isoformat()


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

    def get(self, url: str, via: str = "direct") -> httpx.Response:
        """GET `url`, from the publisher or (via="archive") from its latest Internet
        Archive snapshot. The response's `snapshot` extension holds the capture info."""
        if via == "archive":
            return self._get_archived(url)
        if via != "direct":
            raise ValueError(f"unknown via: {via}")
        time.sleep(DELAY_SECONDS)
        resp = self.client.get(url)
        resp.raise_for_status()
        return resp

    def _get_archived(self, url: str, attempts: int = 3) -> httpx.Response:
        # The availability API occasionally returns no snapshot under load, so retry.
        closest = None
        for attempt in range(attempts):
            time.sleep(ARCHIVE_DELAY_SECONDS * (attempt + 1))
            lookup = self.client.get(ARCHIVE_LOOKUP, params={"url": url})
            lookup.raise_for_status()
            closest = lookup.json().get("archived_snapshots", {}).get("closest")
            if closest and closest.get("available") and closest.get("status") == "200":
                break
            closest = None
        if not closest:
            raise LookupError(f"no Internet Archive snapshot of {url}")

        snapshot = raw_snapshot_url(closest["timestamp"], url)
        time.sleep(ARCHIVE_DELAY_SECONDS)
        resp = self.client.get(snapshot)
        resp.raise_for_status()
        resp.extensions["snapshot"] = {"archived_at": snapshot_time(closest["timestamp"]), "archive_url": snapshot}
        return resp

    def save(
        self, src: dict, doc_id: str, title: str, url: str, kind: str, content: bytes, snapshot: dict | None = None
    ) -> FetchedDoc:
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
            **(snapshot or {}),
        )

    def fetch_source(self, src: dict) -> list[FetchedDoc]:
        kind = src["type"]
        via = src.get("via", "direct")
        resp = self.get(src["url"], via)

        def save(doc_id: str, title: str, url: str, kind: str, r: httpx.Response) -> FetchedDoc:
            return self.save(src, doc_id, title, url, kind, r.content, r.extensions.get("snapshot"))

        if kind == "pdf":
            return [save(src["id"], src["title"], src["url"], "pdf", resp)]

        if kind == "html" and src.get("follow_pdf"):
            pdf_url = first_pdf_link(resp.text, src["url"], src["follow_pdf"])
            if not pdf_url:
                raise ValueError(f"no PDF link containing '{src['follow_pdf']}' on {src['url']}")
            return [save(src["id"], src["title"], pdf_url, "pdf", self.get(pdf_url, via))]

        if kind == "html":
            return [save(src["id"], src["title"], src["url"], "html", resp)]

        if kind == "html_index":
            # Links are resolved against the original URL: raw snapshots keep the
            # publisher's own links, so this works the same either way.
            docs = []
            for url in links_with_prefix(resp.text, src["url"], src["link_prefix"]):
                try:
                    page = self.get(url, via)
                except (httpx.HTTPError, LookupError) as e:
                    print(f"  ! skipped {url}: {e}")
                    continue
                slug = slugify(urlparse(url).path.rsplit("/", 1)[-1])
                title = f"Scamwatch – {page_title(page.text, slug)}"
                docs.append(save(f"{src['id']}--{slug}", title, url, "html", page))
            return docs

        raise ValueError(f"unknown source type: {kind}")


def fetch_all(sources: list[dict] | None = None, out_dir: Path = RAW_DIR) -> list[FetchedDoc]:
    sources = sources if sources is not None else load_sources()
    fetcher = Fetcher(out_dir)
    docs: list[FetchedDoc] = []
    failures: list[str] = []
    for src in sources:
        via = " (via Internet Archive)" if src.get("via") == "archive" else ""
        print(f"Fetching {src['id']}{via} …")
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
