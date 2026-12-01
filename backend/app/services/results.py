"""Tender results / L1 intelligence and BOQ bid comparison."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import BidBoqPrice, BidSubmission, BoqItem, Tender, TenderChange, TenderResult
from app.services.serializers import bidder_brief, iso


def tender_result(db: Session, tender: Tender) -> dict | None:
    res = db.scalar(select(TenderResult).where(TenderResult.tender_id == tender.id))
    subs = db.scalars(
        select(BidSubmission).options(joinedload(BidSubmission.bidder)).where(BidSubmission.tender_id == tender.id)
    ).unique().all()
    if res is None and not subs:
        return None
    ranked = sorted(subs, key=lambda s: (s.rank is None, s.rank or 0, s.quoted_price or 0))
    l1 = next((s for s in ranked if s.rank == 1), None)
    bids = []
    for s in ranked:
        diff_l1 = None
        if l1 and l1.quoted_price and s.quoted_price:
            diff_l1 = round((s.quoted_price - l1.quoted_price) / l1.quoted_price * 100, 2)
        diff_est = round((s.quoted_price - tender.estimated_value) / tender.estimated_value * 100, 2) if (s.quoted_price and tender.estimated_value) else None
        bids.append({
            "bidder": bidder_brief(s.bidder), "rank": s.rank, "rank_label": f"L{s.rank}" if s.rank else "—", "quoted_price": s.quoted_price,
            "technical_status": s.technical_status, "financial_status": s.financial_status, "outcome": s.outcome,
            "rejection_reason": s.rejection_reason, "pct_above_l1": diff_l1, "pct_vs_estimate": diff_est,
        })
    timeline = [{"stage": "published", "date": iso(tender.published_date)}, {"stage": "closed", "date": iso(tender.closing_date)}]
    if res:
        if res.technical_opened_at:
            timeline.append({"stage": "technical_evaluation", "date": iso(res.technical_opened_at)})
        if res.financial_opened_at:
            timeline.append({"stage": "financial_evaluation", "date": iso(res.financial_opened_at)})
        if res.awarded_at:
            timeline.append({"stage": "awarded", "date": iso(res.awarded_at)})
    return {
        "stage": res.stage if res else "technical_evaluation",
        "awarded_value": res.awarded_value if res else None,
        "awarded_at": iso(res.awarded_at) if res else None,
        "aoc_reference": res.aoc_reference if res else None,
        "winner": bidder_brief(res.winner) if res and res.winner else None,
        "num_bids": len(subs),
        "qualified": sum(1 for s in subs if s.technical_status == "qualified"),
        "outcome_complete": bool(res and res.outcome_complete),
        "documents": res.documents if res else [],
        "bids": bids,
        "timeline": timeline,
        "data_origin": res.data_origin if res else tender.data_origin,
    }


def boq_comparison(db: Session, tender: Tender) -> dict:
    items = db.scalars(select(BoqItem).where(BoqItem.tender_id == tender.id).order_by(BoqItem.id)).all()
    subs = db.scalars(
        select(BidSubmission).options(joinedload(BidSubmission.bidder))
        .where(BidSubmission.tender_id == tender.id, BidSubmission.technical_status != "rejected")
    ).unique().all()
    subs = sorted(subs, key=lambda s: (s.rank is None, s.rank or 0))
    prices = db.execute(
        select(BidBoqPrice.submission_id, BidBoqPrice.boq_item_id, BidBoqPrice.unit_price, BidBoqPrice.total_price)
        .where(BidBoqPrice.submission_id.in_([s.id for s in subs]))
    ).all() if subs else []
    pm = {(p[0], p[1]): (p[2], p[3]) for p in prices}
    bidders = [{"submission_id": s.id, "bidder": bidder_brief(s.bidder), "rank": s.rank, "quoted_price": s.quoted_price} for s in subs]
    rows = []
    totals = {s.id: 0.0 for s in subs}
    for it in items:
        cells = []
        unit_prices = []
        for s in subs:
            up, tp = pm.get((s.id, it.id), (None, None))
            if tp is None and up is not None and it.quantity:
                tp = up * it.quantity
            if tp:
                totals[s.id] += tp
            cells.append({"submission_id": s.id, "unit_price": up, "total_price": tp})
            if up is not None:
                unit_prices.append(up)
        lowest = min(unit_prices) if unit_prices else None
        for c in cells:
            c["is_lowest"] = c["unit_price"] is not None and c["unit_price"] == lowest
            c["pct_above_lowest"] = round((c["unit_price"] - lowest) / lowest * 100, 2) if (c["unit_price"] and lowest) else None
            c["pct_vs_estimate"] = round((c["unit_price"] - it.estimated_rate) / it.estimated_rate * 100, 2) if (c["unit_price"] and it.estimated_rate) else None
        rows.append({
            "boq_item_id": it.id, "line_no": it.line_no, "description": it.description, "quantity": it.quantity, "unit": it.unit,
            "estimated_rate": it.estimated_rate, "estimated_amount": it.estimated_amount, "cells": cells,
            "spread_pct": round((max(unit_prices) - lowest) / lowest * 100, 2) if (unit_prices and lowest) else None,
        })
    return {"bidders": bidders, "rows": rows, "totals": [{"submission_id": k, "total": v} for k, v in totals.items()],
            "has_prices": bool(prices)}


def tender_changes(db: Session, tender_id: int) -> list[dict]:
    rows = db.scalars(select(TenderChange).where(TenderChange.tender_id == tender_id).order_by(TenderChange.detected_at.desc()).limit(50)).all()
    return [{"field": r.field, "before": r.before, "after": r.after, "detected_at": iso(r.detected_at)} for r in rows]
