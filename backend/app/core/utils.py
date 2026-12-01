from __future__ import annotations

import hashlib
import re
import unicodedata

CORP_SUFFIXES = r"\b(private|pvt|limited|ltd|llp|inc|corporation|corp|company|co|and|&|m/s|ms)\b"


def slugify(text: str, max_len: int = 120) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text[:max_len] or "item"


def normalize_company(name: str) -> str:
    n = name.lower().replace(".", " ").replace(",", " ")
    n = re.sub(CORP_SUFFIXES, " ", n)
    n = re.sub(r"[^a-z0-9 ]+", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def sha256_text(*parts: object) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p if p is not None else "").encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def format_inr(value: float | None) -> str:
    """Compact Indian format: 4.5 L, 12.3 Cr."""
    if value is None:
        return "Refer docs"
    v = float(value)
    if abs(v) >= 1e7:
        return f"₹{v / 1e7:,.2f} Cr".replace(".00 ", " ")
    if abs(v) >= 1e5:
        return f"₹{v / 1e5:,.2f} L".replace(".00 ", " ")
    return f"₹{v:,.0f}"


def clean_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def pid_alive(pid: int | None) -> bool:
    """True when a process with this PID is running (safe on Windows, unlike os.kill(pid, 0))."""
    if not pid:
        return False
    try:
        import psutil

        return psutil.pid_exists(int(pid))
    except Exception:
        return True  # cannot tell: assume alive so we never steal a live lock
