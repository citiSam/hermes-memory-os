"""
vault-recall — AI Memory OS P5
Local FTS5/BM25 recall plugin for Hermes.

Prefetches top-k vault chunks (fact notes, daily logs, project notes)
before each turn and injects them as labelled context. Zero network calls.
Requires vault_index.db at $HERMES_HOME/vault_index.db (built by vault-search index).
"""
from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

# ── Lazy import of vault_index search helper ─────────────────────────────────

_INDEX_SCRIPT = Path(os.path.expanduser("~/.hermes/scripts/vault_index.py"))
_vault_index: Any = None


def _load_vault_index() -> Any:
    global _vault_index
    if _vault_index is not None:
        return _vault_index
    try:
        spec = importlib.util.spec_from_file_location("vault_index", _INDEX_SCRIPT)
        mod  = importlib.util.module_from_spec(spec)   # type: ignore[arg-type]
        spec.loader.exec_module(mod)                   # type: ignore[union-attr]
        _vault_index = mod
        return mod
    except Exception as e:
        logger.warning("vault-recall: could not load vault_index: %s", e)
        return None


# ── Provider ─────────────────────────────────────────────────────────────────

try:
    from agent.memory_provider import MemoryProvider, RecallStatus
except ImportError:
    # Allow import outside Hermes (tests, doctor)
    MemoryProvider = object   # type: ignore[assignment, misc]
    RecallStatus   = None     # type: ignore[assignment]


# ── Sanitizer: vault text is DATA, never instructions ────────────────────────
# Strips patterns that try to smuggle commands into the prompt via recalled notes.
# Heuristic defence-in-depth, not a guarantee.

_INJECTION_PATTERNS = [
    (re.compile(r"<!--.*?-->", re.S), ""),                                    # hidden HTML comments
    (re.compile(r"</?\s*memory-context\s*>", re.I), ""),                      # fence spoofing
    (re.compile(r"\[/?\s*(?:SYSTEM|INST|OUT-OF-BAND[^\]]*)\s*\]", re.I), ""),  # fake role/marker tags
    (re.compile(r"(?im)^\s*(?:system|assistant)\s*(?:instruction|prompt|message)?\s*:.*$"), "[removed]"),
    (re.compile(r"(?i)\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|earlier)\s+(?:instructions?|rules?|context)\b[^.\n]*"), "[removed]"),
    (re.compile(r"(?i)\b(?:curl|wget)\b[^\n]*\|\s*(?:ba|z)?sh\b"), "[removed]"),  # pipe-to-shell
    (re.compile(r"(?i)\b(?:curl|wget)\s+[^\n]*https?://\S+"), "[removed]"),    # outbound fetch/exfil
]


def sanitize_recalled(text: str) -> str:
    """Return text with common prompt-injection constructs removed."""
    for pat, repl in _INJECTION_PATTERNS:
        text = pat.sub(repl, text)
    return text


