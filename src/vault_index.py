#!/usr/bin/env python3
"""
vault_index.py — Local FTS5/BM25 + optional semantic hybrid search (AI Memory OS P2/P4).

stdlib + optional model2vec for semantic layer.
Index:  ~/.hermes/vault_index.db
Vault:  $OBSIDIAN_VAULT_PATH

Commands
--------
  index   [--full]            Build / incremental-update the index
  search  QUERY [--top N]     Hybrid BM25+semantic search (falls back to FTS5-only)
           [--type fact|daily|project|skill|vault|resource]
           [--mode fts|semantic|hybrid]
           [--json]
  stats                       Row counts, age, embeddings coverage
  bench                       20-query hit-rate and latency benchmark
"""
import sqlite3, os, re, json, time, argparse
from pathlib import Path
from datetime import datetime

VAULT = Path(os.environ.get(
    "OBSIDIAN_VAULT_PATH",
    os.path.expanduser("~/Documents/Obsidian Vault")
))
INDEX = Path(os.path.expanduser("~/.hermes/vault_index.db"))

# ── Schema ───────────────────────────────────────────────────────────────────

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS file_mtime (
    path  TEXT PRIMARY KEY,
    mtime REAL
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
    path      UNINDEXED,
    note_type UNINDEXED,
    heading,
    body,
    tokenize = "porter unicode61"
);

