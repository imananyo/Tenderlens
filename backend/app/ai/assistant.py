"""Conversational tender assistant.

Questions are routed to database tools (search, analytics, bidders, company profiles, L1 price comparison,
eligibility). The deterministic router always works offline; when Claude is configured the LLM drives the
tool loop itself. Either way every number in the answer comes from a tool result, never from the model.
"""
from __future__ import annotations

import json
import re
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import extractors as ex
from app.ai.llm import BaseLLM, get_llm
from app.ai.readiness import assess
from app.core.utils import format_inr
from app.models import AnalysisReport, Bidder, BidSubmission, CompanyProfile, Tender, TenderResult
from app.services import analytics
from app.services.query_parser import TenderQuery, parse
from app.services.search import search
from app.services.serializers import tender_brief

TOOLS = [
    {"name": "search_tenders", "description": "Search Indian government tenders. Use for finding opportunities.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "Natural language or keywords incl. state, value, closing window"},
                                                     "page": {"type": "integer"}}, "required": ["query"]}},
    {"name": "tender_analytics", "description": "Market size, top buyers, states and bidders for a product/keyword/organisation over a window.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "window": {"type": "string", "enum": ["30d", "3m", "6m", "12m", "24m", "all"]}}, "required": ["query"]}},
    {"name": "top_bidders", "description": "Which companies bid on and win tenders matching a query.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "window": {"type": "string"}}, "required": ["query"]}},
    {"name": "company_profile", "description": "Bidding track record of a company by name.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "compare_l1_prices", "description": "Winning (L1) prices of the last N awarded tenders similar to a query.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "n": {"type": "integer"}}, "required": ["query"]}},
    {"name": "get_tender", "description": "Details of one tender by Tenderlens ID (TL-..) or source ID.",
     "parameters": {"type": "object", "properties": {"tender_id": {"type": "string"}}, "required": ["tender_id"]}},
    {"name": "analyse_eligibility", "description": "Check whether the user's company qualifies for a tender.",
     "parameters": {"type": "object", "properties": {"tender_id": {"type": "string"}}, "required": ["tender_id"]}},
]

SYSTEM = (
    "You are Tenderlens Assistant for Indian government tenders. Always call a tool to get data; never invent tenders, "
    "companies, prices, counts or eligibility. Summarise tool results briefly with Indian number formats (lakh/crore). "
    "Mention when results include synthetic demo data. Refer to tenders by their Tenderlens ID."
)


