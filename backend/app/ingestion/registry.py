"""Registry of procurement sources.

Disabled entries document *why* they are not ingested automatically. We never bypass CAPTCHAs,
logins or anti-bot protections; such sources stay disabled until an official API, bulk download,
licensed feed or written permission is available, or users import files they obtained themselves.
"""
from __future__ import annotations

from collections.abc import Iterator

from app.ingestion.base import BaseConnector, ConnectorInfo, RawRecord, TenderIn
from app.ingestion.connectors.gem import GemConnector
from app.ingestion.connectors.gem_results import GemResultsConnector
from app.ingestion.connectors.gepnic import GepnicConnector
from app.ingestion.connectors.worldbank import WorldBankConnector


class DisabledConnector(BaseConnector):
    def __init__(self, info: ConnectorInfo):
        self.info = info

    def fetch(self, since=None, limit=None) -> Iterator[RawRecord]:
        raise RuntimeError(f"{self.info.name} is disabled: {self.info.notes}")

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        return None


PORTAL_CATALOGUE = [
    # code, name, base_url, kind, scope, state, access_method, notes
    ("gem", "Government e-Marketplace (GeM)", "https://gem.gov.in", "central", "india", None,
     "Public bid listing pages; no published open API for bulk access",
     "Listing requires interactive search; no documented bulk API. Use file import of user-downloaded bid lists, or a licensed data partner."),
    ("cppp", "Central Public Procurement Portal (eProcure)", "https://eprocure.gov.in", "central", "india", None,
     "NIC GePNIC portal; search protected by CAPTCHA",
     "Tender search and document download are CAPTCHA-protected. Not automated. Use file import or an official data-sharing arrangement."),
    ("etenders", "Central PSU eTenders", "https://etenders.gov.in", "central", "india", None, "NIC GePNIC; CAPTCHA", "Same platform constraints as CPPP."),
    ("ireps", "Indian Railways e-Procurement (IREPS)", "https://www.ireps.gov.in", "central", "india", None, "Login/CAPTCHA for details", "Requires registration for bid details."),
    ("defproc", "Defence eProcurement", "https://defproc.gov.in", "central", "india", None, "NIC GePNIC; CAPTCHA", "Not automated."),
    ("pmgsy", "PMGSY eProcurement", "https://pmgsytenders.gov.in", "central", "india", None, "NIC GePNIC; CAPTCHA", "Not automated."),
    ("wbtenders", "West Bengal e-Tender", "https://wbtenders.gov.in", "state", "india", "West Bengal", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("mahatenders", "Maharashtra e-Tendering", "https://mahatenders.gov.in", "state", "india", "Maharashtra", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("uptenders", "Uttar Pradesh e-Tender", "https://etender.up.nic.in", "state", "india", "Uttar Pradesh", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("tntenders", "Tamil Nadu Tenders", "https://tntenders.gov.in", "state", "india", "Tamil Nadu", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("kppp", "Karnataka Public Procurement Portal", "https://kppp.karnataka.gov.in", "state", "india", "Karnataka", "State portal", "Access method not yet verified."),
    ("rajtenders", "Rajasthan e-Procurement", "https://eproc.rajasthan.gov.in", "state", "india", "Rajasthan", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("nprocure", "Gujarat nProcure", "https://www.nprocure.com", "state", "india", "Gujarat", "Commercial platform", "Terms not reviewed."),
    ("eprocbihar", "Bihar e-Procurement", "https://eproc2.bihar.gov.in", "state", "india", "Bihar", "State portal", "Access method not yet verified."),
    ("tendersodisha", "Odisha e-Procurement", "https://tendersodisha.gov.in", "state", "india", "Odisha", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("mptenders", "Madhya Pradesh e-Tendering", "https://mptenders.gov.in", "state", "india", "Madhya Pradesh", "State portal", "Access method not yet verified."),
    ("tstenders", "Telangana e-Procurement", "https://tender.telangana.gov.in", "state", "india", "Telangana", "State portal", "Access method not yet verified."),
    ("etenderskerala", "Kerala e-Tenders", "https://etenders.kerala.gov.in", "state", "india", "Kerala", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("eprocpunjab", "Punjab e-Procurement", "https://eproc.punjab.gov.in", "state", "india", "Punjab", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("etendersharyana", "Haryana e-Procurement", "https://etenders.hry.nic.in", "state", "india", "Haryana", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("assamtenders", "Assam e-Tenders", "https://assamtenders.gov.in", "state", "india", "Assam", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("cgeprocurement", "Chhattisgarh e-Procurement", "https://eproc.cgstate.gov.in", "state", "india", "Chhattisgarh", "State portal", "Access method not yet verified."),
    ("jharkhandtenders", "Jharkhand e-Tender", "https://jharkhandtenders.gov.in", "state", "india", "Jharkhand", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("govtprocurementdelhi", "Delhi Govt e-Procurement", "https://govtprocurement.delhi.gov.in", "state", "india", "Delhi", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("apeprocurement", "Andhra Pradesh e-Procurement", "https://tender.apeprocurement.gov.in", "state", "india", "Andhra Pradesh", "State portal", "Access method not yet verified."),
    ("uktenders", "Uttarakhand e-Tender", "https://uktenders.gov.in", "state", "india", "Uttarakhand", "NIC GePNIC; CAPTCHA", "Not automated."),
    ("hptenders", "Himachal Pradesh e-Procurement", "https://hptenders.gov.in", "state", "india", "Himachal Pradesh", "NIC GePNIC", ""),
    ("jktenders", "Jammu & Kashmir e-Procurement", "https://jktenders.gov.in", "state", "india", "Jammu and Kashmir", "NIC GePNIC", ""),
    ("arunachaltenders", "Arunachal Pradesh e-Procurement", "https://arunachaltenders.gov.in", "state", "india", "Arunachal Pradesh", "NIC GePNIC", ""),
    ("manipurtenders", "Manipur e-Procurement", "https://manipurtenders.gov.in", "state", "india", "Manipur", "NIC GePNIC", ""),
    ("meghalayatenders", "Meghalaya e-Procurement", "https://meghalayatenders.gov.in", "state", "india", "Meghalaya", "NIC GePNIC", ""),
    ("mizoramtenders", "Mizoram e-Procurement", "https://mizoramtenders.gov.in", "state", "india", "Mizoram", "NIC GePNIC", ""),
    ("nagalandtenders", "Nagaland e-Procurement", "https://nagalandtenders.gov.in", "state", "india", "Nagaland", "NIC GePNIC", ""),
    ("sikkimtender", "Sikkim e-Procurement", "https://sikkimtender.gov.in", "state", "india", "Sikkim", "NIC GePNIC", ""),
    ("tripuratenders", "Tripura e-Procurement", "https://tripuratenders.gov.in", "state", "india", "Tripura", "NIC GePNIC", ""),
    ("goatenders", "Goa e-Procurement", "https://eprocure.goa.gov.in", "state", "india", "Goa", "NIC GePNIC", ""),
    ("pudutenders", "Puducherry e-Procurement", "https://pudutenders.gov.in", "state", "india", "Puducherry", "NIC GePNIC", ""),
    ("chdtenders", "Chandigarh e-Procurement", "https://etenders.chd.nic.in", "state", "india", "Chandigarh", "NIC GePNIC", ""),
    ("worldbank", "World Bank procurement notices", "https://projects.worldbank.org/en/projects-operations/procurement", "multilateral", "global", None,
     "Official public JSON API", "Verified and enabled."),
    ("ungm", "United Nations Global Marketplace (UNGM)", "https://www.ungm.org/Public/Notice", "multilateral", "global", None,
     "Public notice pages", "Returned HTTP 403 to automated requests during research (2026-11-28). Disabled until an API/feed is confirmed."),
    ("adb", "Asian Development Bank procurement notices", "https://www.adb.org/projects/tenders", "multilateral", "global", None,
     "Public pages / RSS", "Returned HTTP 403 to automated requests during research (2026-11-28). Disabled until access is confirmed."),
    ("afdb", "African Development Bank procurement", "https://www.afdb.org/en/projects-and-operations/procurement", "multilateral", "global", None,
     "Public pages", "Not yet assessed."),
    ("import", "Imported files", "", "import", "india", None, "User upload", "Rows marked unverified."),
]


# NIC GePNIC portals whose public "Latest Active Tenders" listing is read automatically.
# code -> application path. robots.txt is re-checked on every run (see connectors/gepnic.py).
GEPNIC_APPS = {
    "cppp": "/eprocure/app", "etenders": "/eprocure/app", "defproc": "/nicgep/app", "pmgsy": "/nicgep/app",
    "wbtenders": "/nicgep/app", "uptenders": "/nicgep/app", "tntenders": "/nicgep/app", "rajtenders": "/nicgep/app",
    "tendersodisha": "/nicgep/app", "mptenders": "/nicgep/app", "etenderskerala": "/nicgep/app", "eprocpunjab": "/nicgep/app",
    "etendersharyana": "/nicgep/app", "assamtenders": "/nicgep/app", "jharkhandtenders": "/nicgep/app",
    "govtprocurementdelhi": "/nicgep/app", "uktenders": "/nicgep/app", "hptenders": "/nicgep/app", "jktenders": "/nicgep/app",
    "arunachaltenders": "/nicgep/app", "manipurtenders": "/nicgep/app", "meghalayatenders": "/nicgep/app",
    "mizoramtenders": "/nicgep/app", "nagalandtenders": "/nicgep/app", "sikkimtender": "/nicgep/app",
    "tripuratenders": "/nicgep/app", "goatenders": "/nicgep/app", "pudutenders": "/nicgep/app", "chdtenders": "/nicgep/app",

}
# Sources that must stay off: robots.txt disallows all crawling (checked 2026-11-28).
ROBOTS_BLOCKED = {
    "ireps": "robots.txt on ireps.gov.in disallows all crawlers (Disallow: /). Railway tenders: use file import, or GeM where Railways publish there.",
    "mahatenders": "robots.txt on mahatenders.gov.in disallows all crawlers (Disallow: /). Use file import.",
}


def connectors() -> dict[str, BaseConnector]:
    reg: dict[str, BaseConnector] = {"gem": GemConnector(), "gem_results": GemResultsConnector(), "worldbank": WorldBankConnector()}
    for code, name, url, _kind, _scope, state, _access, _notes in PORTAL_CATALOGUE:
        if code in GEPNIC_APPS:
            reg[code] = GepnicConnector(code, name, url.rstrip("/") + GEPNIC_APPS[code], state=state)
        elif code in ROBOTS_BLOCKED:
            reg[code] = DisabledConnector(ConnectorInfo(key=code, name=name, official_source=url, access_method="Not permitted by robots.txt",
                                                        scope="india", enabled=False, verified=False, notes=ROBOTS_BLOCKED[code], schedule_minutes=0))
    for code, name, url, _kind, scope, _state, access, notes in PORTAL_CATALOGUE:
        if code in reg or code == "import":
            continue
        reg[code] = DisabledConnector(ConnectorInfo(key=code, name=name, official_source=url, access_method=access, scope=scope,
                                                    enabled=False, verified=False, notes=notes, schedule_minutes=0))
    return reg


def seed_portals(db) -> None:
    from sqlalchemy import select

    from app.models import Portal

    existing = {p.code: p for p in db.scalars(select(Portal)).all()}
    for code, name, url, kind, scope, state, access, _notes in PORTAL_CATALOGUE:
        p = existing.get(code)
        if p is None:
            p = Portal(code=code, name=name)
            db.add(p)
        if code == "gem":
            access = "Public All Bids listing on bidplus.gem.gov.in (no login, no CAPTCHA)"
        elif code in GEPNIC_APPS:
            access = "Public Latest Active Tenders listing (search/documents are CAPTCHA-protected and not automated)"
        elif code in ROBOTS_BLOCKED:
            access = "Not crawled: robots.txt disallows"
        p.name, p.base_url, p.kind, p.scope, p.state, p.access_method = name, url, kind, scope, state, access
        p.connector_key = code if code in ("worldbank", "gem") or code in GEPNIC_APPS else None
    db.commit()
