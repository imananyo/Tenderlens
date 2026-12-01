from __future__ import annotations

import shutil
from pathlib import Path

import httpx

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.ai import rag
from app.ai.extract import SUPPORTED
from app.ai.llm import get_llm, provider_status
from app.ai.pipeline import create_report, refresh_readiness
from app.core.config import get_settings
from app.core.deps import Ctx, get_ctx
from app.models import AnalysisMessage, AnalysisReport, Tender
from app.services.exports import to_xlsx
from app.services.serializers import iso
from app.worker.jobs import enqueue_analysis

router = APIRouter(prefix="/api/documents", tags=["ai-analysis"])


def _out(r: AnalysisReport, full: bool = False) -> dict:
    d = {"id": r.id, "title": r.title, "status": r.status, "tender_id": r.tender_id, "created_at": iso(r.created_at), "finished_at": iso(r.finished_at),
         "progress": r.progress, "error": r.error, "llm_provider": r.llm_provider,
         "documents": [{"id": x.id, "filename": x.filename, "doc_type": x.doc_type, "pages": x.page_count, "size_bytes": x.size_bytes} for x in r.documents],
         "readiness_status": (r.readiness or {}).get("status_label")}
    if full:
        d["report"] = r.report
        d["readiness"] = r.readiness
    return d


def _get(ctx: Ctx, rid: int) -> AnalysisReport:
    r = ctx.db.get(AnalysisReport, rid)
    if not r or r.workspace_id != ctx.workspace.id:
        raise HTTPException(404, "Analysis not found")
    return r


@router.post("")
async def upload(files: list[UploadFile] = File(...), tender_id: int | None = Form(None), title: str | None = Form(None), ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("analyst")
    s = get_settings()
    if not files:
        raise HTTPException(422, "Upload at least one file")
    if len(files) > 12:
        raise HTTPException(422, "At most 12 files per analysis")
    payload = []
    total = 0
    for f in files:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in SUPPORTED:
            raise HTTPException(415, f"{f.filename}: unsupported type. Allowed: {', '.join(sorted(SUPPORTED))}")
        data = await f.read()
        total += len(data)
        if len(data) > s.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"{f.filename} exceeds {s.max_upload_mb} MB")
        if ext == ".pdf" and not data.startswith(b"%PDF"):
            raise HTTPException(415, f"{f.filename} is not a valid PDF")
        payload.append((f.filename or f"file{ext}", data, f.content_type or ""))
    if tender_id and not ctx.db.get(Tender, tender_id):
        raise HTTPException(404, "Tender not found")
    ctx.meter("ai_analysis", meta={"files": len(files), "bytes": total})
    rep = create_report(ctx.db, ctx.workspace.id, ctx.user.id, payload, tender_id, title, s.uploads_dir)
    mode = enqueue_analysis(rep.id)
    ctx.db.refresh(rep)
    return {**_out(rep), "queued_via": mode}


@router.post("/from-tender/{tender_id}")
def from_tender(tender_id: int, ctx: Ctx = Depends(get_ctx)):
    """Analyse a GeM tender without uploading: fetch its public bid PDF and the attachments we may download."""
    from app.ai.fetch_docs import gem_bundle

    ctx.require_role("analyst")
    t = ctx.db.get(Tender, tender_id)
    if not t:
        raise HTTPException(404, "Tender not found")
    url = t.source_url or ""
    if "bidplus.gem.gov.in/" not in url or not any(k in url for k in ("showbidDocument", "showradocumentPdf", "showdirectradocumentPdf")):
        raise HTTPException(422, "Automatic document download is available for GeM bids only. Download the documents from the portal and upload them.")
    try:
        bundle = gem_bundle(url)
    except (ValueError, httpx.HTTPError) as e:
        raise HTTPException(502, f"Could not download the bid document from GeM: {e}") from e
    ctx.meter("ai_analysis", meta={"files": len(bundle.files), "auto": True})
    rep = create_report(ctx.db, ctx.workspace.id, ctx.user.id, bundle.files, tender_id, None, get_settings().uploads_dir)
    rep.report = {"pending_manual_documents": bundle.manual}
    ctx.db.commit()
    mode = enqueue_analysis(rep.id)
    ctx.db.refresh(rep)
    return {**_out(rep), "queued_via": mode, "downloaded": [f[0] for f in bundle.files], "manual": bundle.manual}