class Tools:
    def __init__(self, db: Session, workspace_id: int, user_id: int):
        self.db, self.workspace_id, self.user_id = db, workspace_id, user_id

    def _resolve_tender(self, ident: str) -> Tender | None:
        ident = (ident or "").strip()
        if ident.isdigit():
            return self.db.get(Tender, int(ident))
        up = ident.upper()
        return self.db.scalar(select(Tender).where((func.upper(Tender.public_id) == up) | (func.upper(Tender.source_tender_id) == up)))

    def search_tenders(self, query: str, page: int = 1, base: dict | None = None) -> dict:
        q = parse(query, TenderQuery.model_validate(base) if base else None)
        if not q.statuses and not q.closing_within_days and not re.search(r"\b(all|any|closed|past|awarded|results?)\b", query, re.I):
            q.statuses = ["active"]
        if re.search(r"closing|deadline|soon|next \d+ days", query, re.I):
            q.sort = "closing_soon"
        res = search(self.db, q, page=page, page_size=10, user_id=self.user_id)
        items = [tender_brief(t) for t in res.items]
        return {"tool": "search_tenders", "filters": q.model_dump(mode="json"), "description": q.describe(), "total": res.total,
                "page": page, "items": items, "origins": _origins(items)}

    def tender_analytics(self, query: str, window: str = "12m") -> dict:
        q = parse(query)
        q.statuses = []
        data = analytics.tender_analytics(self.db, q, window=window, feed_limit=10)
        return {"tool": "tender_analytics", "description": q.describe(), "window": window, "market": data["market"],
                "top_buyers": data["buyers"]["organisations"][:5], "top_states": data["buyers"]["states"][:5],
                "top_winners": data["bidders"]["top_winners"][:5], "insights": data["insights"], "origins": data["data_origin"]}

    def top_bidders(self, query: str, window: str = "24m") -> dict:
        q = parse(query)
        q.statuses = []
        data = analytics.tender_analytics(self.db, q, window=window, feed_limit=0)
        return {"tool": "top_bidders", "description": q.describe(), "window": window, "winners": data["bidders"]["top_winners"][:10],
                "participants": data["bidders"]["top_participants"][:5], "tenders_with_bid_data": data["bidders"]["tenders_with_bid_data"],
                "origins": data["data_origin"]}

    def company_profile(self, name: str) -> dict:
        hits = analytics.company_search(self.db, name, limit=5)
        if not hits:
            return {"tool": "company_profile", "found": False, "name": name}
        b = self.db.get(Bidder, hits[0]["id"])
        p = analytics.company_profile(self.db, b)
        return {"tool": "company_profile", "found": True, "company": p["company"], "kpis": p["kpis"], "top_buyers": p["top_buyers"][:5],
                "competitors": p["competitors"][:5], "states": p["states"][:5], "other_matches": hits[1:]}

    def compare_l1_prices(self, query: str, n: int = 20) -> dict:
        q = parse(query)
        q.statuses = ["awarded"]
        q.sort = "newest"
        res = search(self.db, q, page=1, page_size=min(max(n, 1), 50), user_id=self.user_id)
        ids = [t.id for t in res.items]
        l1 = analytics.l1_map(self.db, ids)
        rows = []
        for t in res.items:
            d = l1.get(t.id)
            if not d or not d.get("price"):
                continue
            pct = round((d["price"] - t.estimated_value) / t.estimated_value * 100, 1) if t.estimated_value else None
            rows.append({"tender": tender_brief(t), "l1_price": d["price"], "l1_bidder": d["bidder"], "estimate": t.estimated_value, "pct_vs_estimate": pct})
        pcts = [r["pct_vs_estimate"] for r in rows if r["pct_vs_estimate"] is not None]
        stats = {"n": len(rows), "median_pct_vs_estimate": round(median(pcts), 1) if pcts else None,
                 "min_pct": min(pcts) if pcts else None, "max_pct": max(pcts) if pcts else None,
                 "median_l1": median([r["l1_price"] for r in rows]) if rows else None}
        return {"tool": "compare_l1_prices", "description": q.describe(), "rows": rows, "stats": stats,
                "origins": _origins([r["tender"] for r in rows])}

    def get_tender(self, tender_id: str) -> dict:
        t = self._resolve_tender(tender_id)
        if not t:
            return {"tool": "get_tender", "found": False, "tender_id": tender_id}
        d = tender_brief(t)
        d["eligibility"] = t.eligibility[:800]
        d["scope_of_work"] = t.scope_of_work[:600]
        return {"tool": "get_tender", "found": True, "tender": d}

    def analyse_eligibility(self, tender_id: str) -> dict:
        t = self._resolve_tender(tender_id)
        if not t:
            return {"tool": "analyse_eligibility", "found": False, "tender_id": tender_id}
        rep = self.db.scalar(select(AnalysisReport).where(AnalysisReport.tender_id == t.id, AnalysisReport.workspace_id == self.workspace_id,
                                                          AnalysisReport.status == "done").order_by(AnalysisReport.id.desc()))
        profile = self.db.scalar(select(CompanyProfile).where(CompanyProfile.workspace_id == self.workspace_id))
        if rep:
            readiness = rep.readiness
            basis = f"analysis report #{rep.id} of the uploaded documents"
        else:
            refs = [ex.PageRef(doc="Tender notice (eligibility section)", doc_id=0, page=1, label="listing", text=t.eligibility or "")]
            elig = [f.dict() for f in ex.extract_eligibility(refs, t.estimated_value)]
            report = {"eligibility": [e for e in elig if e["field"] != "disqualification"], "documents": [], "risks": [], "contradictions": [],
                      "disqualification": [e for e in elig if e["field"] == "disqualification"]}
            readiness = assess(report, profile, t.closing_date)
            basis = "the eligibility text on the tender listing (upload the full documents for a complete check)"
        return {"tool": "analyse_eligibility", "found": True, "tender": tender_brief(t), "readiness": readiness, "basis": basis}