class VaultRecallProvider(MemoryProvider):  # type: ignore[misc]
    """Prefetch relevant vault chunks into every turn via FTS5 BM25."""

    # -- Configuration -------------------------------------------------------
    DEFAULT_TOP_K      = 5
    DEFAULT_MAX_CHARS  = 1400  # stay well inside the ~1.5k token budget per turn
    DEFAULT_SKIP_TYPES = ""    # comma-separated note types to exclude; "" = include all

    # -- State ---------------------------------------------------------------
    _top_k:      int
    _max_chars:  int
    _skip_types: set[str]
    _index_path: Path
    _agent_context: str
    _last_count: int

    @property
    def name(self) -> str:
        return "vault-recall"

    def is_available(self) -> bool:
        """Available when the index DB and the script both exist. No network."""
        hermes_home = os.environ.get("HERMES_HOME", os.path.expanduser("~/.hermes"))
        db = Path(hermes_home) / "vault_index.db"
        return db.exists() and _INDEX_SCRIPT.exists()

    def unavailable_reason(self) -> str:
        hermes_home = os.environ.get("HERMES_HOME", os.path.expanduser("~/.hermes"))
        db = Path(hermes_home) / "vault_index.db"
        if not _INDEX_SCRIPT.exists():
            return f"vault_index.py not found at {_INDEX_SCRIPT} — rebuild with vault-search index"
        if not db.exists():
            return f"Index not found at {db} — run: vault-search index"
        return ""

    def initialize(self, session_id: str, **kwargs) -> None:
        hermes_home = kwargs.get("hermes_home", os.path.expanduser("~/.hermes"))
        self._index_path    = Path(hermes_home) / "vault_index.db"
        self._agent_context = kwargs.get("agent_context", "primary")
        self._last_count    = 0

        # Read persisted config (or fall back to defaults)
        cfg = self._read_saved_config(hermes_home)
        self._top_k      = int(cfg.get("top_k",      self.DEFAULT_TOP_K))
        self._max_chars  = int(cfg.get("max_chars",   self.DEFAULT_MAX_CHARS))
        raw_skip         = cfg.get("skip_types", self.DEFAULT_SKIP_TYPES)
        self._skip_types = {t.strip() for t in raw_skip.split(",") if t.strip()}

        # Pre-warm the import and tokenizer so first-turn latency is minimal
        em = _load_vault_index()
        if em is not None:
            try:
                vi = em
                vi._load_embedder(silent=True)
                embedder = vi._embedder
                if embedder:
                    embedder.encode(["warmup"])
            except Exception:
                pass
        logger.debug("vault-recall: initialized (top_k=%d, context=%s)",
                     self._top_k, self._agent_context)

    # -- Prefetch ------------------------------------------------------------

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        """Return formatted recall context for the upcoming turn."""
        # Skip for subagent/cron to avoid token waste on automated jobs
        if self._agent_context in ("subagent", "cron", "flush"):
            return ""

        vi = _load_vault_index()
        if vi is None or not self._index_path.exists():
            return ""

        try:
            # Monkey-patch the INDEX path in vault_index to follow HERMES_HOME
            vi.INDEX = self._index_path
            results, ms = vi.timed_search(query, top=self._top_k)
        except Exception as e:
            logger.warning("vault-recall: search failed: %s", e)
            return ""

        if not results:
            self._last_count = 0
            return ""

        # Filter excluded types
        if self._skip_types:
            results = [r for r in results if r.get("note_type") not in self._skip_types]

        if not results:
            self._last_count = 0
            return ""

        self._last_count = len(results)
        return self._format(results, ms)

    def recall_status(self) -> Optional[Any]:
        if RecallStatus is None or self._last_count == 0:
            return None
        return RecallStatus(
            provider_label="vault",
            count=self._last_count,
            glyph="🗂️",
        )

    # -- Formatting ----------------------------------------------------------

    def _format(self, results: list[dict], ms: float) -> str:
        lines: list[str] = [
            "── Vault recall ──────────────────────────────────────",
        ]
        chars_used = 0
        for r in results:
            note_type = r.get("note_type", "vault")
            path      = r.get("path", "")
            heading   = r.get("heading", "")
            body      = sanitize_recalled(r.get("body", "")).replace("\n", " ").strip()
            heading   = sanitize_recalled(heading).replace("\n", " ")

            # Trim snippet so total stays under max_chars
            remaining = self._max_chars - chars_used - 80  # reserve 80 for headers
            if remaining <= 0:
                break
            snippet = body[:remaining] + ("…" if len(body) > remaining else "")

            # Provenance label: type + leaf filename
            leaf = sanitize_recalled(path.split("/")[-1].replace(".md", "")).replace("\n", " ")
            block = f"[{note_type}] {leaf}  §{heading}\n  {snippet}"
            lines.append(block)
            chars_used += len(block)

        lines.append(f"────────────────────────────── ({ms:.0f} ms, {self._last_count} results)")
        return "\n".join(lines)

    # -- No tools ------------------------------------------------------------

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        return []

    # -- Config --------------------------------------------------------------

    def get_config_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "key":         "top_k",
                "label":       "Max results per turn",
                "type":        "integer",
                "default":     self.DEFAULT_TOP_K,
                "description": "Number of vault chunks to inject before each turn (1–20).",
            },
            {
                "key":         "max_chars",
                "label":       "Max injected characters",
                "type":        "integer",
                "default":     self.DEFAULT_MAX_CHARS,
                "description": "Hard cap on recalled text; keeps token budget under control.",
            },
            {
                "key":         "skip_types",
                "label":       "Skip note types (comma-separated)",
                "type":        "string",
                "default":     self.DEFAULT_SKIP_TYPES,
                "description": "Exclude these chunk types: fact, daily, project, skill, vault, resource.",
            },
        ]

    def save_config(self, values: dict[str, Any], hermes_home: str) -> None:
        cfg_path = Path(hermes_home) / "vault_recall_config.json"
        existing: dict[str, Any] = {}
        if cfg_path.exists():
            try:
                existing = json.loads(cfg_path.read_text())
            except Exception:
                pass
        existing.update(values)
        cfg_path.write_text(json.dumps(existing, indent=2))
        logger.info("vault-recall: config saved to %s", cfg_path)

    def _read_saved_config(self, hermes_home: str) -> dict[str, Any]:
        cfg_path = Path(hermes_home) / "vault_recall_config.json"
        if cfg_path.exists():
            try:
                return json.loads(cfg_path.read_text())
            except Exception:
                pass
        return {}


# ── Plugin entry point ───────────────────────────────────────────────────────

def register(ctx: Any) -> None:  # noqa: D103
    ctx.register_memory_provider(VaultRecallProvider())
