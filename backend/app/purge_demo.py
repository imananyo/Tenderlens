"""Remove every synthetic (demo) record from the database.

Run:  python -m app.purge_demo
Deletes synthetic tenders and everything hanging off them (BOQ, documents, corrigenda, bids,
results, saved/alert links), synthetic companies, buyers left with no tenders, and the
synthetic connector's freshness row. Real (verified / imported) records are untouched.
"""
from __future__ import annotations

from sqlalchemy import text

from app.core.db import get_engine

STEPS = [
    ("bid_boq_prices", "DELETE FROM bid_boq_prices WHERE submission_id IN (SELECT id FROM bid_submissions WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic'))"
                       " OR boq_item_id IN (SELECT id FROM boq_items WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic'))"),
    ("bid_submissions", "DELETE FROM bid_submissions WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("tender_results", "DELETE FROM tender_results WHERE data_origin='synthetic' OR tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("boq_items", "DELETE FROM boq_items WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("tender_documents", "DELETE FROM tender_documents WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("corrigenda", "DELETE FROM corrigenda WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("tender_changes", "DELETE FROM tender_changes WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("alert_deliveries", "DELETE FROM alert_deliveries WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("saved_tenders", "DELETE FROM saved_tenders WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("analysis_reports.tender_id", "UPDATE analysis_reports SET tender_id=NULL WHERE tender_id IN (SELECT id FROM tenders WHERE data_origin='synthetic')"),
    ("tenders", "DELETE FROM tenders WHERE data_origin='synthetic'"),
    ("bidder_aliases", "DELETE FROM bidder_aliases WHERE bidder_id IN (SELECT id FROM bidders WHERE data_origin='synthetic')"),
    ("bidders", "DELETE FROM bidders WHERE data_origin='synthetic' AND id NOT IN (SELECT bidder_id FROM bid_submissions WHERE bidder_id IS NOT NULL)"
                " AND id NOT IN (SELECT winner_bidder_id FROM tender_results WHERE winner_bidder_id IS NOT NULL)"),
    ("buyers (children)", "UPDATE buyers SET parent_id=NULL WHERE parent_id IN (SELECT id FROM buyers WHERE id NOT IN (SELECT buyer_id FROM tenders WHERE buyer_id IS NOT NULL))"),
    ("buyers", "DELETE FROM buyers WHERE id NOT IN (SELECT buyer_id FROM tenders WHERE buyer_id IS NOT NULL)"),
    ("source_freshness", "DELETE FROM source_freshness WHERE connector='synthetic'"),
    ("ingestion_errors", "DELETE FROM ingestion_errors WHERE run_id IN (SELECT id FROM ingestion_runs WHERE connector='synthetic')"),
    ("ingestion_runs", "DELETE FROM ingestion_runs WHERE connector='synthetic'"),
]


def purge() -> dict[str, int]:
    out: dict[str, int] = {}
    with get_engine().begin() as conn:
        for name, sql in STEPS:
            out[name] = conn.execute(text(sql)).rowcount
    return out


if __name__ == "__main__":
    for k, v in purge().items():
        print(f"{k:28s} {v}")
