"""Shared pieces for indexing and searching: the embedder and the SQLite vector store.

The store is one SQLite file (data/search.db):
  chunks      one row per page section (text, url, page title, topic, tags)
  vecs        one or more embedding vectors per section (float32 blobs)
  chunks_fts  FTS5 keyword index over the same sections (BM25 ranking)
  meta        model name and a version number that changes whenever the index changes
"""
import hashlib
import os
import pathlib
import re
import sqlite3

import numpy as np

MODEL = os.environ.get("EXPLAINED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
ROOT = pathlib.Path(__file__).resolve().parent.parent
DB_PATH = pathlib.Path(os.environ.get("EXPLAINED_DB", ROOT / "data" / "search.db"))
CACHE = pathlib.Path(os.environ.get("EXPLAINED_MODEL_CACHE", ROOT / "data" / "models"))
PIECE_CHARS = 380          # the model reads about 128 tokens, so long sections are embedded in pieces

SCHEMA = """
CREATE TABLE IF NOT EXISTS chunks(
  id TEXT PRIMARY KEY, url TEXT, page TEXT, title TEXT, cat TEXT, catname TEXT, grp TEXT,
  heading TEXT, text TEXT, tags TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS vecs(chunk_id TEXT, piece INTEGER, vec BLOB, PRIMARY KEY(chunk_id, piece));
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(heading, title, tags, text, tokenize='porter unicode61');
"""


def connect(readonly=False):
    if readonly:
        return sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, check_same_thread=False)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    return con


def get_meta(con, key, default=None):
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def set_meta(con, key, value):
    con.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def pieces(text, limit=PIECE_CHARS):
    """Cut a section into sentence-aligned pieces of about `limit` characters."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit * 1.3:
        return [text]
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?।])\s+", text):
        while len(s) > limit * 1.5:                      # a very long run with no sentence end
            cut = s.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if cur:
                out.append(cur)
                cur = ""
            out.append(s[:cut])
            s = s[cut:].strip()
        if cur and len(cur) + 1 + len(s) > limit:
            out.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        out.append(cur)
    return out or [text]


def embed_text(title, heading, piece):
    head = heading if heading and heading != title else ""
    return ". ".join(p for p in (title, head, piece) if p)


def content_hash(c):
    raw = "\x1f".join([MODEL, c["pt"], c["h"], c["t"], " ".join(c.get("tg") or [])])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


class Embedder:
    """Turns text into unit-length vectors. EXPLAINED_EMBEDDER=fake gives a cheap stand-in for tests only."""

    def __init__(self):
        self.fake = os.environ.get("EXPLAINED_EMBEDDER") == "fake"
        if self.fake:
            self.dim = 256
            return
        from fastembed import TextEmbedding
        CACHE.mkdir(parents=True, exist_ok=True)
        self.model = TextEmbedding(model_name=MODEL, cache_dir=str(CACHE),
                                   threads=int(os.environ.get("EXPLAINED_THREADS", "1")))
        self.dim = len(next(iter(self.model.embed(["warm up"]))))

    def embed(self, texts, batch_size=8):
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        if self.fake:
            m = np.zeros((len(texts), self.dim), dtype=np.float32)
            for i, t in enumerate(texts):
                for w in re.findall(r"\w+", t.lower()):
                    w = w[:6]                              # crude stemming so "leaving" meets "leave"
                    h = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16)
                    m[i, h % self.dim] += 1.0 if (h >> 8) & 1 else -1.0
        else:
            m = np.array(list(self.model.embed(texts, batch_size=batch_size)), dtype=np.float32)
        norms = np.linalg.norm(m, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (m / norms).astype(np.float32)
