from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.logging import log, new_request_id, request_id_var, setup_logging

logger = logging.getLogger("tenderlens.http")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    from app.bootstrap import init
    from app.worker.jobs import start_scheduler

    init()
    start_scheduler()
    yield


def create_app(run_lifespan: bool = True) -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Tenderlens API", version="1.0.0", lifespan=lifespan if run_lifespan else None,
                  description="Tender intelligence platform API. Synthetic demo records are labelled data_origin=synthetic.")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()], allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or new_request_id()
        token = request_id_var.set(rid)
        t0 = time.time()
        try:
            response = await call_next(request)
        except Exception as e:  # pragma: no cover - logged and turned into a 500
            log(logger, "unhandled error", logging.ERROR, path=request.url.path, error=repr(e))
            response = JSONResponse({"detail": "Internal server error", "request_id": rid}, status_code=500)
        finally:
            request_id_var.reset(token)
        response.headers["x-request-id"] = rid
        if request.url.path.startswith("/api") and request.url.path != "/api/health":
            log(logger, "request", method=request.method, path=request.url.path, status=response.status_code, ms=round((time.time() - t0) * 1000))
        return response

    from app.api import admin, auth, billing, documents, engage, intel, public_v1, tenders, workspace

    for r in (auth.router, workspace.router, tenders.router, tenders.saved_router, intel.router, documents.router, engage.router,
              billing.router, admin.router, public_v1.router):
        app.include_router(r)

    @app.get("/api/health")
    def health():
        from sqlalchemy import text

        from app.core.db import SessionLocal

        db = SessionLocal()
        try:
            db.execute(text("select 1"))
            ok = True
        except Exception:
            ok = False
        finally:
            db.close()
        return {"status": "ok" if ok else "degraded", "database": ok, "environment": s.environment, "task_backend": s.task_backend}

    return app


app = create_app()
