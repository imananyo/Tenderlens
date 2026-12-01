# Tenderlens — Feature Specification

Tenderlens is an original AI-powered tender intelligence platform for Indian contractors, suppliers, manufacturers and MSMEs. Ten modules; each lists **scope**, **behaviour rules**, and **acceptance checks** (mapped to automated tests where possible).

Global rules
- **Data provenance** on every record: `data_origin ∈ {verified, synthetic, unverified_import}`. Synthetic rows always carry a visible "Demo data" badge and are excluded from alerts/email unless the user enables "include demo data". Never presented as live opportunities.
- **Every number is computed by the backend** from stored rows; the LLM never invents counts, prices or eligibility.
- Indian formatting: ₹, lakh (L), crore (Cr), `en-IN` grouping.
- Feature limits come from the `plan_features` table (configurable), enforced by `services/usage.py`.

---

## M1 Live tender discovery
Search fields: title, keywords, tender ID / source ID, organisation, department, state, city, portal, category, value, closing date.
Filters: status (active / closed / under_evaluation / awarded / cancelled), value range, EMD range, state(s), organisation(s), industry/category, tender type (open / limited / single / EOI / auction), procurement type (works / goods / services), published & closing windows (today / 7d / 30d / custom), data origin.
Query language (parsed server-side, `services/query_parser.py`):
- multiple keywords: `solar, inverter` (OR) — `solar inverter` (AND)
- negative keywords: `-maintenance` or "Exclude" chips
- value expressions: `> 50 lakh`, `< 2 cr`, `between 10 L and 1 Cr`
- quoted phrases, tender-ID detection (`2026_NHAI_277028_1`, `GEM/2026/B/…`).
Semantic search: embeddings (Ollama `nomic-embed-text`, or hashed fallback) blended with keyword rank (hybrid score); `mode=semantic|keyword|hybrid`.
Suggestions: typeahead over titles, organisations, categories, states (`/api/search/suggest`).
Sorting: relevance, newest, closing soon, value high→low / low→high. Pagination 10/20/50.
Saved searches (name + query JSON, can be turned into an alert). Export CSV / XLSX (row cap from plan).
Detail page: every listed field + documents, BOQ, corrigenda, timeline, results, official source link, status, last updated, provenance badge.

Acceptance: negative keyword removes matches; value expression filters correctly; export file opens with same rows as the list; synthetic badge present.

## M2 AI tender document analysis
Upload PDF, DOCX, XLSX/XLS/CSV, TXT (multi-file per analysis; size limit configurable).
Pipeline (`ai/pipeline.py`), each stage logged on the `document_extractions` row:
1. store file (sha256 dedupe) → 2. extract text per page (PyMuPDF → pdfplumber tables; python-docx paragraphs/tables with synthetic page breaks every ~3,000 chars; openpyxl sheets as pages) → 3. OCR fallback with Tesseract when a page has < 30 chars of text and Tesseract is installed (status `ocr_unavailable` otherwise) → 4. classify document type (NIT / RFP / BOQ / technical spec / corrigendum / eligibility / contract / other) by rules + optional LLM → 5. chunk (~1,200 chars, page-anchored) → 6. **deterministic extractors** (regex/heuristics for amounts, dates, EMD, turnover, experience, certifications, document checklist, BOQ tables) each producing `{value, quote, file, page}` → 7. LLM structured extraction (JSON schema) over the most relevant chunks, **post-validated: a field is kept only if its cited quote is found on the cited page** → 8. report assembly → 9. RAG Q&A.
Report sections: A Overview, B Eligibility, C Scope, D Required documents, E Risks, F Bid readiness, plus Key dates, Financials, Contradictions (conflicting values for the same field across pages/files).
Bid readiness (`ai/readiness.py`, deterministic): compares requirements with the user's company profile (turnover, years, certifications, registrations, past project values, states). Each requirement → met / not met / unknown. Status: **Eligible** (all hard requirements met), **Potentially eligible** (no failures, some unknown), **Not eligible** (any hard failure). Risk score 0–100 from weighted risk flags; readiness score = met / evaluable requirements, minus missing-document penalty. Recommendations are generated from unmet items.
Follow-up assistant: retrieval (BM25 + embeddings) over chunks; answer must cite `[file p.N]`; if retrieval finds nothing relevant, answer "not found in the uploaded documents". Suggested questions list.
Acceptance: test fixture PDF → extracted EMD/turnover with correct page; requirement absent from document never appears; Q&A cites pages.

