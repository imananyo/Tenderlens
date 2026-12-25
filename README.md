# Tenderlens

An original AI-powered tender intelligence platform for Indian contractors, suppliers, manufacturers and MSMEs: tender search, AI document analysis with page citations, results and L1 prices, competitor, buyer and product intelligence, alerts, global tenders, a tool-using assistant, plans and an admin console.

> Inspired by the publicly visible features of tenderkart.in (see `docs/REFERENCE_ANALYSIS.md`). No code, branding, copy or assets were copied.

## Run it (Windows, local)

Double-click **`Start Tenderlens.cmd`** (first run installs dependencies and builds the web app), then open http://localhost:3410.

- Admin sign-in: `admin@tenderlens.local` / `Admin@12345` (change in Settings → Account)
- Stop: **`Stop Tenderlens.cmd`**
- Dev mode with hot reload: `powershell -File scripts\start.ps1 -Dev`
- API docs (OpenAPI): http://127.0.0.1:8410/docs
- Data, uploads, email outbox and logs: `%LOCALAPPDATA%\Tenderlens\`

Local mode runs an in-process scheduler (APScheduler). A fresh clone uses SQLite; set `DATABASE_URL` in `.env` to use PostgreSQL, which is what the main install runs on (`scripts\postgres.ps1` manages a portable, per-user PostgreSQL 17). A Docker stack (PostgreSQL, Redis, API, Celery worker and beat, web) is defined in `docker-compose.yml` but has not been run yet. See `docs/DEPLOY.md`.

## AI

| Setting | Behaviour |
|---|---|
| `LLM_PROVIDER=auto` (default) | Claude if `ANTHROPIC_API_KEY` is set, else local Ollama (`qwen2.5:3b`) if running, else rules-only |
| `anthropic` | Claude Messages API (paid; uses tool calling for the assistant and structured output for extraction) |
| `ollama` | Local, free |
| `none` | Deterministic extraction + retrieval only |

Extraction is rule-based first and always cited. AI-extracted items are kept only if their quote is actually on the cited page. Eligibility verdicts are computed by code, not the model.

Scanned PDFs are read with Tesseract if it is installed, otherwise with RapidOCR, which is installed with the Python requirements. OCR on a CPU takes several seconds per page.

GeM bid documents have their own form parser. Links to buyer attachments (terms, specifications, scope of work) are followed where the host's robots.txt allows it; the rest are listed for manual download.

## Data

The main install holds 55,696 tenders collected from official public sources (count taken from its database in December 2026, last updated 4 December): 54,105 from GeM and 1,591 from the World Bank. A fresh clone starts empty and fills as the connectors run.

| Source | Status |
|---|---|
| Government e-Marketplace (GeM) bids | Live. Public All Bids listing, read hourly, with a full re-read each night for extensions and cancellations |
| GeM results | Live. Public result pages: bidders, offered prices, L1 rank and awards |
| World Bank procurement notices | Live. Official public API, every 6 hours |
| CPPP and state portals on the NIC GePNIC platform (29) | Connector written for the public "Latest Active Tenders" listing, not yet verified live: the portals were down for maintenance when it was built. No records from these yet |
| CSV, Excel and saved portal pages | Import in Admin → Import & jobs. Rows are marked unverified |
| IREPS, Maharashtra | Off: robots.txt disallows crawling |
| UNGM, ADB | Off: automated requests returned HTTP 403 |

Tenderlens does not bypass CAPTCHAs, logins or bot protection, and it checks robots.txt for GeM and the NIC portals on every run. Synthetic tenders exist only as test fixtures (`SEED_DEMO_DATA=false` by default).

## Tests

```
cd backend && %LOCALAPPDATA%\Tenderlens\venv\Scripts\python -m pytest -q      # 77 API/service/pipeline tests
cd web && npx vitest run                                                       # unit tests
cd web && npx playwright test                                                  # 9 end-to-end flows on an isolated :8420/:3420 instance
```

## Layout

```
backend/app/   core (config, db, auth, deps) · models · api (routers) · services (search, query parser, analytics, alerts, exports, plans)
               ai (llm providers, embeddings, extract, extractors, pipeline, readiness, rag, assistant) · ingestion (framework, runner, connectors)
               worker (jobs, APScheduler fallback, Celery) · payments (sandbox gateway)
backend/alembic/  migrations          web/src/   Next.js app router pages, components, typed API client
docs/          REFERENCE_ANALYSIS · FEATURE_SPECIFICATION · UI_UX_SPECIFICATION · SYSTEM_ARCHITECTURE · DEPLOY
               FEATURE_STATUS (snapshot from 2026-11-28; this README is newer)
```