def _origins(items: list[dict]) -> dict:
    c: dict[str, int] = {}
    for i in items:
        c[i.get("data_origin", "unknown")] = c.get(i.get("data_origin", "unknown"), 0) + 1
    return c


TENDER_ID_RE = re.compile(r"\b(TL-\d{2}-\d{4,}|GEM/\d{4}/[A-Z]/\d+|\d{4}_[A-Z][A-Z0-9]+_\d+_\d+)\b", re.I)


def route(text: str, context: dict) -> tuple[str, dict]:
    t = text.strip()
    low = t.lower()
    tid = TENDER_ID_RE.search(t)
    if re.search(r"\b(qualif|eligib|can (?:we|i) bid|analy[sz]e this tender|do (?:we|i) meet)", low):
        ident = tid.group(1) if tid else context.get("last_tender_id")
        if ident:
            return "analyse_eligibility", {"tender_id": ident}
    if re.search(r"\b(compare|comparison)\b.*\b(price|l1|rate|winning)|\b(l1|winning) (price|rate)s?\b", low):
        m = re.search(r"\blast\s+(\d+)", low)
        q = re.sub(r"\b(compare|the|winning|l1|prices?|rates?|of|last|\d+|similar|tenders?|for)\b", " ", low)
        return "compare_l1_prices", {"query": " ".join(q.split()) or context.get("last_text", ""), "n": int(m.group(1)) if m else 20}
    if re.search(r"\b(which|what|top|who)\b.*\b(compan(?:y|ies)|bidders?|contractors?|suppliers?|vendors?|firms?)\b.*\b(win|won|bid|compete|frequent)", low) or re.search(r"\bwho (wins|won|bids)\b", low):
        q = re.sub(r"\b(which|what|top|who|companies|company|bidders?|contractors?|suppliers?|vendors?|firms?|frequently|often|usually|win|wins|won|bid|bids|on|in|for|tenders?)\b", " ", low)
        return "top_bidders", {"query": " ".join(q.split())}
    m = re.search(r"(?:profile|track record|history)\s+(?:of|for)\s+(.+)$|tell me about\s+(.+)$", low)
    if m:
        return "company_profile", {"name": (m.group(1) or m.group(2)).strip(" ?.")}
    if re.search(r"\b(market size|how many|total value|trend|analytics|demand for|how big)\b", low):
        q = re.sub(r"\b(market size|how many|total value|trend|analytics|demand for|how big|is the|what is|of|the|are there)\b", " ", low)
        return "tender_analytics", {"query": " ".join(q.split()), "window": "12m"}
    if tid and len(t) < 40:
        return "get_tender", {"tender_id": tid.group(1)}
    if re.search(r"^(show )?(more|next( page)?)\b", low) and context.get("last_tool") == "search_tenders":
        return "search_tenders", {"query": "", "page": int(context.get("page", 1)) + 1, "followup": True}
    return "search_tenders", {"query": t}


