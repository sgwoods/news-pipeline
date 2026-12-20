"""Passages found by meaning for the fact check (weekly review 12-20, candidate 2; Steven: "2, yes when you can").

The fact check's excerpts (audit._excerpt) match a claim's names, figures and words. A source that says the same
thing in other words ("researchers estimated ... less than $1 million" for "under $1 million") can rank below
passages that merely share a name. This ranks every passage of the sources by cosine similarity to the claim with a
small local embedding model (Ollama, qwen3-embedding:0.6b, about 640 MB, Apache-2.0) and puts the closest first;
the words-based ranking fills the rest. Local and free; never calls claude -p. Passage vectors are cached per text,
so each source is embedded once per check.

    r = Ranker(cfg)        # factcheck.semantic: {enabled, model, top}
    r.top(texts, claim, k) -> [passage, ...]

Off unless factcheck.semantic.enabled; any failure (Ollama down, model missing) falls back to words only.
"""
from __future__ import annotations

import hashlib
import math
import re

SPLIT = re.compile(r"(?<=[.!?])\d{0,3}\s+")


def scfg(cfg: dict) -> dict:
    return {"enabled": False, "model": "qwen3-embedding:0.6b", "top": 6, "batch": 64,
            **(((cfg or {}).get("factcheck") or {}).get("semantic") or {})}


def passages(text: str, size: int = 320) -> list:
    """Sentences joined into passages of about SIZE characters (a claim often rests on two sentences)."""
    out, cur = [], ""
    for s in SPLIT.split(re.sub(r"\s+", " ", text)):
        if len(cur) + len(s) > size and cur:
            out.append(cur.strip())
            cur = ""
        cur += s + " "
    if cur.strip():
        out.append(cur.strip())
    return [p for p in out if len(p) > 40]


def _cos(a: list, b: list) -> float:
    num = sum(x * y for x, y in zip(a, b))
    da, db = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return num / (da * db) if da and db else 0.0


class Ranker:
    def __init__(self, cfg: dict, embed=None):
        self.c = scfg(cfg)
        base = (((cfg or {}).get("llm") or {}).get("local") or {}).get("base_url") or "http://localhost:11434"
        self.url = base.rstrip("/") + "/api/embed"
        self.embed = embed or self._ollama
        self.cache = {}                     # text hash -> [(passage, vector)]
        self.failed = ""

    def _ollama(self, items: list) -> list:
        import httpx
        out = []
        for i in range(0, len(items), int(self.c["batch"])):
            r = httpx.post(self.url, json={"model": self.c["model"], "input": items[i:i + int(self.c["batch"])]},
                           timeout=120)
            r.raise_for_status()
            out += r.json()["embeddings"]
        return out

    def _vectors(self, text: str) -> list:
        h = hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()
        if h not in self.cache:
            ps = passages(text)
            self.cache[h] = list(zip(ps, self.embed(ps))) if ps else []
        return self.cache[h]

    def top(self, texts: list, claim: str, k: int | None = None) -> list:
        """The K passages closest in meaning to CLAIM, best first; [] after any failure (words-only fallback)."""
        if self.failed:
            return []
        try:
            q = self.embed([claim])[0]
            scored = [(_cos(q, v), p) for t in texts for p, v in self._vectors(t)]
        except Exception as e:  # noqa: BLE001 - Ollama down or model missing: the words-based ranking stands
            self.failed = f"{type(e).__name__}: {e}"[:200]
            return []
        scored.sort(key=lambda x: -x[0])
        return [p for _s, p in scored[:int(k or self.c["top"])]]
