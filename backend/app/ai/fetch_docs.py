"""Download a GeM bid's documents for analysis: the public bid PDF plus the attachments it links to.

GeM bid documents link the parts that hold most of the real conditions — buyer-added terms (ATC), SLA / scope of
work, item specifications — as separate files. Analysing the bid PDF alone misses them.

Rules: only https links on GeM hosts; robots.txt is checked per host (bidplus.gem.gov.in disallows /resources/, so
files stored there are listed as "download manually" instead of fetched); PDF/DOCX/XLSX only; size and count capped;
the generic GeM GTC (same for every bid) and policy OM downloads are skipped.
"""
from __future__ import annotations

import re
import urllib.robotparser
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from urllib.parse import parse_qs, urlparse

import httpx

UA = "Mozilla/5.0 (compatible; Tenderlens/1.0; +tender aggregator; respects robots.txt)"
GEM_HOSTS = {"bidplus.gem.gov.in", "fulfilment.gem.gov.in", "mkp.gem.gov.in"}
SKIP = re.compile(r"/gtc/|downloadOmppdfile|/bidsla/", re.I)  # generic GTC, policy OMs, SLA index pages
TYPES = {b"%PDF": ".pdf", b"PK\x03\x04": ".docx"}  # .docx and .xlsx are both zip containers
MAX_FILES = 10
MAX_BYTES = 20 * 1024 * 1024


@dataclass
class Bundle:
    files: list[tuple[str, bytes, str]] = field(default_factory=list)
    manual: list[dict] = field(default_factory=list)  # {"url", "reason"} — the user must download these themselves
    skipped: list[dict] = field(default_factory=list)


class _Robots:
    def __init__(self, client: httpx.Client):
        self.client, self.cache = client, {}

    def allowed(self, url: str) -> bool:
        host = urlparse(url).hostname or ""
        if host not in self.cache:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.client.get(f"https://{host}/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 and "html" not in r.headers.get("content-type", "") else [])
            except httpx.HTTPError:
                rp.parse([])
            self.cache[host] = rp
        return self.cache[host].can_fetch(UA, url)


def _name(url: str, i: int, data: bytes, ctype: str) -> str:
    q = parse_qs(urlparse(url).query).get("fileDownloadPath", [""])[0]
    base = PurePosixPath(q or urlparse(url).path).name or f"attachment-{i}"
    base = re.sub(r"[^\w.\-]+", "_", base)[-90:]
    if not re.search(r"\.(pdf|docx|xlsx)$", base, re.I):
        ext = ".xlsx" if "spreadsheet" in ctype else TYPES.get(data[:4], ".pdf")
        base += ext
    return f"{i:02d}-{base}"


def gem_bundle(bid_pdf_url: str, client: httpx.Client | None = None) -> Bundle:
    import pymupdf

    client = client or httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": UA})
    robots = _Robots(client)
    out = Bundle()
    if urlparse(bid_pdf_url).hostname not in GEM_HOSTS or not robots.allowed(bid_pdf_url):
        raise ValueError("Not a GeM bid document link that may be downloaded automatically")
    r = client.get(bid_pdf_url)
    r.raise_for_status()
    if not r.content.startswith(b"%PDF"):
        raise ValueError("GeM did not return a PDF for this bid")
    out.files.append(("00-bid-document.pdf", r.content, "application/pdf"))

    links: list[str] = []
    with pymupdf.open(stream=r.content, filetype="pdf") as doc:
        for page in doc:
            for link in page.get_links():
                uri = (link.get("uri") or "").strip()
                if uri.startswith("https://") and uri not in links:
                    links.append(uri)
    for uri in links:
        host = urlparse(uri).hostname or ""
        if host not in GEM_HOSTS or SKIP.search(uri):
            out.skipped.append({"url": uri, "reason": "general GeM terms / not a bid attachment"})
            continue
        if not robots.allowed(uri):
            out.manual.append({"url": uri, "reason": f"robots.txt on {host} does not allow automatic download"})
            continue
        if len(out.files) > MAX_FILES:
            out.manual.append({"url": uri, "reason": "attachment limit reached"})
            continue
        try:
            a = client.get(uri)
        except httpx.HTTPError as e:
            out.manual.append({"url": uri, "reason": f"download failed ({e.__class__.__name__})"})
            continue
        data, ctype = a.content, a.headers.get("content-type", "")
        if a.status_code != 200 or not data or len(data) > MAX_BYTES or data[:4] not in TYPES:
            out.manual.append({"url": uri, "reason": f"not a downloadable PDF/Office file (HTTP {a.status_code})"})
            continue
        if any(data == f[1] for f in out.files):
            out.skipped.append({"url": uri, "reason": "identical to a file already downloaded"})
            continue
        out.files.append((_name(uri, len(out.files), data, ctype), data, ctype or "application/octet-stream"))
    return out
