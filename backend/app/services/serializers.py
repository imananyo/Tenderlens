from __future__ import annotations

from datetime import datetime

from app.core.utils import format_inr
from app.models import Bidder, Buyer, Tender


def iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def tender_brief(t: Tender) -> dict:
    return {
        "id": t.id,
        "public_id": t.public_id,
        "source_tender_id": t.source_tender_id,
        "title": t.title,
        "buyer": {"id": t.buyer.id, "name": t.buyer.name, "slug": t.buyer.slug} if t.buyer else None,
        "department": t.department,
        "state": t.state,
        "city": t.city,
        "country": t.country,
        "scope": t.scope,
        "portal": {"code": t.portal.code, "name": t.portal.name} if t.portal else None,
        "category": t.category.name if t.category else None,
        "procurement_type": t.procurement_type,
        "tender_type": t.tender_type,
        "estimated_value": t.estimated_value,
        "estimated_value_display": format_inr(t.estimated_value) if t.currency == "INR" else (f"{t.currency} {t.estimated_value:,.0f}" if t.estimated_value else "Refer docs"),
        "currency": t.currency,
        "emd": t.emd,
        "published_date": iso(t.published_date),
        "closing_date": iso(t.closing_date),
        "status": t.status,
        "data_origin": t.data_origin,
        "source_url": t.source_url,
        "funding_agency": t.funding_agency,
        "sector": t.sector,
        "last_updated": iso(t.last_updated),
    }


def tender_full(t: Tender) -> dict:
    d = tender_brief(t)
    d.update({
        "reference_number": t.reference_number,
        "description": t.description,
        "form_of_contract": t.form_of_contract,
        "tender_fee": t.tender_fee,
        "bid_opening_date": iso(t.bid_opening_date),
        "pre_bid_date": iso(t.pre_bid_date),
        "period_of_work_days": t.period_of_work_days,
        "bid_validity_days": t.bid_validity_days,
        "eligibility": t.eligibility,
        "scope_of_work": t.scope_of_work,
        "required_documents": t.required_documents or [],
        "last_seen_at": iso(t.last_seen_at),
        "created_at": iso(t.created_at),
        "documents": [
            {"id": doc.id, "name": doc.name, "doc_type": doc.doc_type, "url": doc.url, "size_bytes": doc.size_bytes, "is_mandatory": doc.is_mandatory}
            for doc in t.documents
        ],
        "corrigenda": [
            {"id": c.id, "published_date": iso(c.published_date), "title": c.title, "changes": c.changes} for c in t.corrigenda
        ],
        "boq_items": [
            {"id": b.id, "line_no": b.line_no, "description": b.description, "quantity": b.quantity, "unit": b.unit,
             "estimated_rate": b.estimated_rate, "estimated_amount": b.estimated_amount, "approved_makes": b.approved_makes or []}
            for b in t.boq_items
        ],
    })
    return d


def buyer_brief(b: Buyer) -> dict:
    return {"id": b.id, "name": b.name, "slug": b.slug, "short_name": b.short_name, "kind": b.kind, "state": b.state, "country": b.country}


def bidder_brief(b: Bidder) -> dict:
    return {"id": b.id, "name": b.name, "slug": b.slug, "gstin": b.gstin, "business_category": b.business_category,
            "state": b.state, "is_msme": b.is_msme, "data_origin": b.data_origin}