@router.get("")
def list_reports(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(AnalysisReport).where(AnalysisReport.workspace_id == ctx.workspace.id).order_by(AnalysisReport.id.desc()).limit(100)).all()
    return [_out(r) for r in rows]


@router.get("/ai-status")
def ai_status():
    from app.ai.extract import ocr_available

    engine = ocr_available()
    return {**provider_status(), "ocr_available": bool(engine), "ocr_engine": engine}


@router.get("/{rid}")
def get_report(rid: int, ctx: Ctx = Depends(get_ctx)):
    r = _get(ctx, rid)
    d = _out(r, full=True)
    d["messages"] = [{"role": m.role, "content": m.content, "citations": m.citations, "created_at": iso(m.created_at)}
                     for m in ctx.db.scalars(select(AnalysisMessage).where(AnalysisMessage.report_id == r.id).order_by(AnalysisMessage.id)).all()]
    return d


@router.post("/{rid}/files")
async def add_documents(rid: int, files: list[UploadFile] = File(...), ctx: Ctx = Depends(get_ctx)):
    """Add documents (e.g. GeM attachments that had to be downloaded manually) to a report and re-run it."""
    from app.ai.pipeline import add_files

    ctx.require_role("analyst")
    r = _get(ctx, rid)
    if r.status in ("queued", "running"):
        raise HTTPException(409, "Analysis is still running")
    s = get_settings()
    payload = []
    for f in files:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in SUPPORTED:
            raise HTTPException(415, f"{f.filename}: unsupported type. Allowed: {', '.join(sorted(SUPPORTED))}")
        data = await f.read()
        if len(data) > s.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"{f.filename} exceeds {s.max_upload_mb} MB")
        payload.append((f.filename or f"file{ext}", data, f.content_type or ""))
    if len(r.documents) + len(payload) > 12:
        raise HTTPException(422, "At most 12 files per analysis")
    added = add_files(ctx.db, r, payload, s.uploads_dir)
    r.status = "queued"
    ctx.db.commit()
    return {"added": added, "queued_via": enqueue_analysis(r.id)}


