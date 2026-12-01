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

Local mode uses SQLite and an in-process scheduler because Docker, PostgreSQL and Redis are not installed on this machine. The production stack runs with `docker compose up --build` (PostgreSQL 16, Redis, API, Celery worker and beat, web) — see `docker-compose.yml` and `.env.example`.

## AI

| Setting | Behaviour |
|---|---|
| `LLM_PROVIDER=auto` (default) | Claude if `ANTHROPIC_API_KEY` is set, else local Ollama (`qwen2.5:3b`) if running, else rules-only |
| `anthropic` | Claude Messages API (paid; uses tool calling for the assistant and structured output for extraction) |
| `ollama` | Local, free |
| `none` | Deterministic extraction + retrieval only |

Extraction is rule-based first and always cited. AI-extracted items are kept only if their quote is actually on the cited page. Eligibility verdicts are computed by code, not the model.

OCR for scanned PDFs needs Tesseract (`winget install UB-Mannheim.TesseractOCR`, or set `TESSERACT_CMD`). Without it, scanned pages are reported in the analysis warnings.

## Data

- **Verified**: World Bank procurement notices via the official public API (scheduled every 6 h).
- **Unverified import**: CSV/Excel files uploaded in Admin → Import & jobs.
- **Demo data**: about 3,150 fictional tenders with bids and BOQs, so the analytics have something to show. They are always badged, excluded from alerts unless opted in, and link to `demo.tenderlens.invalid`.
- GeM, CPPP, state portals, UNGM and ADB connectors are registered but **disabled**: their search pages are CAPTCHA- or login-protected, or blocked automated requests (HTTP 403). We do not bypass these. See Admin → Data sources.

## Tests

```
cd backend && %LOCALAPPDATA%\Tenderlens\venv\Scripts\python -m pytest -q      # 39 API/service/pipeline tests
cd web && npx vitest run                                                       # unit tests
cd web && npx playwright test                                                  # 9 end-to-end flows on an isolated :8420/:3420 instance
```

## Layout

```
backend/app/   core (config, db, auth, deps) · models · api (routers) · services (search, query parser, analytics, alerts, exports, plans)
               ai (llm providers, embeddings, extract, extractors, pipeline, readiness, rag, assistant) · ingestion (framework, runner, connectors)
               worker (jobs, APScheduler fallback, Celery) · payments (sandbox gateway)
backend/alembic/  migrations          web/src/   Next.js app router pages, components, typed API client
docs/          REFERENCE_ANALYSIS · FEATURE_SPECIFICATION · UI_UX_SPECIFICATION · SYSTEM_ARCHITECTURE · FEATURE_STATUS
```