def summarise(result: dict) -> str:
    tool = result["tool"]
    note = ""
    origins = result.get("origins") or {}
    if origins.get("synthetic"):
        note = "\n\n_Includes synthetic demo records (badged “Demo data”) — not live opportunities._"
    if tool == "search_tenders":
        if not result["total"]:
            return f"No tenders found for **{result['description']}**. Try fewer filters or a broader keyword." + note
        lines = [f"Found **{result['total']:,}** tenders for **{result['description']}**. Top results:"]
        for t in result["items"][:6]:
            lines.append(f"- [{t['public_id']}](/tenders/{t['id']}) {t['title'][:90]} — {t['buyer']['name'] if t['buyer'] else '—'}, "
                         f"{t['state'] or t['country']}, {t['estimated_value_display']}, closes {(t['closing_date'] or '')[:10]}")
        return "\n".join(lines) + note
    if tool == "tender_analytics":
        m = result["market"]
        lines = [f"**Market for {result['description']}** (last {result['window']}): {m['tenders']:,} tenders worth {format_inr(m['total_value'])}; "
                 f"{m['active']['count']:,} open ({format_inr(m['active']['value'])}), {m['awarded']['count']:,} awarded."]
        if result["top_buyers"]:
            lines.append("Top buyers: " + ", ".join(f"{b['name']} ({format_inr(b['value'])})" for b in result["top_buyers"][:3]) + ".")
        if result["top_states"]:
            lines.append("Top states: " + ", ".join(f"{s['state']} ({s['count']})" for s in result["top_states"][:3]) + ".")
        for k in ("bidders",):
            if result["insights"].get(k):
                lines.append(result["insights"][k])
        return "\n".join(lines) + note
    if tool == "top_bidders":
        ws = [w for w in result["winners"] if w["won"]]
        if not ws:
            return f"No bid outcome data found for **{result['description']}**." + note
        lines = [f"Companies winning **{result['description']}** tenders (last {result['window']}, {result['tenders_with_bid_data']:,} tenders with bid data):"]
        for w in ws[:8]:
            wr = w["win_rate"]
            rate = f"{wr['value']}% win rate" if wr["value"] is not None else f"win rate n/a ({wr['decided']} decided bids)"
            lines.append(f"- [{w['name']}](/companies/{w['id']}): {w['won']} won of {w['participated']} bids, {format_inr(w['value_won'])} won, {rate}")
        return "\n".join(lines) + note
    if tool == "company_profile":
        if not result["found"]:
            return f"No company matching “{result['name']}” was found in the bid records."
        k = result["kpis"]
        wr = k["win_rate"]
        rate = f"{wr['value']}%" if wr["value"] is not None else f"not reliable ({wr['note']})"
        lines = [f"**[{result['company']['name']}](/companies/{result['company']['id']})** — {k['participated']} bids, {k['won']} won, {k['lost']} lost, "
                 f"{k['pending']} pending; awarded value {format_inr(k['awarded_value'])}; win rate {rate}."]
        if result["top_buyers"]:
            lines.append("Main buyers: " + ", ".join(b["buyer"]["name"] for b in result["top_buyers"][:3]) + ".")
        if result["competitors"]:
            lines.append("Frequent rivals: " + ", ".join(c["bidder"]["name"] for c in result["competitors"][:3]) + ".")
        return "\n".join(lines)
    if tool == "compare_l1_prices":
        s = result["stats"]
        if not s["n"]:
            return f"No awarded tenders with L1 prices found for **{result['description']}**." + note
        lines = [f"Winning (L1) prices for the last **{s['n']}** awarded tenders matching **{result['description']}**:"]
        if s["median_pct_vs_estimate"] is not None:
            lines.append(f"Median L1 was **{s['median_pct_vs_estimate']:+.1f}%** vs estimate (range {s['min_pct']:+.1f}% to {s['max_pct']:+.1f}%).")
        for r in result["rows"][:8]:
            pct = f" ({r['pct_vs_estimate']:+.1f}% vs est.)" if r["pct_vs_estimate"] is not None else ""
            lines.append(f"- [{r['tender']['public_id']}](/tenders/{r['tender']['id']}) {r['tender']['title'][:70]}: L1 {format_inr(r['l1_price'])} by {r['l1_bidder']['name']}{pct}")
        return "\n".join(lines) + note
    if tool == "get_tender":
        if not result["found"]:
            return f"No tender with ID {result['tender_id']}."
        t = result["tender"]
        return (f"**[{t['public_id']}](/tenders/{t['id']})** {t['title']}\n- Buyer: {t['buyer']['name'] if t['buyer'] else '—'}\n"
                f"- Value: {t['estimated_value_display']}, EMD: {format_inr(t['emd']) if t['emd'] else 'Refer docs'}\n- Closes: {(t['closing_date'] or '')[:16]}\n"
                f"- Status: {t['status']}\n- Source: {t['source_url'] or '—'}") + ("\n\n_Demo record._" if t["data_origin"] == "synthetic" else "")
    if tool == "analyse_eligibility":
        if not result["found"]:
            return f"No tender with ID {result['tender_id']}."
        r = result["readiness"]
        lines = [f"**{r['status_label']}** for [{result['tender']['public_id']}](/tenders/{result['tender']['id']}) — {r['basis']}", f"_Based on {result['basis']}._"]
        for q in r["requirements"][:8]:
            mark = {"met": "✔", "not_met": "✘", "unknown": "?", "info": "ℹ"}[q["status"]]
            lines.append(f"{mark} {q['label']}: {q['detail']}")
        if r["recommendations"]:
            lines.append("Next steps: " + " ".join(r["recommendations"][:3]))
        return "\n".join(lines)
    return json.dumps(result)[:1500]


