"""Generic RSS/Atom connector for procurement sources that publish a permitted public feed."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx

from app.ingestion.base import BaseConnector, ConnectorInfo, RawRecord, TenderIn


class RssConnector(BaseConnector):
    def __init__(self, key: str, name: str, feed_url: str, portal: str, scope: str = "india", country: str = "India",
                 client: httpx.Client | None = None, enabled: bool = True, verified: bool = False):
        host = urlparse(feed_url).hostname or ""
        self.feed_url, self.portal, self.country = feed_url, portal, country
        self.client = client or httpx.Client(timeout=30, headers={"User-Agent": "Tenderlens/1.0 (feed reader)"})
        self.info = ConnectorInfo(key=key, name=name, official_source=feed_url, access_method="Public RSS/Atom feed",
                                  scope=scope, data_origin="verified" if verified else "unverified_import",
                                  enabled=enabled, verified=verified, allowed_hosts=(host,), schedule_minutes=180)

    def fetch(self, since=None, limit=None) -> Iterator[RawRecord]:
        r = self.client.get(self.feed_url)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
        for i, it in enumerate(items):
            if limit and i >= limit:
                break
            def g(tag):
                el = it.find(tag)
                if el is None:
                    el = it.find("{http://www.w3.org/2005/Atom}" + tag)
                if el is None:
                    return ""
                return (el.text or el.get("href") or "").strip()
            rec = {"title": g("title"), "link": g("link"), "description": g("description") or g("summary"),
                   "guid": g("guid") or g("id") or g("link"), "pubDate": g("pubDate") or g("updated")}
            yield RawRecord(source_id=rec["guid"], payload=rec)

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        p = raw.payload
        if not p.get("title"):
            return None
        pub = None
        if p.get("pubDate"):
            try:
                pub = parsedate_to_datetime(p["pubDate"]).replace(tzinfo=None)
            except Exception:
                try:
                    pub = datetime.fromisoformat(p["pubDate"].replace("Z", "+00:00")).replace(tzinfo=None)
                except ValueError:
                    pub = None
        desc = re.sub(r"<[^>]+>", " ", p.get("description") or "")
        return TenderIn(source_portal=self.portal, source_tender_id=raw.source_id[:150], title=p["title"][:500], description=desc[:3000],
                        country=self.country, scope=self.info.scope, published_date=pub, status="active",
                        source_url=p.get("link") if (p.get("link") or "").startswith("http") else "", data_origin=self.info.data_origin)