@router.post("/{rid}/rerun")
def rerun(rid: int, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("analyst")
    r = _get(ctx, rid)
    r.status = "queued"
    ctx.db.commit()
    return {"queued_via": enqueue_analysis(r.id)}


@router.post("/{rid}/readiness")
def readiness(rid: int, ctx: Ctx = Depends(get_ctx)):
    r = _get(ctx, rid)
    if r.status != "done":
        raise HTTPException(409, "Analysis not finished")
    return refresh_readiness(ctx.db, r)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@router.post("/{rid}/ask")
def ask(rid: int, body: AskIn, ctx: Ctx = Depends(get_ctx)):
    r = _get(ctx, rid)
    if r.status != "done":
        raise HTTPException(409, "Analysis not finished yet")
    ctx.meter("assistant_messages", meta={"report_id": r.id})
    res = rag.answer(ctx.db, r, body.question, get_llm())
    ctx.db.add(AnalysisMessage(report_id=r.id, role="user", content=body.question))
    ctx.db.add(AnalysisMessage(report_id=r.id, role="assistant", content=res["answer"], citations=res["citations"]))
    ctx.db.commit()
    return res


@router.get("/{rid}/export")
def export(rid: int, fmt: str = "xlsx", ctx: Ctx = Depends(get_ctx)):
    r = _get(ctx, rid)
    rep, rd = r.report or {}, r.readiness or {}

    def rows(items, extra=None):
        return [[i.get("label"), i.get("value"), i.get("doc"), i.get("page_label"), (i.get("quote") or "")[:500]] + ([i.get(e) for e in extra] if extra else []) for i in items]

    hdr = ["Item", "Value", "Document", "Page", "Quote"]
    if fmt == "md":
        lines = [f"# {r.title}", "", f"**Readiness:** {rd.get('status_label', '—')} — {rd.get('basis', '')}", "", "## Summary", (rep.get("summary") or {}).get("text", ""), ""]
        for sec, key in [("Eligibility", "eligibility"), ("Required documents", "documents"), ("Risks", "risks"), ("Payment terms", "payment_terms")]:
            lines += [f"## {sec}"] + [f"- **{i.get('label')}**: {i.get('value')} _({i.get('doc')} {i.get('page_label')})_" for i in rep.get(key, [])] + [""]
        lines += ["## Recommendations"] + [f"- {x}" for x in rd.get("recommendations", [])]
        return Response("\n".join(lines).encode(), media_type="text/markdown", headers={"Content-Disposition": f'attachment; filename="analysis-{r.id}.md"'})
    ov = [v for v in (rep.get("overview") or {}).values() if v]
    sheets = [
        ("Overview", hdr, rows(ov)),
        ("Eligibility", hdr, rows(rep.get("eligibility", []))),
        ("Documents", hdr, rows(rep.get("documents", []))),
        ("Risks", hdr + ["Severity"], rows(rep.get("risks", []), ["severity"])),
        ("Readiness", ["Requirement", "Status", "Detail", "Source"], [[q["label"], q["status"], q["detail"], (q.get("source") or {}).get("page_label")] for q in rd.get("requirements", [])]),
        ("BOQ", ["Description", "Qty", "Unit", "Rate", "Amount", "Document", "Page"],
         [[b["description"], b.get("quantity"), b.get("unit"), b.get("rate"), b.get("amount"), b.get("doc"), b.get("page")] for b in (rep.get("scope") or {}).get("boq", [])]),
    ]
    data = to_xlsx(sheets, {"Analysis": r.title, "Readiness": rd.get("status_label"), "Risk score": rd.get("risk_score"), "Readiness score": rd.get("readiness_score")})
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="analysis-{r.id}.xlsx"'})


@router.get("/{rid}/files/{doc_id}")
def download_file(rid: int, doc_id: int, ctx: Ctx = Depends(get_ctx)):
    r = _get(ctx, rid)
    d = next((x for x in r.documents if x.id == doc_id), None)
    if not d or not Path(d.stored_path).exists():
        raise HTTPException(404, "File not found")
    return Response(Path(d.stored_path).read_bytes(), media_type=d.mime or "application/octet-stream",
                    headers={"Content-Disposition": f'inline; filename="{Path(d.stored_path).name}"'})


@router.get("/{rid}/pages/{doc_id}/{page}")
def page_text(rid: int, doc_id: int, page: int, ctx: Ctx = Depends(get_ctx)):
    r = _get(ctx, rid)
    d = next((x for x in r.documents if x.id == doc_id), None)
    if not d or not d.extraction:
        raise HTTPException(404, "Not found")
    p = next((x for x in d.extraction.pages if x["page"] == page), None)
    if not p:
        raise HTTPException(404, "Page not found")
    return {"doc": d.filename, "page": page, "label": p.get("label"), "text": p["text"], "ocr": p.get("ocr", False)}


@router.delete("/{rid}")
def delete(rid: int, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("analyst")
    r = _get(ctx, rid)
    folder = get_settings().uploads_dir / f"report-{r.id}"
    ctx.db.delete(r)
    ctx.db.commit()
    shutil.rmtree(folder, ignore_errors=True)
    return {"ok": True}
