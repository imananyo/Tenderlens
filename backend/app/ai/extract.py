"""Text extraction per page for PDF / DOCX / XLSX / XLS / CSV / TXT, with an OCR fallback for scanned pages."""
from __future__ import annotations

import io
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import get_settings

DOCX_PART_CHARS = 3000
OCR_MIN_CHARS = 30
MAX_OCR_PAGES = 80  # per document; CPU OCR takes ~5-15 s a page
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass
class Page:
    page: int
    text: str
    ocr: bool = False
    kind: str = "page"  # page | part | sheet

    @property
    def label(self) -> str:
        return {"page": "p", "part": "part ", "sheet": "sheet "}[self.kind] + str(self.page)


@dataclass
class Extracted:
    pages: list[Page] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)  # {page, rows: [[...]]}
    method: str = "text"
    warnings: list[str] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return sum(len(p.text) for p in self.pages)


def tesseract_available() -> str | None:
    s = get_settings()
    if s.tesseract_cmd and Path(s.tesseract_cmd).exists():
        return s.tesseract_cmd
    found = shutil.which("tesseract")
    if found:
        return found
    for cand in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
        if Path(cand).exists():
            return cand
    return None


_RAPID = None


def rapidocr_engine():
    """RapidOCR (ONNX, CPU, pip-installable — no admin rights needed); used when Tesseract is not installed."""
    global _RAPID
    if _RAPID is None:
        try:
            from rapidocr_onnxruntime import RapidOCR

            _RAPID = RapidOCR()
        except Exception:
            _RAPID = False
    return _RAPID or None


def ocr_available() -> str | None:
    if tesseract_available():
        return "tesseract"
    return "rapidocr" if rapidocr_engine() else None


def _rapid_ocr_page(page) -> str | None:
    eng = rapidocr_engine()
    if not eng:
        return None
    try:
        pix = page.get_pixmap(dpi=200)
        result, _ = eng(pix.tobytes("png"))
        if not result:
            return ""
        # reading order: group boxes into lines by their vertical centre, then left to right
        boxes = sorted(((sum(p[1] for p in b) / 4, min(p[0] for p in b), t) for b, t, _s in result), key=lambda x: (x[0], x[1]))
        lines, cur, last_y = [], [], None
        for y, x, t in boxes:
            if last_y is not None and abs(y - last_y) > 12:
                lines.append(" ".join(w for _x, w in sorted(cur)))
                cur = []
            cur.append((x, t))
            last_y = y
        if cur:
            lines.append(" ".join(w for _x, w in sorted(cur)))
        return "\n".join(lines)
    except Exception:
        return None


def _ocr_pdf_page(page) -> str | None:
    cmd = tesseract_available()
    if not cmd:
        return _rapid_ocr_page(page)
    try:
        import pytesseract
        from PIL import Image

        pytesseract.pytesseract.tesseract_cmd = cmd
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        return pytesseract.image_to_string(img, lang="eng")
    except Exception:
        return None


def extract_pdf(path: Path, max_table_pages: int = 80) -> Extracted:
    import fitz

    out = Extracted()
    doc = fitz.open(path)
    ocr_used, ocr_missing = 0, 0
    for i, page in enumerate(doc, 1):
        # PDF fonts for Indic scripts often leak control bytes (0x01, 0x10 ...); they break quotes and matching.
        text = CONTROL_CHARS.sub("", page.get_text("text") or "")
        is_ocr = False
        if len(text.strip()) < OCR_MIN_CHARS and ocr_used >= MAX_OCR_PAGES:
            ocr_missing += 1
        elif len(text.strip()) < OCR_MIN_CHARS:
            o = _ocr_pdf_page(page)
            if o is not None and len(o.strip()) >= OCR_MIN_CHARS:
                text, is_ocr = o, True
                ocr_used += 1
            elif len(text.strip()) < OCR_MIN_CHARS and page.get_images():
                ocr_missing += 1
        out.pages.append(Page(page=i, text=text, ocr=is_ocr))
    doc.close()
    if ocr_used:
        out.method = "mixed" if ocr_used < len(out.pages) else "ocr"
    if ocr_missing:
        out.warnings.append(f"{ocr_missing} scanned page(s) could not be read (OCR unavailable or the {MAX_OCR_PAGES}-page OCR limit was reached).")
    try:
        import pdfplumber

        with pdfplumber.open(path) as pdf:
            for i, pg in enumerate(pdf.pages[:max_table_pages], 1):
                for tb in pg.extract_tables() or []:
                    rows = [[(c or "").strip() for c in row] for row in tb if row and any(c for c in row)]
                    if len(rows) >= 2:
                        out.tables.append({"page": i, "rows": rows})
    except Exception as e:  # table extraction is best-effort
        out.warnings.append(f"Table extraction skipped: {e.__class__.__name__}")
    return out


