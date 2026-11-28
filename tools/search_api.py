#!/usr/bin/env python3
"""Search API: meaning-based (embeddings) plus keyword (BM25) ranking over the SQLite store.

    GET /search?q=why+do+people+emigrate&cat=countries&limit=40
    GET /health

nginx forwards /api/search and /api/health here. Run it with:  python3 tools/search_api.py
"""
import functools
import os
import re
import sqlite3
import threading
import time
from contextlib import asynccontextmanager

import numpy as np
from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse

import vecstore as vs

SEM_FLOOR = float(os.environ.get("EXPLAINED_SEM_FLOOR", "0.32"))      # below this cosine similarity a section is not "about" the query
SEM_WINDOW = float(os.environ.get("EXPLAINED_SEM_WINDOW", "0.20"))    # and it must be within this of the best match
KW_COVERAGE = float(os.environ.get("EXPLAINED_KW_COVERAGE", "0.6"))   # keyword-only hits must contain this share of the query words
POOL = 30
WORD = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)
STOP = set("a an the of in on to and or is are was were for with by at from it this that do does did be as i me my "
           "about what why how when where who which can could would should will".split())


class Snap:
    """An immutable in-memory copy of the index; a new one replaces it when the index changes."""

    def __init__(self, rows, M, owner, piece_no):
        self.rows = rows                                   # list of dicts, one per section
        self.M = M                                         # (pieces, dim) unit vectors
        self.owner = owner                                 # piece -> index into rows
        self.piece_no = piece_no
        self.cat = np.array([r["cat"] for r in rows])
        self.by_rowid = {r["rowid"]: i for i, r in enumerate(rows)}
        self.low = [(r["heading"] + " " + r["title"] + " " + r["tags"] + " " + r["text"]).lower() for r in rows]


class Index:
    def __init__(self):
        self.version = None
        self.snap = None
        self.lock = threading.Lock()

    def refresh(self):
        """Reload from disk when index.py has published a new version. Returns the current snapshot or None."""
        if not vs.DB_PATH.exists():
            return None
        con = vs.connect(readonly=True)
        try:
            ver = vs.get_meta(con, "version")
            if ver is None:
                return None
            if ver == self.version and self.snap is not None:
                return self.snap
            with self.lock:
                if ver == self.version and self.snap is not None:
                    return self.snap
                cols = ["rowid", "id", "url", "page", "title", "cat", "catname", "grp", "heading", "text", "tags"]
                rows = [dict(zip(cols, r)) for r in con.execute("SELECT " + ",".join(cols) + " FROM chunks ORDER BY rowid")]
                pos = {r["id"]: i for i, r in enumerate(rows)}
                vecs, owner, piece_no = [], [], []
                for cid, piece, blob in con.execute("SELECT chunk_id, piece, vec FROM vecs ORDER BY chunk_id, piece"):
                    if cid in pos:
                        vecs.append(np.frombuffer(blob, dtype=np.float32))
                        owner.append(pos[cid])
                        piece_no.append(piece)
                M = np.vstack(vecs) if vecs else np.zeros((0, 1), dtype=np.float32)
                self.snap = Snap(rows, M, np.array(owner, dtype=np.int64), np.array(piece_no, dtype=np.int64))
                self.version = ver
                return self.snap
        finally:
            con.close()


INDEX = Index()
_EMB = None
_EMB_LOCK = threading.Lock()
_EMBED_ONE_AT_A_TIME = threading.Semaphore(1)             # the VM has a sliver of a CPU; never embed two queries at once


def embedder():
    global _EMB
    with _EMB_LOCK:
        if _EMB is None:
            _EMB = vs.Embedder()
    return _EMB


@functools.lru_cache(maxsize=512)
def embed_query(q):
    with _EMBED_ONE_AT_A_TIME:
        return embedder().embed([q])[0]


def terms_of(q):
    return [t for t in WORD.findall(q.lower()) if t not in STOP and len(t) > 1]


