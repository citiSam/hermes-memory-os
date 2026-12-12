#!/usr/bin/env python3
"""
vault_mcp_server.py — MCP stdio server wrapping vault-search.

Exposes the vault FTS5+semantic hybrid index as three MCP tools:

  vault_search   Full-text + semantic search over the Obsidian vault
  vault_stats    Index statistics (files, chunks, embeddings, mode)
  vault_index    Trigger an incremental or full index rebuild

Install into Hermes (or any MCP client) as a stdio server:
  command: python3
  args:    [~/.hermes/scripts/vault_mcp_server.py]

Requires: mcp>=2.0  (already bundled with Hermes)
          vault_index.py at ~/.hermes/scripts/vault_index.py
          model2vec (optional — falls back to FTS5-only)
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

# ── Load vault_index ──────────────────────────────────────────────────────────

_SCRIPT = Path(os.environ.get("VAULT_INDEX_SCRIPT",
    str(Path(__file__).parent / "vault_index.py")))

def _load() -> Any:
    spec = importlib.util.spec_from_file_location("vault_index", _SCRIPT)
    mod  = importlib.util.module_from_spec(spec)   # type: ignore[arg-type]
    spec.loader.exec_module(mod)                   # type: ignore[union-attr]
    # Pre-warm semantic model + tokenizer once at import time
    em = mod._load_embedder(silent=True)
    if em:
        try:
            em.encode(["warmup"])
        except Exception:
            pass
    return mod

_vi: Any = None
_load_error: str = ""


def _get_vi() -> Any:
    """Lazy-load vault_index on first use to avoid startup timeout."""
    global _vi, _load_error
    if _vi is not None:
        return _vi
    try:
        _vi = _load()
        _load_error = ""
    except Exception as exc:
        _load_error = str(exc)
    return _vi

# ── MCP server ────────────────────────────────────────────────────────────────

from mcp.server.mcpserver import MCPServer  # type: ignore[import]

mcp = MCPServer(
    name="vault-search",
    description=(
        "Local FTS5 + semantic hybrid search over the Obsidian vault "
        "(AI Memory OS). Searches fact notes, daily logs, project notes, "
        "and all vault content. Zero network calls."
    ),
    version="1.0.0",
)


@mcp.tool(
    description=(
        "Search the Obsidian vault using hybrid BM25 + semantic (Model2Vec) "
        "ranking. Returns the most relevant chunks with note type, path, "
        "section heading, and a text snippet. Use this before answering any "
        "question about the user's setup, projects, decisions, or preferences."
    )
)
def vault_search(
    query: str,
    top_k: int = 5,
    note_type: str | None = None,
    mode: str = "hybrid",
) -> str:
    """
    Search the vault.

    Parameters
    ----------
    query     : Natural-language search query.
    top_k     : Max results to return (default 5, max 20).
    note_type : Optional filter — one of: fact, daily, project, skill, vault, resource.
    mode      : Search mode — hybrid (default), fts (BM25 only), semantic (cosine only).
    """
    if _get_vi() is None:
        return json.dumps({"error": f"vault_index not loaded: {_load_error}"})
    top_k = max(1, min(int(top_k), 20))
    if note_type not in (None, "fact", "daily", "project", "skill", "vault", "resource"):
        note_type = None
    if mode not in ("hybrid", "fts", "semantic"):
        mode = "hybrid"
    try:
        results, ms = _get_vi().timed_search(query, top=top_k, note_type=note_type, mode=mode)
    except Exception as exc:
        return json.dumps({"error": str(exc)})

    if not results:
        return json.dumps({"results": [], "query_ms": round(ms, 1), "count": 0})

    out = []
    for r in results:
        snippet = r.get("body", "").replace("\n", " ").strip()[:300]
        out.append({
            "type":    r.get("note_type", ""),
            "path":    r.get("path", ""),
            "section": r.get("heading", ""),
            "snippet": snippet,
        })

    return json.dumps({
        "results":  out,
        "count":    len(out),
        "query_ms": round(ms, 1),
        "mode":     mode,
    }, ensure_ascii=False)


@mcp.tool(
    description=(
        "Return current vault index statistics: files indexed, chunk count, "
        "embedding coverage, search mode, index size, and last build time."
    )
)
def vault_stats() -> str:
    """Return index statistics as JSON."""
    if _get_vi() is None:
        return json.dumps({"error": f"vault_index not loaded: {_load_error}"})
    db = _get_vi().INDEX
    if not db.exists():
        return json.dumps({"error": "Index not built. Run vault_index first."})

    import sqlite3
    from datetime import datetime

    con = sqlite3.connect(db)
    total    = con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    by_type  = dict(con.execute(
        "SELECT note_type, COUNT(*) FROM chunks GROUP BY note_type"
    ).fetchall())
    files    = con.execute("SELECT COUNT(*) FROM file_mtime").fetchone()[0]
    last_row = con.execute("SELECT value FROM meta WHERE key='last_index'").fetchone()
    embs     = con.execute("SELECT COUNT(*) FROM chunk_embeddings").fetchone()[0]
    con.close()

    last_built = (
        datetime.fromtimestamp(int(last_row[0])).strftime("%Y-%m-%d %H:%M:%S")
        if last_row else "unknown"
    )

    return json.dumps({
        "files":           files,
        "chunks":          total,
        "embeddings":      embs,
        "embedding_pct":   round(embs / total * 100, 1) if total else 0,
        "mode":            "hybrid" if embs else "fts-only",
        "size_kb":         round(db.stat().st_size / 1024, 1),
        "last_built":      last_built,
        "chunks_by_type":  by_type,
    }, ensure_ascii=False)


@mcp.tool(
    description=(
        "Rebuild the vault search index. Use after adding or editing vault notes. "
        "Incremental by default (only changed files). Pass full=true to force a "
        "complete rebuild. Returns a one-line summary."
    )
)
def vault_index(full: bool = False) -> str:
    """
    Rebuild the vault FTS5 + semantic index.

    Parameters
    ----------
    full : If true, clears the existing index and rebuilds from scratch.
    """
    if not _SCRIPT.exists():
        return json.dumps({"error": f"vault_index.py not found at {_SCRIPT}"})

    cmd = [sys.executable, str(_SCRIPT), "index"]
    if full:
        cmd.append("--full")

    try:
        t0  = time.perf_counter()
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        ms  = (time.perf_counter() - t0) * 1000
        return json.dumps({
            "output":  (out.stdout + out.stderr).strip(),
            "elapsed_ms": round(ms),
            "success": out.returncode == 0,
        })
    except subprocess.TimeoutExpired:
        return json.dumps({"error": "Index rebuild timed out (180 s)"})
    except Exception as exc:
        return json.dumps({"error": str(exc)})


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()   # defaults to stdio transport
