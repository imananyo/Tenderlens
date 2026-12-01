# Tenderlens — System Architecture

```
                 ┌──────────────────────────── web/ (Next.js 15, React, TS, Tailwind, shadcn-style UI, Recharts)
 Browser ───────►│  pages call /api/* through a thin typed client (no business logic in components)
                 └───────────────┬─────────────
                                 │ HTTP (rewrite /api → backend :8000)
                 ┌───────────────▼──────────────────────────────────────────────┐
                 │ backend/app (FastAPI, Pydantic v2, SQLAlchemy 2)             │
                 │  api/        routers (auth, tenders, results, companies,    │
                 │              buyers, analytics, products, global, documents, │
                 │              assistant, alerts, billing, admin, v1 public)   │
                 │  services/   search, query_parser, analytics, competitor,    │
                 │              buyer, product, export, alerts, notifications,  │
                 │              usage/plans, billing                            │
                 │  ai/         llm providers, embeddings, doc pipeline,        │
                 │              extractors, readiness, rag, assistant tools     │
                 │  ingestion/  connector framework + connectors + runner       │
                 │  worker/     Celery app & tasks | APScheduler fallback       │
                 └───────┬───────────────────────┬────────────────┬─────────────┘
                         │                       │                │
                 PostgreSQL (prod) /      Redis (prod: Celery   Ollama / Claude API
                 SQLite (local dev)       broker, cache)        (configurable provider)
```

## Runtime modes
| Concern | Production (docker-compose) | Local dev on this laptop |
|---|---|---|
| DB | PostgreSQL 16 (`DATABASE_URL=postgresql+psycopg://…`) | SQLite file in `%LOCALAPPDATA%\Tenderlens\data` |
| Jobs | Celery worker + beat on Redis | `TASK_BACKEND=inline` → APScheduler in the API process; doc analysis in a thread |
| Full text | Postgres `ILIKE` + trigram-ready indexes; embeddings in a JSON/float column (pgvector optional) | same SQL, SQLite LIKE |
| LLM | `LLM_PROVIDER=anthropic` (Claude) or `ollama` | `ollama` (qwen2.5:3b) if running, else `none` (deterministic only) |
| Email | SMTP | outbox folder (`data/outbox/*.eml`) |

All code paths are identical; only settings differ. Alembic migrations are dialect-neutral.

## Backend packages
- `core/config.py` — pydantic-settings; `core/db.py` — engine/session; `core/security.py` — bcrypt + JWT + API keys; `core/deps.py` — current user, workspace, role guard, feature/limit guard; `core/logging.py` — JSON structured logs with request id.
- `models/` — SQLAlchemy models (see DATABASE.md section below).
- `services/query_parser.py` — NL/filter-string → `TenderQuery` (keywords, negatives, phrases, value range, states, status, closing window, tender id). Used by search, alerts, assistant.
- `services/search.py` — builds SQL from `TenderQuery`, hybrid ranking with embeddings, suggestions, facets.
- `ai/llm.py` — `LLMProvider` protocol: `complete(messages, json_schema?)`, `chat_with_tools(messages, tools)`; implementations Anthropic (HTTP Messages API), Ollama (`/api/chat`), Mock (tests), None.
- `ai/pipeline.py` — document analysis stages (see FEATURE_SPECIFICATION M2), persisted per stage.
- `ingestion/base.py` — `BaseConnector` (`key`, `name`, `official_source`, `access_method`, `enabled`, `fetch(since)`, `normalize(raw)`); `ingestion/runner.py` — validate, dedupe, upsert, change detection, retry, logs.

## Data flow: ingestion
`scheduler → runner.run(connector)` → `fetch()` (paged, retry ×3, backoff) → `normalize()` → `validate()` (required fields, dates sane, value ≥ 0) → `fingerprint()` → upsert `tenders` (+`tender_sources`) → `tender_changes` on hash change → `ingestion_runs` row (fetched/inserted/updated/skipped/failed, error samples) → `alerts.match_new(tender_ids)`.

## Data flow: document analysis
`POST /api/documents` (files) → `analysis_reports` row status `queued` → task → stages update `progress` JSON → report JSON stored → UI polls `GET /api/documents/{id}` → Q&A `POST /api/documents/{id}/ask`.

## Security
JWT (HS256, 30-min access, 14-day refresh), bcrypt, RBAC (owner/admin/analyst/viewer) per workspace, platform admin flag, API keys hashed (sha256) with prefix display, CORS restricted, upload type/size validation, no secrets in logs, SSRF guard on connector URLs (allow-listed hosts).

## Database (normalized, Alembic)
users · workspaces · workspace_members · company_profiles · plans · plan_features · subscriptions · payments · usage_events · api_keys ·
portals · buyers (organisations/departments) · categories · tenders · tender_sources · tender_documents · tender_changes · corrigenda · boq_items ·
bidders (companies, with aliases) · bidder_aliases · bid_submissions · bid_boq_prices · tender_results ·
saved_tenders · saved_searches · alerts · notifications · analysis_reports · analysis_documents · document_extractions · document_chunks · assistant_threads · assistant_messages · ingestion_runs · ingestion_errors · global_tenders (same tenders table with `scope='global'`).

Key indexes: `tenders(status, closing_date)`, `tenders(state)`, `tenders(buyer_id)`, `tenders(category_id)`, `tenders(published_date)`, unique `(portal_id, source_tender_id)`, unique `tenders.fingerprint`, `bid_submissions(tender_id, rank)`, `bid_submissions(bidder_id)`, unique `bidders.normalized_name`, `usage_events(workspace_id, feature, created_at)`.

## Testing
pytest (API, services, pipeline with generated PDF/DOCX/XLSX fixtures, connectors with recorded fixtures), Vitest (formatters, query helpers, components), Playwright (search → detail, upload → report, analytics, assistant, alerts) against a test instance with mock LLM.

## Decisions log
- SQLite fallback locally because Docker/Postgres/Redis are not installed on the dev machine; compose file provided for the real stack.
- Deterministic extraction first, LLM second, quote-verification always — prevents invented requirements.
- Hex-tile India map instead of shapefile to avoid licensing issues and keep bundle small.