def keyword_hits(q, snap, cat):
    terms = terms_of(q)
    if not terms:
        return [], terms
    quoted = ['"%s"' % t.replace('"', "") for t in terms]
    if len(terms[-1]) >= 3:
        quoted[-1] += "*"                                  # still typing the last word
    con = vs.connect(readonly=True)
    try:
        rows = con.execute(
            "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts, 5.0, 4.0, 3.0, 1.0) LIMIT ?",
            (" OR ".join(quoted), POOL * 3)).fetchall()
    except sqlite3.OperationalError:
        return [], terms
    finally:
        con.close()
    out = []
    for (rid,) in rows:
        i = snap.by_rowid.get(rid)
        if i is None or (cat and snap.rows[i]["cat"] != cat):
            continue
        low = snap.low[i]
        covered = sum(1 for t in terms if t[: max(4, len(t) - 2)] in low)
        if covered / len(terms) >= KW_COVERAGE:
            out.append(i)
    return out[:POOL], terms


def trim(text, start, width=230):
    out = text[start:start + width]
    if start > 0:
        out = "… " + re.sub(r"^\S*\s", "", out)
    if start + width < len(text):
        out = re.sub(r"\s\S*$", "", out) + " …"
    return out


def snippet(row, terms, piece_text):
    low = row["text"].lower()
    for t in terms:
        at = low.find(t[: max(4, len(t) - 2)])
        if at >= 0:
            return trim(row["text"], max(0, at - 70))
    return trim(piece_text or row["text"], 0)


def run_search(q, cat, limit):
    snap = INDEX.refresh()
    if snap is None or not len(snap.rows):
        return None
    n = len(snap.rows)
    qv = embed_query(re.sub(r"\s+", " ", q.strip().lower()))
    sims = snap.M @ qv if len(snap.M) else np.zeros(0, dtype=np.float32)
    best = np.full(n, -1.0, dtype=np.float32)
    if len(sims):
        np.maximum.at(best, snap.owner, sims)
    if cat:
        best = np.where(snap.cat == cat, best, -1.0)
    order = np.argsort(-best)
    top = float(best[order[0]])
    cutoff = max(SEM_FLOOR, top - SEM_WINDOW)
    sem = [int(i) for i in order[:POOL] if best[i] >= cutoff]
    kw, terms = keyword_hits(q, snap, cat)

    score = {}
    for rank, i in enumerate(sem):
        score[i] = score.get(i, 0.0) + 1.0 / (60 + rank)
    for rank, i in enumerate(kw):
        score[i] = score.get(i, 0.0) + 1.0 / (60 + rank)
    final = sorted(score, key=lambda i: (-score[i], -float(best[i])))[:limit]

    results = []
    for i in final:
        r = snap.rows[i]
        piece_text = None
        if best[i] >= SEM_FLOOR:
            mine = np.where(snap.owner == i, sims, -2.0)
            j = int(np.argmax(mine))
            ps = vs.pieces(r["text"])
            piece_text = ps[min(int(snap.piece_no[j]), len(ps) - 1)]
        results.append({"url": r["url"], "title": r["title"], "cat": r["cat"], "catName": r["catname"], "group": r["grp"],
                        "heading": r["heading"], "snippet": snippet(r, terms, piece_text), "page": r["page"],
                        "score": round(score[i] * 1000, 2), "sim": round(float(best[i]), 3)})
    return results


@asynccontextmanager
async def lifespan(app):
    def warm():                                            # load the model and index in the background so the first search is quick
        try:
            INDEX.refresh()
            embed_query("warm up")
        except Exception as e:
            print("warm-up failed:", e, flush=True)
    threading.Thread(target=warm, daemon=True).start()
    yield


app = FastAPI(title="Explained search", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.get("/search")
def search(q: str = Query(..., min_length=1, max_length=200),
           cat: str = Query("", pattern=r"^[a-z0-9-]*$", max_length=40),
           limit: int = Query(40, ge=1, le=100)):
    t0 = time.time()
    results = run_search(q, cat, limit)
    if results is None:
        return JSONResponse({"error": "index not built yet"}, status_code=503)
    return {"query": q, "results": results, "took_ms": int((time.time() - t0) * 1000)}


@app.get("/health")
def health():
    snap = INDEX.refresh()
    return {"ok": snap is not None, "model": vs.MODEL, "model_loaded": _EMB is not None,
            "sections": len(snap.rows) if snap else 0, "vectors": int(len(snap.M)) if snap else 0}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("EXPLAINED_PORT", "8000")), log_level="warning", access_log=False)