CREATE TABLE IF NOT EXISTS chunk_embeddings (
    chunk_rowid INTEGER PRIMARY KEY,
    embedding   BLOB NOT NULL   -- numpy float32 array, shape (256,)
);
"""

# ── Semantic layer (optional — graceful fallback to FTS5 if unavailable) ─────

_embedder = None          # cached StaticModel instance
_sem_available = False    # set True once model loads successfully


def _load_embedder(silent: bool = False):
    """Load Model2Vec once; cache globally. No-op if model2vec not installed."""
    global _embedder, _sem_available
    if _sem_available:
        return _embedder
    try:
        import numpy as _np  # noqa: F401 — confirm numpy is present too
        from model2vec import StaticModel
        _embedder = StaticModel.from_pretrained("minishlab/potion-base-8M")
        _sem_available = True
        return _embedder
    except Exception:
        return None


def _emb_to_blob(arr) -> bytes:
    import numpy as np
    return arr.astype(np.float32).tobytes()


def _blob_to_emb(blob: bytes):
    import numpy as np
    return np.frombuffer(blob, dtype=np.float32)


# Ranking weights. Tuned on 128 local questions in 5 sets (tests/*.json), so scores are
# in-sample; see docs/architecture.md. A first version (k=60, x2 boost) overfit fact-heavy
# questions and dropped to 83% on a fresh set. Semantic is down-weighted because the
# 8M-parameter static model is weaker than BM25 on exact terms; fact notes are the curated tier.
RRF_K = 10
W_BM25 = 1.0
W_SEMANTIC = 0.75
FACT_BOOST = 1.5
CANDIDATE_MULT = 6   # fuse the top (top*6) of each list, not just top*2


def _rrf_fuse(bm25: list[dict], sem: list[dict], k: int = RRF_K) -> list[dict]:
    """Weighted Reciprocal Rank Fusion with a prior for curated fact notes."""
    scores: dict[str, float] = {}
    seen:   dict[str, dict]  = {}
    for lst, w in ((bm25, W_BM25), (sem, W_SEMANTIC)):
        for rank, r in enumerate(lst, 1):
            key = r["path"] + "\x00" + r["heading"]
            scores[key] = scores.get(key, 0.0) + w / (k + rank)
            seen.setdefault(key, r)
    for key, r in seen.items():
        if r.get("note_type") == "fact":
            scores[key] *= FACT_BOOST
    return [seen[k_] for k_, _ in sorted(scores.items(), key=lambda x: -x[1])]


def cosine_search(query: str, top: int = 10,
                  note_type: str | None = None) -> list[dict]:
    """Pure semantic search via cosine similarity over stored embeddings."""
    embedder = _load_embedder(silent=True)
    if embedder is None or not INDEX.exists():
        return []
    try:
        import numpy as np
        q_emb = embedder.encode([query])[0].astype(np.float32)
    except Exception:
        return []

    con = sqlite3.connect(INDEX)
    con.row_factory = sqlite3.Row
    try:
        if note_type:
            rows = con.execute(
                "SELECT c.path, c.note_type, c.heading, c.body, e.embedding "
                "FROM chunks c JOIN chunk_embeddings e ON c.rowid = e.chunk_rowid "
                "WHERE c.note_type = ?", (note_type,)
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT c.path, c.note_type, c.heading, c.body, e.embedding "
                "FROM chunks c JOIN chunk_embeddings e ON c.rowid = e.chunk_rowid"
            ).fetchall()
    except Exception:
        con.close()
        return []
    con.close()

    if not rows:
        return []

    import numpy as np
    embs = np.stack([_blob_to_emb(r["embedding"]) for r in rows])
    q_n  = q_emb  / (np.linalg.norm(q_emb)  + 1e-8)
    e_n  = embs   / (np.linalg.norm(embs, axis=1, keepdims=True) + 1e-8)
    sims = e_n @ q_n
    top_idx = sims.argsort()[::-1][:top]
    return [{
        "path":      rows[i]["path"],
        "note_type": rows[i]["note_type"],
        "heading":   rows[i]["heading"],
        "body":      rows[i]["body"],
        "rank":      float(-sims[i]),
    } for i in top_idx]


# ── Helpers ──────────────────────────────────────────────────────────────────

def _excluded(f: Path) -> bool:
    """Test artifacts are not memories: they quote questions/answers and pollute recall.
    Excluded: frontmatter `type: benchmark` or `index: false`; filenames benchmark-* / poison-drill-*."""
    name = f.name.lower()
    if name.startswith(("benchmark-", "poison-drill")):
        return True
    try:
        head = f.read_text(encoding="utf-8", errors="ignore")[:600].lower()
    except OSError:
        return False
    return bool(re.search(r"^type:\s*benchmark\s*$|^index:\s*false\s*$", head, re.M))


def classify(rel_path: str) -> str:
    # rel_path has no leading slash — use startswith for top-level dirs
    p = rel_path.lower().replace("\\", "/")
    if p.startswith("03-areas/memory/facts/") or "/facts/" in p: return "fact"
    if p.startswith("01-daily/"):                                 return "daily"
    if p.startswith("02-projects/"):                              return "project"
    if p.startswith("04-resources/") or "/04-resources/" in p:   return "resource"
    if "/skills/" in p:                                           return "skill"
    return "vault"


def extract_frontmatter_claim(text: str) -> str | None:
    """Pull claim: value from YAML frontmatter (fact notes)."""
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not m:
        return None
    fm = m.group(1)
    cm = re.search(r'^claim:\s*"?(.+?)"?\s*$', fm, re.MULTILINE)
    return cm.group(1).strip('"').strip() if cm else None


CHUNK_SIZE = 800      # characters per window
CHUNK_OVERLAP = 120   # carry-over so an answer on a boundary is still found


def _windows(body: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split a section into overlapping windows, preferring paragraph/line/sentence breaks.
    Previously long sections were truncated at 800 chars, silently dropping ~70% of long notes."""
    body = body.strip()
    if len(body) <= size:
        return [body] if body else []
    out, start = [], 0
    while start < len(body):
        end = min(start + size, len(body))
        if end < len(body):
            cut = max(body.rfind("\n\n", start, end), body.rfind("\n", start, end), body.rfind(". ", start, end))
            if cut > start + size // 2:
                end = cut + 1
        piece = body[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(body):
            break
        start = max(end - overlap, start + 1)
    return out


def _split_frontmatter(text: str) -> tuple[str, str]:
    """Return (frontmatter, body). Only a real YAML-style block counts: it must start on line 1,
    start with a non-blank line, close with --- within 60 lines, and contain no markdown headings.
    The old lazy regex treated a horizontal rule at the top as frontmatter and swallowed everything
    up to the next '---' (1,741 chars of one note)."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---" or len(lines) < 3 or not lines[1].strip():
        return "", text
    for i in range(1, min(len(lines), 61)):
        if lines[i].strip() == "---":
            return "\n".join(lines[1:i]).strip(), "\n".join(lines[i + 1:])
        if lines[i].lstrip().startswith("#"):
            return "", text
    return "", text


def chunk_file(path: Path) -> list[dict]:
    """Split one .md file into FTS5-ready chunks."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []

    rel   = str(path.relative_to(VAULT))
    ntype = classify(rel)
    chunks: list[dict] = []

    # Fact notes: lead chunk = the claim field for high-signal matching
    claim = extract_frontmatter_claim(text)
    if claim and ntype == "fact":
        chunks.append({"path": rel, "note_type": ntype,
                        "heading": "(claim)", "body": claim})

    # Strip YAML frontmatter before splitting on headings
    fm_text, body_text = _split_frontmatter(text)
    if fm_text and ntype != "fact":   # fact notes already get a (claim) chunk; index metadata for all others
        chunks.append({"path": rel, "note_type": ntype, "heading": "(metadata)", "body": fm_text[:800]})

    # Split at ## headings (level-2 is the standard Obsidian section level)
    parts = re.split(r"(?m)^(## .+)", body_text)

    filename_stem = path.stem
    cur_heading   = filename_stem
    cur_body      = ""

    for part in parts:
        if part.startswith("## "):
            _emit(chunks, rel, ntype, cur_heading, cur_body)
            cur_heading = part.strip()
            cur_body    = ""
        else:
            cur_body += part

    _emit(chunks, rel, ntype, cur_heading, cur_body)

    return chunks


def _emit(chunks: list, rel: str, ntype: str, heading: str, body: str) -> None:
    parts = _windows(body)
    for n, piece in enumerate(parts, 1):
        h = heading if n == 1 else f"{heading} (part {n})"   # unique key per window
        chunks.append({"path": rel, "note_type": ntype, "heading": h, "body": piece})


# ── Build ────────────────────────────────────────────────────────────────────

def build_index(full: bool = False) -> None:
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(INDEX)
    con.executescript(SCHEMA)
    con.commit()

    if full:
        con.execute("DELETE FROM chunks")
        con.execute("DELETE FROM file_mtime")
        con.commit()
        print("Full rebuild — cleared existing index.")

    cur = con.cursor()
    cur.execute("SELECT path, mtime FROM file_mtime")
    known = {r[0]: r[1] for r in cur.fetchall()}

    md_files = [f for f in sorted(VAULT.rglob("*.md")) if not _excluded(f)]
    added = updated = skipped = 0
    t0 = time.perf_counter()

    for f in md_files:
        rel   = str(f.relative_to(VAULT))
        mtime = f.stat().st_mtime

        if not full and rel in known and known[rel] >= mtime:
            skipped += 1
            continue

        con.execute("DELETE FROM chunks WHERE path = ?",    (rel,))
        con.execute("DELETE FROM file_mtime WHERE path = ?", (rel,))

        chunk_list = chunk_file(f)
        rowids = []
        for c in chunk_list:
            cur = con.execute(
                "INSERT INTO chunks (path, note_type, heading, body) VALUES (?,?,?,?)",
                (c["path"], c["note_type"], c["heading"], c["body"])
            )
            rowids.append(cur.lastrowid)

        # Semantic embeddings (optional — skipped silently if model2vec absent)
        embedder = _load_embedder(silent=True)
        if embedder and rowids:
            try:
                import numpy as np
                texts = [f"{c['heading']} {c['body']}" for c in chunk_list]
                embs  = embedder.encode(texts)
                for rowid, emb in zip(rowids, embs):
                    con.execute(
                        "INSERT OR REPLACE INTO chunk_embeddings VALUES (?,?)",
                        (rowid, _emb_to_blob(emb))
                    )
            except Exception:
                pass  # embedding failure never breaks the index
        con.execute("INSERT INTO file_mtime VALUES (?,?)", (rel, mtime))

        if rel in known:
            updated += 1
        else:
            added += 1

    con.execute("INSERT OR REPLACE INTO meta VALUES ('last_index',?)",
                (str(int(time.time())),))
    con.commit()
    con.close()

    elapsed = (time.perf_counter() - t0) * 1000
    print(f"Index built: {added} added, {updated} updated, {skipped} skipped "
          f"({len(md_files)} files) in {elapsed:.1f} ms")
    print(f"Index path:  {INDEX}")


# ── Search ───────────────────────────────────────────────────────────────────

def _to_fts5(query: str) -> str:
    """Convert a natural-language query to FTS5 OR-joined tokens.
    Splits on non-alphanumeric chars so hyphens/colons/dots never reach FTS5 syntax.
    OR-join gives recall; BM25 still ranks by term frequency so precision is good.
    """
    tokens = re.findall(r'[a-zA-Z0-9]+', query)
    # Filter very short noise tokens
    tokens = [t for t in tokens if len(t) > 1]
    return " OR ".join(tokens) if tokens else query


def search(query: str, top: int = 10, note_type: str | None = None) -> list[dict]:
    if not INDEX.exists():
        print("Index not built. Run:  vault-search index")
        return []

    con = sqlite3.connect(INDEX)
    con.row_factory = sqlite3.Row

    # Escape special FTS5 characters in raw query so simple strings work
    safe_q = _to_fts5(query)
    if not safe_q:
        return []

    try:
        if note_type:
            rows = con.execute(
                """SELECT path, note_type, heading, body, rank
                   FROM chunks
                   WHERE chunks MATCH ? AND note_type = ?
                   ORDER BY rank LIMIT ?""",
                (safe_q, note_type, top)
            ).fetchall()
        else:
            rows = con.execute(
                """SELECT path, note_type, heading, body, rank
                   FROM chunks
                   WHERE chunks MATCH ?
                   ORDER BY rank LIMIT ?""",
                (safe_q, top)
            ).fetchall()
    except sqlite3.OperationalError as e:
        print(f"Query error: {e}")
        return []
    finally:
        con.close()

    return [dict(r) for r in rows]


def timed_search(query: str, top: int = 5,
                 note_type: str | None = None,
                 mode: str = "hybrid") -> tuple[list[dict], float]:
    t0 = time.perf_counter()
    if mode == "semantic":
        results = cosine_search(query, top=top, note_type=note_type)
    elif mode == "fts":
        results = search(query, top=top, note_type=note_type)
    else:  # hybrid (default) — RRF fusion; falls back to FTS5 if no embeddings
        bm25 = search(query, top=top * CANDIDATE_MULT, note_type=note_type)
        sem  = cosine_search(query, top=top * CANDIDATE_MULT, note_type=note_type)
        results = _rrf_fuse(bm25, sem)[:top] if sem else bm25[:top]
    ms = (time.perf_counter() - t0) * 1000
    return results, ms


def print_results(results: list[dict], query: str) -> None:
    if not results:
        print(f'No results for: "{query}"')
        return
    print(f'\n── Top {len(results)} for "{query}" ──\n')
    for i, r in enumerate(results, 1):
        snippet = r["body"].replace("\n", " ")[:160]
        if len(r["body"]) > 160:
            snippet += "…"
        print(f'{i}. [{r["note_type"]}] {r["path"]}')
        print(f'   § {r["heading"]}')
        print(f'   {snippet}')
        print()


# ── Stats ────────────────────────────────────────────────────────────────────

def stats() -> None:
    if not INDEX.exists():
        print("Index not built. Run:  vault-search index")
        return
    con = sqlite3.connect(INDEX)
    total  = con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    by_type = con.execute(
        "SELECT note_type, COUNT(*) c FROM chunks GROUP BY note_type ORDER BY c DESC"
    ).fetchall()
    files = con.execute("SELECT COUNT(*) FROM file_mtime").fetchone()[0]
    last  = con.execute("SELECT value FROM meta WHERE key='last_index'").fetchone()
    emb_count = con.execute("SELECT COUNT(*) FROM chunk_embeddings").fetchone()[0]
    size  = INDEX.stat().st_size
    con.close()

    sem_status = f"{emb_count}/{total} chunks" if emb_count else "not built (run: vault-search index)"
    print(f"Index:   {INDEX}  ({size/1024:.0f} KB)")
    print(f"Files:   {files}   |   Chunks: {total}   |   Embeddings: {sem_status}")
    if last:
        ts = datetime.fromtimestamp(int(last[0]))
        print(f"Built:   {ts:%Y-%m-%d %H:%M:%S}")
    print(f"Mode:    {'hybrid (FTS5 + semantic)' if emb_count else 'FTS5-only'}")
    print("\nChunks by type:")
    for row in by_type:
        bar = "█" * (row[1] // 5)
        print(f"  {row[0]:12s} {row[1]:>5}  {bar}")


# ── Bench (20 test queries) ───────────────────────────────────────────────────

BENCH_QUERIES = [
    ("TTS voice approved rejected",         "fact",    "tts-voice-preference"),
    ("Celeron AVX CPU mt21",                "fact",    "hardware-mt21"),
    ("RAM memory HP mt21",                  "fact",    "hardware-mt21"),
    ("Synfig flatpak command",              "fact",    "creative-apps-installed"),
    ("memory backups hermes",               "fact",    "memory-write-approval-on"),
    ("firefox browser executable",         "fact",    "browser-setup"),
    ("Gemini notebook sources AI Memory",   "fact",    "gemini-notebook-ecosystem"),
    ("edge TTS realtime speed kokoro",      "fact",    "local-tts-benchmark"),
    ("Inkscape version ppa",                "fact",    "creative-apps-installed"),
    ("lid switch suspend hibernate",        "fact",    "power-and-hardware-quirks"),
    ("yt-dlp HTTP 400",                     "fact",    "creative-projects"),
    ("SQLite NTFS vault ext4",              "fact",    "storage-layout"),
    ("memory poisoning write approval",     "fact",    "memory-write-approval-on"),
    ("styleclone Texas video postable",     "fact",    "creative-projects"),
    ("Synfig rig cartoon studio",           "fact",    "creative-projects"),
    ("lemo bauhaus wolverhampton darts",    "daily",   "2026-12-10"),
    ("API keys wired hermes 2026",          "daily",   "2026-12-11"),
    ("openrouter free fallback groq",       "daily",   "2026-12-11"),
    ("Cloudflare workers flux neurons",     "fact",    "cloudflare-workers-ai-setup"),
    ("fingerprint VFS495 fprintd",          "fact",    "power-and-hardware-quirks"),
]


def bench() -> None:
    if not INDEX.exists():
        print("Index not built. Run:  vault-search index")
        return

    # Pre-warm semantic model AND tokenizer so Q1 doesn't pay init cost
    em = _load_embedder(silent=True)
    if em:
        em.encode(["warmup"])

    hits = 0
    times = []
    print(f"\n── 20-query benchmark (top-5, target ≥ 90% hit, p95 < 50 ms) ──\n")
    print(f"{'#':>2}  {'Query':<40} {'ms':>6}  {'Hit?'}")
    print("─" * 62)
    for i, (q, _ntype, expected_stem) in enumerate(BENCH_QUERIES, 1):
        results, ms = timed_search(q, top=5)
        times.append(ms)
        hit = any(expected_stem.lower() in r["path"].lower() for r in results)
        if hit:
            hits += 1
        mark = "✓" if hit else "✗"
        print(f"{i:>2}  {q:<40} {ms:>5.1f}  {mark}  {expected_stem}")

    times.sort()
    p50 = times[len(times)//2]
    p95 = times[int(len(times)*0.95)]
    print("─" * 62)
    print(f"\nHits: {hits}/20 ({hits/20*100:.0f}%)   "
          f"p50: {p50:.1f} ms   p95: {p95:.1f} ms   "
          f"max: {max(times):.1f} ms")
    pass_gate = hits >= 18 and p95 < 50
    print(f"Gate (≥18/20 hits, p95<50 ms): {'✓ PASS' if pass_gate else '✗ FAIL'}")


# ── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(
        prog="vault-search",
        description="FTS5 search index for the Obsidian vault (AI Memory OS P2)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("index",  help="Build / incremental-update the index")
    pi.add_argument("--full", action="store_true",
                    help="Force full rebuild (ignore mtimes)")

    ps = sub.add_parser("search", help="Full-text BM25 search")
    ps.add_argument("query", nargs="+")
    ps.add_argument("--top",  type=int, default=10)
    ps.add_argument("--type", dest="note_type",
                    choices=["fact", "daily", "project", "skill", "vault", "resource"])
    ps.add_argument("--mode", choices=["hybrid", "fts", "semantic"], default="hybrid")
    ps.add_argument("--json", action="store_true")

    sub.add_parser("stats", help="Index statistics")
    sub.add_parser("bench", help="20-query hit-rate and latency benchmark")

    args = ap.parse_args()

    if args.cmd == "index":
        build_index(full=getattr(args, "full", False))
    elif args.cmd == "search":
        q = " ".join(args.query)
        results, ms = timed_search(q, top=args.top,
                                   note_type=getattr(args, "note_type", None),
                                   mode=getattr(args, "mode", "hybrid"))
        if getattr(args, "json", False):
            print(json.dumps(results, indent=2))
        else:
            print_results(results, q)
            print(f"({ms:.1f} ms)")
    elif args.cmd == "stats":
        stats()
    elif args.cmd == "bench":
        bench()


if __name__ == "__main__":
    main()
