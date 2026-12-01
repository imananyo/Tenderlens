# Feature status (2026-11-28)

Legend: ✅ working and tested · 🟡 working with stated limits · ⛔ not done (reason)

## Modules
| # | Module | Status | Notes |
|---|---|---|---|
| 1 | Live tender discovery | ✅ | Query language (multi-keyword, phrases, negatives, value/closing expressions, tender IDs), hybrid keyword + embedding search, facets, suggestions, sorting, pagination, saved searches, CSV/XLSX export, detail page with source/freshness |
| 2 | AI document analysis | ✅ / 🟡 | PDF/DOCX/XLSX/XLS/CSV/TXT, classification, chunking, cited extraction, contradictions, risk/readiness scores, Q&A with citations, Excel/Markdown export. 🟡 OCR needs Tesseract (not installed here). 🟡 DOCX citations refer to ~3,000-character parts, not pages. 🟡 `qwen2.5:3b` adds a summary in about 1–2 minutes; it rarely produces quotes that pass verification. |
| 3 | Results & L1 | ✅ | Bid table with ranks and statuses, award/AOC, timeline, item × bidder BOQ comparison and Excel export |
| 4 | Competitor intelligence | ✅ | KPIs with coverage rule, outcomes, yearly trend, value buckets, buyers, states, rivals, head-to-head, L1 history, missed opportunities, user-added aliases |
| 5 | Tender analytics | ✅ | Four sections, windows 30d/3m/6m/12m/custom, India tile map, donut/trend/bar charts with table views, Excel export |
| 6 | Organisation intelligence | ✅ | Lifecycle, monthly activity, categories, states, suppliers, bidders, active tenders, feed |
| 7 | Global tenders | 🟡 | World Bank live (verified); UNGM/ADB/AfDB registered but disabled (blocked or unassessed). Plus 150 demo global tenders. |
| 8 | AI assistant | ✅ / 🟡 | Tools for search, analytics, top bidders, company profile, L1 comparison, tender lookup, eligibility; contextual follow-ups. Deterministic router offline; full LLM tool loop when Claude is configured (🟡 not live-tested — no API key) |
| 9 | Alerts & tracking | ✅ | Instant/daily/weekly, preview, Excel attachment, outbox when SMTP not set, deadline reminders, status monitoring, dashboard |
| 10 | Manufacturer & product | ✅ | Demand trend, unit-price stats and scatter, buyers, suppliers, states, opportunity score, brand / approved-make lookup |

## Platform
| Feature | Status | Notes |
|---|---|---|
| Auth, profiles, company profile | ✅ | JWT access/refresh, bcrypt |
| Multi-user workspaces + RBAC | ✅ | owner/admin/analyst/viewer, seat limits from the plan |
| Plans & limits in DB | ✅ | Free / Pro / Enterprise / Enterprise Plus; admin can edit limits |
| Usage metering | ✅ | Per feature per month |
| Payments | 🟡 | Sandbox gateway end to end; Razorpay adapter is a skeleton (no keys) |
| Admin console | ✅ | Sources, runs/errors, users, plan limits, file import, jobs, outbox, re-embedding |
| Public API | ✅ | `/api/v1/tenders` with API keys |
| PostgreSQL / Redis / Celery | 🟡 | Code and compose file ready; **not run on this machine** (no Docker/Postgres/Redis). Local mode uses SQLite + APScheduler. |

## Data connectors
| Source | Status |
|---|---|
| World Bank procurement notices | ✅ official API, verified live (998 notices on first run) |
| CSV/XLSX import | ✅ marked unverified |
| Generic RSS | ✅ code + framework; no Indian portal feed configured yet |
| GeM, CPPP, eTenders, IREPS, DEFPROC, PMGSY, state NIC portals | ⛔ disabled: CAPTCHA/login-protected search; no bypass by design |
| UNGM, ADB | ⛔ disabled: HTTP 403 to automated requests during research |

## Known gaps / next steps
- Install Tesseract to enable OCR; optionally run the Admin "Re-embed tenders with Ollama" job to switch semantic search from hashed vectors to `nomic-embed-text`.
- Add an Anthropic key to test the Claude tool loop and structured extraction live.
- Run the docker-compose stack on a machine with Docker to verify PostgreSQL and Celery.
- Indian portal data needs a permitted access route (official data sharing, licensed feed, or user file imports).