def extract_docx(path: Path) -> Extracted:
    import docx

    d = docx.Document(str(path))
    out = Extracted()
    blocks: list[str] = []
    for p in d.paragraphs:
        if p.text.strip():
            style = (p.style.name or "").lower() if p.style is not None else ""
            blocks.append(("\n## " if style.startswith("heading") else "") + p.text.strip())
    for ti, t in enumerate(d.tables):
        rows = [[c.text.strip() for c in r.cells] for r in t.rows]
        rows = [r for r in rows if any(r)]
        if rows:
            blocks.append("\n".join(" | ".join(r) for r in rows))
            out.tables.append({"page": None, "table_index": ti, "rows": rows})
    buf, part = "", 1
    for b in blocks:
        if len(buf) + len(b) > DOCX_PART_CHARS and buf:
            out.pages.append(Page(page=part, text=buf, kind="part"))
            part += 1
            buf = ""
        buf += b + "\n"
    if buf.strip():
        out.pages.append(Page(page=part, text=buf, kind="part"))
    # tables were appended after paragraphs; assign their part number to the last part for citation
    for t in out.tables:
        t["page"] = t["page"] or len(out.pages)
    out.warnings.append("DOCX has no fixed pages; citations refer to ~3,000-character parts.")
    return out


def extract_sheet(path: Path) -> Extracted:
    import pandas as pd

    out = Extracted()
    if path.suffix.lower() == ".csv":
        frames = {"CSV": pd.read_csv(path, header=None, dtype=str)}
    else:
        frames = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
    for i, (name, df) in enumerate(frames.items(), 1):
        df = df.fillna("")
        rows = [[str(v).strip() for v in r] for r in df.values.tolist()]
        rows = [r for r in rows if any(r)]
        text = f"Sheet: {name}\n" + "\n".join(" | ".join(c for c in r if c) for r in rows)
        out.pages.append(Page(page=i, text=text, kind="sheet"))
        if rows:
            out.tables.append({"page": i, "sheet": name, "rows": rows})
    out.method = "table"
    return out


def extract_txt(path: Path) -> Extracted:
    text = path.read_text(encoding="utf-8", errors="ignore")
    out = Extracted()
    parts = [text[i : i + DOCX_PART_CHARS] for i in range(0, len(text), DOCX_PART_CHARS)] or [""]
    for i, p in enumerate(parts, 1):
        out.pages.append(Page(page=i, text=p, kind="part"))
    return out


SUPPORTED = {".pdf", ".docx", ".xlsx", ".xls", ".csv", ".txt"}


def extract(path: Path) -> Extracted:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(path)
    if ext == ".docx":
        return extract_docx(path)
    if ext in (".xlsx", ".xls", ".csv"):
        return extract_sheet(path)
    if ext == ".txt":
        return extract_txt(path)
    raise ValueError(f"Unsupported file type {ext}")


DOC_TYPES = [
    ("boq", [r"bill of quantit", r"\bboq\b", r"schedule of quantit", r"price schedule", r"financial bid", r"rate quoted"]),
    ("corrigendum", [r"corrigendum", r"addendum", r"amendment no"]),
    ("spec", [r"technical specification", r"specifications?\b", r"\bdata ?sheet", r"technical requirement"]),
    ("eligibility", [r"eligibility criteria", r"pre-?qualification", r"qualifying criteria", r"qualification requirement"]),
    ("contract", [r"general conditions of contract", r"special conditions of contract", r"\bgcc\b", r"\bscc\b", r"conditions of contract"]),
    ("nit", [r"notice inviting tender", r"\bnit\b", r"e-?tender notice", r"invitation for bids", r"tender notice"]),
    ("rfp", [r"request for proposal", r"\brfp\b", r"instructions to bidders", r"bid document", r"tender document"]),
]


def classify(filename: str, ex: Extracted) -> tuple[str, dict]:
    sample = (filename + " " + " ".join(p.text for p in ex.pages[:6]))[:60000].lower()
    if re.search(r"bid number:\s*gem/\d{4}/[br]/\d+", sample) and "bid end date/time" in sample:
        return "nit", {"gem_bid_document": 1}  # GeM bid document = the notice inviting tender
    scores = {}
    for dtype, pats in DOC_TYPES:
        scores[dtype] = sum(len(re.findall(p, sample)) for p in pats)
    fname = filename.lower()
    if re.search(r"boq|bill.?of.?quant|price.?bid|financial", fname) or (ex.method == "table" and scores["boq"] >= 1):
        scores["boq"] += 25
    if "corrig" in fname or "addend" in fname:
        scores["corrigendum"] += 25
    if "spec" in fname:
        scores["spec"] += 10
    best = max(scores, key=lambda k: scores[k])
    return (best if scores[best] > 0 else "other"), scores
