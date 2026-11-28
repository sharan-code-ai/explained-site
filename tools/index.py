#!/usr/bin/env python3
"""Embed new or changed search sections into the SQLite vector store.

    python3 tools/index.py --index public/search-index.json

Only sections whose text changed are embedded, so re-running after adding one page is quick.
If the embedding model changes, everything is embedded again.
"""
import argparse
import json
import sys
import time

import numpy as np

import vecstore as vs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default="public/search-index.json")
    a = ap.parse_args()

    with open(a.index, encoding="utf-8") as f:
        data = json.load(f)
    chunks = data["chunks"]
    cats = {c["slug"]: c for c in data["categories"]}

    con = vs.connect()
    old_model = vs.get_meta(con, "model")
    existing = {} if old_model != vs.MODEL else dict(con.execute("SELECT id, hash FROM chunks"))
    wanted = {c["id"]: vs.content_hash(c) for c in chunks}
    todo = [c for c in chunks if existing.get(c["id"]) != wanted[c["id"]]]
    gone = [i for i in existing if i not in wanted]
    wipe = old_model not in (None, vs.MODEL)
    if wipe:
        print(f"model changed ({old_model} -> {vs.MODEL}); re-embedding everything")

    jobs = []                                           # (chunk, piece number, text to embed)
    for c in todo:
        for n, p in enumerate(vs.pieces(c["t"])):
            jobs.append((c, n, vs.embed_text(c["pt"], c["h"], p)))
    print(f"{len(chunks)} sections in the site, {len(todo)} new or changed, {len(gone)} removed, {len(jobs)} pieces to embed")

    vectors = np.zeros((0, 0), dtype=np.float32)
    if jobs:
        t0 = time.time()
        emb = vs.Embedder()
        parts, step = [], 16
        for i in range(0, len(jobs), step):
            parts.append(emb.embed([j[2] for j in jobs[i:i + step]]))
            print(f"  embedded {min(i + step, len(jobs))}/{len(jobs)}  ({time.time() - t0:.0f}s)", flush=True)
        vectors = np.vstack(parts)

    with con:                                           # one transaction: the index is never half-updated
        if wipe:
            con.execute("DELETE FROM chunks")
            con.execute("DELETE FROM vecs")
        for c in todo:
            cat = cats.get(c["c"], {})
            con.execute("DELETE FROM vecs WHERE chunk_id=?", (c["id"],))
            con.execute(
                "INSERT OR REPLACE INTO chunks(id,url,page,title,cat,catname,grp,heading,text,tags,hash) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (c["id"], c["u"], c["p"], c["pt"], c["c"], c.get("cn") or cat.get("name", ""), cat.get("group", ""),
                 c["h"], c["t"], " ".join(c.get("tg") or []), wanted[c["id"]]))
        for (c, n, _), v in zip(jobs, vectors):
            con.execute("INSERT OR REPLACE INTO vecs(chunk_id,piece,vec) VALUES(?,?,?)", (c["id"], n, v.tobytes()))
        for i in gone:
            con.execute("DELETE FROM chunks WHERE id=?", (i,))
            con.execute("DELETE FROM vecs WHERE chunk_id=?", (i,))
        con.execute("DELETE FROM chunks_fts")
        con.execute("INSERT INTO chunks_fts(rowid, heading, title, tags, text) SELECT rowid, heading, title, tags, text FROM chunks")
        vs.set_meta(con, "model", vs.MODEL)
        vs.set_meta(con, "version", int(time.time() * 1000))
    n_chunks = con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    n_vecs = con.execute("SELECT COUNT(*) FROM vecs").fetchone()[0]
    print(f"done: {n_chunks} sections, {n_vecs} vectors in {vs.DB_PATH}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                              # a failed index must not break a deploy
        print(f"indexing failed: {e}", file=sys.stderr)
        sys.exit(1)
