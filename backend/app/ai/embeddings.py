"""Embeddings: Ollama nomic-embed-text when reachable, else a deterministic hashing vectoriser.

The hashing vectoriser (384 dims, word + char-trigram features) keeps semantic search usable offline;
vectors from different providers have different lengths and are never compared with each other.
"""
from __future__ import annotations

import hashlib
import math
import re

import httpx

from app.core.config import get_settings

HASH_DIMS = 384
_STOP = {"the", "of", "and", "for", "in", "to", "a", "an", "at", "on", "with", "by", "under", "from", "as", "or", "is", "be", "all"}
SYNONYMS = {
    "cctv": "surveillance camera", "pv": "solar photovoltaic", "solar": "photovoltaic renewable energy",
    "laptop": "computer notebook", "desktop": "computer pc", "road": "highway pavement", "bridge": "structure culvert",
    "pipe": "pipeline", "water": "drinking supply", "hospital": "medical health", "transformer": "electrical substation",
    "cable": "wire electrical", "vehicle": "transport", "furniture": "desk chair", "software": "it application",
}


def _tokens(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _STOP and len(w) > 1]
    out = []
    for w in words:
        stem = w[:-1] if len(w) > 4 and w.endswith("s") else w
        out.append(stem)
        if stem in SYNONYMS:
            out.extend(SYNONYMS[stem].split())
    return out


def hash_embed(text: str) -> list[float]:
    vec = [0.0] * HASH_DIMS
    toks = _tokens(text)
    feats = list(toks) + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
    for w in toks:
        padded = f"#{w}#"
        feats.extend(padded[i : i + 3] for i in range(len(padded) - 2))
    for f in feats:
        h = int(hashlib.md5(f.encode()).hexdigest(), 16)
        idx = h % HASH_DIMS
        sign = 1.0 if (h >> 9) & 1 else -1.0
        weight = 1.0 if "_" not in f and len(f) > 3 else 0.5
        vec[idx] += sign * weight
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 5) for v in vec]


def _ollama_embed(texts: list[str]) -> list[list[float]] | None:
    s = get_settings()
    try:
        r = httpx.post(f"{s.ollama_url.rstrip('/')}/api/embed", json={"model": s.ollama_embed_model, "input": texts}, timeout=120)
        if r.status_code != 200:
            return None
        embs = r.json().get("embeddings")
        return [[round(x, 5) for x in e] for e in embs] if embs else None
    except Exception:
        return None


def provider() -> str:
    p = get_settings().embeddings_provider
    return "hash" if p == "auto" else p  # default stays offline-friendly; reindex job upgrades to ollama explicitly


def embed_texts(texts: list[str], prefer: str | None = None) -> list[list[float]]:
    which = prefer or provider()
    if which == "ollama":
        out = _ollama_embed(texts)
        if out:
            return out
    return [hash_embed(t) for t in texts]


def embed_query_like(text: str, dims: int) -> list[float] | None:
    """Embed a query with the same provider that produced stored vectors of length `dims`."""
    if dims == HASH_DIMS:
        return hash_embed(text)
    out = _ollama_embed([text])
    if out and len(out[0]) == dims:
        return out[0]
    return None


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