## M3 Tender results & L1 intelligence
Per tender: bidders with quoted price, rank (L1…Ln), technical status, financial status, award flag, AOC details (awarded value, date, contractor). BOQ comparison: item × bidder matrix with unit/total price, min highlighted, % difference vs L1 and vs estimate. Results search page (awarded / under evaluation). Downloads: CSV/XLSX of bids and BOQ comparison.

## M4 Competitor intelligence
Company search (name, GSTIN, alias). Profile: category, totals (participated / won / lost / pending / tech-rejected), win rate, awarded value, average contract value, top buyers, states, top competitors (co-bidding frequency, head-to-head record), yearly trend, value distribution, historical L1 prices.
**Coverage rule**: win rate shown only if `decided_bids ≥ 5` and `decided / participated ≥ 0.6`; otherwise "insufficient outcome data" with the sample size. Every KPI shows *n* and the data-coverage %.

## M5 Tender analytics
Input: keyword / product, organisation, state, portal + date window (30d / 3m / 6m / 12m / custom). Sections: Market size (count, value, active, under evaluation, awarded), Buyer intelligence (top orgs, state map, portal split, monthly trend), Bidder intelligence (top bidders, top winners, win rates with n, average winning price), Tender feed (status, value, L1 price, winner). One-line insight per section (template-generated from numbers). Export XLSX with one sheet per section.

## M6 Organisation (buyer) intelligence
Profile per buyer: info, published count, total value, active, under evaluation, awarded, average contract size, major suppliers, top bidders, states, categories, monthly activity, tender feed with links.

## M7 Global tenders
Connectors: **World Bank procurement notices API (verified, public JSON)**; UNGM, ADB, AfDB configured but **disabled** until an access method is verified (they returned HTTP 403 to automated requests during research). Filters: country, organisation/agency, sector, procurement category, value, closing date, funding agency. UI states the number of integrated sources and their freshness — no "global coverage" claim.

## M8 AI tender assistant
Chat with tool calling. Tools: `search_tenders(filters)`, `tender_analytics(query, window)`, `top_bidders(query)`, `company_profile(name)`, `compare_l1_prices(query, n)`, `get_tender(id)`, `analyse_eligibility(tender_id)`. The intent parser converts NL ("road construction in West Bengal > 50 lakh closing in 15 days") into filters deterministically first (`services/query_parser.py`); the LLM (when available) can refine or choose tools. Answers include result links and "source: Tenderlens database, N records, data origin mix". Conversation memory per thread (last filters reused for follow-ups like "only Kolkata").

## M9 Alerts & tracking
Alert criteria: keywords, negative keywords, states, categories, organisations, portals, value range, closing within N days. Frequencies: instant (each ingestion), daily (09:00 IST). Deadline reminders for saved tenders (3 days, 1 day). Status-change monitoring for saved tenders (status, closing date, corrigendum). Delivery: in-app notifications + email (SMTP if configured, otherwise written to an outbox folder and shown in admin) with XLSX attachment. Scheduler: Celery beat when Redis is present; APScheduler in-process otherwise.

## M10 Manufacturer & product intelligence
Product search → demand (tender count/value over time), top buyers, frequent suppliers (winners of tenders with that product), historical unit prices from BOQ/bids (min/median/max per unit), category mix, state demand, **opportunity score** (growth × open value ÷ competition). Approved-makes extraction from BOQ/spec text (brand mentions) with brand → tenders lookup.

---

## Business features
Auth (email + password, bcrypt, JWT access + refresh), profiles, company profile (used by readiness), multi-user workspaces (owner / admin / analyst / viewer), RBAC on endpoints, plans **Free / Pro / Enterprise / Enterprise Plus** with limits in DB, usage tracking per feature per month, saved tenders + notes, personal dashboard, admin dashboard (users, plans, ingestion runs, data health, outbox), data export, API keys (hashed, scoped, rate limited) for `/api/v1/*`, **sandbox payment gateway** (`payments/sandbox.py`) behind a `PaymentGateway` interface (Razorpay adapter skeleton, not active).

## Data engineering
Connector framework (`ingestion/`): `BaseConnector.fetch() → RawRecord` → `normalize() → TenderIn` → validation → dedupe (source+source_id, then fuzzy title+org+closing date fingerprint) → upsert with change detection (content hash; changes recorded in `tender_changes`) → ingestion log (counts, errors, duration) → freshness per source. Retries with exponential backoff. Connectors: `synthetic` (dev), `worldbank` (verified), `csv_import` (user-provided files, `unverified_import`), `rss` (generic, any permitted feed), and documented, disabled adapters for GeM, CPPP, state portals, UNGM, ADB with notes on access methods (CAPTCHA / ToS) — **no CAPTCHA or anti-bot bypass**.
