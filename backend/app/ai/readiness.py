"""Bid readiness: deterministic comparison of extracted requirements with the company profile.

Statuses per requirement: met | not_met | unknown | info.
Overall: Eligible (all hard requirements met) | Potentially eligible (no failures, some unknown) | Not eligible (any failure).
"""
from __future__ import annotations

import re
from datetime import datetime

from app.core.utils import format_inr
from app.models import CompanyProfile

SEVERITY_POINTS = {"high": 22, "medium": 11, "low": 4, "check": 7}
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "ten": 10}


def _profile_dict(p: CompanyProfile | None) -> dict:
    if p is None:
        return {}
    return {
        "legal_name": p.legal_name, "annual_turnover_inr": p.annual_turnover_inr, "avg_turnover_3y_inr": p.avg_turnover_3y_inr,
        "net_worth_inr": p.net_worth_inr, "largest_similar_work_inr": p.largest_similar_work_inr, "years_experience": p.years_experience,
        "certifications": p.certifications or [], "registrations": p.registrations or [], "available_documents": p.available_documents or [],
        "is_msme": p.is_msme, "is_startup": p.is_startup, "gstin": p.gstin, "pan": p.pan, "states": p.states or [],
    }


def _has(items: list[str], name: str) -> bool:
    n = re.sub(r"[^a-z0-9]", "", name.lower())
    for it in items:
        i = re.sub(r"[^a-z0-9]", "", str(it).lower())
        if i and (i in n or n in i):
            return True
        # ISO numbers, CMMI levels
        num = re.search(r"\d{4,5}", name)
        if num and num.group(0) in str(it):
            return True
    return False


def _req(key, label, status, detail, finding=None, hard=True) -> dict:
    return {"key": key, "label": label, "status": status, "detail": detail, "hard": hard,
            "source": {"doc": finding["doc"], "page": finding["page"], "page_label": finding["page_label"], "quote": finding["quote"]} if finding else None}