def run_turn(db: Session, workspace_id: int, user_id: int, text: str, context: dict, llm: BaseLLM | None = None) -> tuple[str, list[dict], dict, dict]:
    """Returns (answer_markdown, tool_calls, payload, new_context)."""
    tools = Tools(db, workspace_id, user_id)
    llm = llm or get_llm()
    calls: list[dict] = []

    if llm.available and llm.name == "anthropic":
        try:
            return _llm_loop(llm, tools, text, context)
        except Exception:
            pass  # fall back to the deterministic router

    name, args = route(text, context)
    if name == "search_tenders":
        base = None
        if args.get("followup"):
            base = context.get("last_filters")
            args = {"query": context.get("last_text", ""), "page": args["page"]}
        else:
            # Contextual follow-up: a short refinement ("only in Kolkata", "above 1 crore") reuses the last filters.
            probe = parse(text)
            if context.get("last_filters") and not probe.any_of and not probe.tender_id and len(text.split()) <= 8:
                base = context["last_filters"]
        result = tools.search_tenders(args["query"], page=args.get("page", 1), base=base)
    else:
        result = getattr(tools, name)(**args)
    calls.append({"name": name, "arguments": args})
    answer = summarise(result)
    new_ctx = dict(context)
    new_ctx["last_tool"] = name
    if name == "search_tenders":
        new_ctx["last_filters"] = result["filters"]
        new_ctx["last_text"] = result["filters"].get("text") or text
        new_ctx["page"] = result["page"]
        if result["items"]:
            new_ctx["last_tender_id"] = result["items"][0]["public_id"]
    if name in ("get_tender", "analyse_eligibility") and result.get("found"):
        new_ctx["last_tender_id"] = result["tender"]["public_id"]
    return answer, calls, result, new_ctx


def _llm_loop(llm: BaseLLM, tools: Tools, text: str, context: dict) -> tuple[str, list[dict], dict, dict]:
    messages: list[dict] = []
    if context.get("last_text"):
        messages.append({"role": "user", "content": f"(Previous question: {context['last_text']})"})
        messages.append({"role": "assistant", "content": "Noted."})
    messages.append({"role": "user", "content": text})
    calls, last_result = [], {}
    for _ in range(4):
        turn = llm.chat_with_tools(SYSTEM, messages, TOOLS)
        if not turn.tool_calls:
            final = turn.text.strip()
            break
        messages.append({"role": "assistant", "content": turn.text, "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in turn.tool_calls]})
        for c in turn.tool_calls:
            fn = getattr(tools, c.name, None)
            if fn is None or c.name.startswith("_"):
                result = {"error": f"unknown tool {c.name}"}
            else:
                try:
                    result = fn(**c.arguments)
                except TypeError as e:
                    result = {"error": str(e)}
            calls.append({"name": c.name, "arguments": c.arguments})
            last_result = result
            compact = json.dumps(result, default=str)[:12000]
            messages.append({"role": "tool", "tool_call_id": c.id, "content": compact})
    else:
        final = summarise(last_result) if last_result else "I could not complete that request."
    if not final and last_result:
        final = summarise(last_result)
    new_ctx = dict(context)
    new_ctx["last_text"] = text
    if last_result.get("tool") == "search_tenders":
        new_ctx["last_filters"] = last_result["filters"]
    return final, calls, last_result, new_ctx