def assess(report: dict, profile: CompanyProfile | None, closing: datetime | None = None) -> dict:
    prof = _profile_dict(profile)
    has_profile = bool(prof) and any(prof.get(k) for k in ("annual_turnover_inr", "avg_turnover_3y_inr", "largest_similar_work_inr", "certifications", "available_documents"))
    reqs: list[dict] = []
    elig = report.get("eligibility", [])

    for f in [x for x in elig if x["field"] == "min_turnover"][:2]:
        need = f.get("normalized")
        have = prof.get("avg_turnover_3y_inr") or prof.get("annual_turnover_inr")
        if need is None:
            reqs.append(_req("min_turnover", "Minimum turnover", "unknown", f"{f['value']} — estimated value not found, so the rupee threshold cannot be computed.", f))
        elif have is None:
            reqs.append(_req("min_turnover", "Minimum turnover", "unknown", f"Requires {format_inr(need)}; add your turnover to the company profile.", f))
        else:
            ok = have >= need
            reqs.append(_req("min_turnover", "Minimum turnover", "met" if ok else "not_met",
                             f"Requires {format_inr(need)}; your profile shows {format_inr(have)}.", f))
    for f in [x for x in elig if x["field"] == "experience"][:2]:
        need = f.get("normalized")
        have = prof.get("largest_similar_work_inr")
        yrs_need = (f.get("extra") or {}).get("years")
        if need is None:
            if yrs_need and prof.get("years_experience") is not None:
                n = int(yrs_need) if str(yrs_need).isdigit() else WORDS.get(str(yrs_need).lower())
                status = "unknown" if n is None else ("met" if prof["years_experience"] >= n else "not_met")
                reqs.append(_req("experience", "Similar work experience", status, f"{f['value']}; profile shows {prof['years_experience']} years.", f))
            else:
                reqs.append(_req("experience", "Similar work experience", "unknown", f"{f['value']} — value threshold could not be computed.", f))
        elif have is None:
            reqs.append(_req("experience", "Similar work experience", "unknown", f"Requires a similar work of {format_inr(need)}; add your largest similar work to the profile.", f))
        else:
            reqs.append(_req("experience", "Similar work experience", "met" if have >= need else "not_met",
                             f"Requires {format_inr(need)}; your largest similar work is {format_inr(have)}.", f))
    for f in [x for x in elig if x["field"] == "net_worth"][:1]:
        need = f.get("normalized") or 0.0
        have = prof.get("net_worth_inr")
        if have is None:
            reqs.append(_req("net_worth", "Net worth", "unknown", f"{f['value']}; add net worth to the profile.", f))
        else:
            reqs.append(_req("net_worth", "Net worth", "met" if have >= need and have > 0 else "not_met", f"{f['value']}; profile shows {format_inr(have)}.", f))
    seen_cert = set()
    for f in [x for x in elig if x["field"] == "certification"]:
        name = str(f.get("normalized") or f["value"])
        if name in seen_cert:
            continue
        seen_cert.add(name)
        pool = prof.get("certifications", []) + prof.get("registrations", [])
        if "msme" in name.lower() or "udyam" in name.lower():
            status = "met" if prof.get("is_msme") or _has(pool, name) else ("unknown" if not has_profile else "not_met")
            reqs.append(_req("certification", name, status, "Needed to claim MSE benefits / exemptions." if status != "met" else "Profile marked as MSME.", f, hard=False))
            continue
        status = "met" if _has(pool, name) else ("unknown" if not has_profile else "not_met")
        reqs.append(_req("certification", name, status, "Listed in your profile." if status == "met" else "Not found in your profile.", f))
    for f in [x for x in elig if x["field"] in ("geographic", "jv")]:
        reqs.append(_req(f["field"], f["label"], "info", f["value"], f, hard=False))

    docs = report.get("documents", [])
    available = prof.get("available_documents", [])
    doc_status = []
    for d in docs:
        key = d.get("normalized") or d["value"]
        ok = key in available or _has(available, d["value"])
        if key == "gst" and prof.get("gstin"):
            ok = True
        if key == "pan" and prof.get("pan"):
            ok = True
        if key == "msme" and prof.get("is_msme"):
            ok = True
        doc_status.append({"key": key, "label": d["value"], "available": ok if has_profile else None,
                           "source": {"doc": d["doc"], "page": d["page"], "page_label": d["page_label"], "quote": d["quote"]}})
    missing_docs = [d for d in doc_status if d["available"] is False]

    hard = [r for r in reqs if r["hard"]]
    failed = [r for r in hard if r["status"] == "not_met"]
    unknown = [r for r in hard if r["status"] == "unknown"]
    if failed:
        status = "not_eligible"
    elif hard and not unknown:
        status = "eligible"
    else:
        status = "potentially_eligible"
    if not hard:
        basis = "No turnover, experience, net-worth or certification criteria were found in the uploaded documents."
    elif failed:
        basis = f"{len(failed)} hard requirement(s) not met."
    elif unknown:
        basis = f"{len(unknown)} requirement(s) could not be verified against your profile."
    else:
        basis = "All hard requirements found in the documents are met by your profile."

    # Risk score
    risk_points = sum(SEVERITY_POINTS.get(r.get("severity") or "check", 6) for r in report.get("risks", []))
    risk_points += 9 * len(report.get("contradictions", []))
    risk_points += 6 * min(len(report.get("disqualification", [])), 4)
    deadline_note = None
    if closing:
        days = (closing - datetime.utcnow()).days
        if days < 0:
            deadline_note = "Submission deadline has passed."
            risk_points += 30
        elif days <= 3:
            deadline_note = f"Only {days} day(s) left to submit."
            risk_points += 25
        elif days <= 7:
            deadline_note = f"{days} days left to submit."
            risk_points += 12
    risk_points += 10 * len(failed)
    risk_score = min(100, risk_points)

    # Readiness score
    readiness = None
    if has_profile:
        if hard:
            elig_part = sum(1.0 if r["status"] == "met" else 0.4 if r["status"] == "unknown" else 0.0 for r in hard) / len(hard)
        else:
            elig_part = 0.6
        doc_part = (1 - len(missing_docs) / len(doc_status)) if doc_status else 0.7
        readiness = round(100 * (0.6 * elig_part + 0.4 * doc_part) * (0.85 if risk_score > 60 else 1.0))

    recs = []
    for r in failed:
        recs.append(f"{r['label']}: {r['detail']} Consider a JV/consortium partner if the tender allows it, or skip this tender.")
    for r in unknown:
        recs.append(f"Verify {r['label'].lower()}: {r['detail']}")
    if missing_docs:
        recs.append("Prepare missing documents: " + ", ".join(d["label"] for d in missing_docs[:8]) + ".")
    if prof.get("is_msme") and any("exempt" in (d.get("quote") or "").lower() for d in report.get("eligibility", []) + report.get("documents", [])):
        recs.append("Your profile is MSME: the document mentions exemptions — attach the Udyam certificate to claim them.")
    for r in [x for x in report.get("risks", []) if x.get("severity") == "high"][:3]:
        recs.append(f"Review the clause on {r['label'].lower()} ({r['doc']} {r['page_label']}) before bidding.")
    if report.get("contradictions"):
        recs.append("The documents state conflicting values (see Contradictions); raise a pre-bid query.")
    if deadline_note:
        recs.append(deadline_note)
    if not has_profile:
        recs.insert(0, "Complete your company profile (turnover, experience, certifications, documents) to get an eligibility verdict.")

    return {
        "status": status, "status_label": {"eligible": "Eligible", "potentially_eligible": "Potentially eligible", "not_eligible": "Not eligible"}[status],
        "basis": basis, "has_profile": has_profile, "requirements": reqs, "documents": doc_status,
        "missing_documents": [d["label"] for d in missing_docs], "risk_score": risk_score, "readiness_score": readiness,
        "deadline_note": deadline_note, "recommendations": recs[:12],
    }
