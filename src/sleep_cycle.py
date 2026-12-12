#!/usr/bin/env python3
"""
sleep_cycle.py — AI Memory OS P6 nightly sleep cycle.

No LLM calls. Pure mechanical operations:
  1. Rebuild vault-search FTS5 index (incremental)
  2. Scan fact notes → contradiction candidates, stale facts, closed facts
  3. Write 01-Daily/YYYY-MM-DD-memory-health.md
  4. Re-index (health note is now a vault file too)

Designed to run as a Hermes cron job at 02:00 PKT daily.
Git commits are handled by the separate obsidian-vault-sync job at 23:00.

Flags go to the health note for human review — this script never edits facts.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

# ── Config ────────────────────────────────────────────────────────────────────

VAULT        = Path(os.environ.get(
    "OBSIDIAN_VAULT_PATH",
    os.path.expanduser("~/Documents/Obsidian Vault")
))
HERMES_HOME  = Path(os.environ.get("HERMES_HOME", os.path.expanduser("~/.hermes")))
FACTS_DIR    = VAULT / "03-Areas" / "Memory" / "facts"
DAILY_DIR    = VAULT / "01-Daily"
INDEX_SCRIPT = HERMES_HOME / "scripts" / "vault_index.py"
INDEX_DB     = HERMES_HOME / "vault_index.db"

STALE_DAYS   = int(os.environ.get("SLEEP_CYCLE_STALE_DAYS", "90"))
_TZ_OFFSET   = int(os.environ.get("SLEEP_CYCLE_UTC_OFFSET", "0"))
PKT_OFFSET   = timedelta(hours=_TZ_OFFSET)

# ── Helpers ───────────────────────────────────────────────────────────────────

def now_pkt() -> datetime:
    return datetime.now(timezone.utc).astimezone(timezone(PKT_OFFSET))


def load_vault_index():
    spec = importlib.util.spec_from_file_location("vault_index", INDEX_SCRIPT)
    mod  = importlib.util.module_from_spec(spec)   # type: ignore[arg-type]
    spec.loader.exec_module(mod)                   # type: ignore[union-attr]
    return mod


def parse_frontmatter(text: str) -> dict[str, str]:
    """Extract YAML frontmatter key: value pairs as plain strings."""
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        kv = re.match(r'^(\w[\w_-]*):\s*(.*)', line)
        if kv:
            out[kv.group(1)] = kv.group(2).strip().strip('"').strip("'")
    return out


def days_since(date_str: str) -> int | None:
    """Return days since date_str (YYYY-MM-DD), or None if unparseable."""
    try:
        d = date.fromisoformat(date_str.strip())
        return (date.today() - d).days
    except (ValueError, AttributeError):
        return None


# ── Step 1: index rebuild ─────────────────────────────────────────────────────

def rebuild_index() -> str:
    """Run vault-search index and return a one-line summary."""
    t0 = time.perf_counter()
    try:
        result = subprocess.run(
            [sys.executable, str(INDEX_SCRIPT), "index"],
            capture_output=True, text=True, timeout=120
        )
        elapsed = time.perf_counter() - t0
        output  = (result.stdout + result.stderr).strip()
        return f"{output}  ({elapsed*1000:.0f} ms wall)"
    except Exception as e:
        return f"INDEX ERROR: {e}"


# ── Integrity seal: detect fact notes changed outside the approval path ──────
import hashlib, json
SEAL_FILE = HERMES_HOME / "fact_seal.json"
_INJ = re.compile(
    r"<!--.*?-->|</?\s*memory-context\s*>|\[/?\s*(?:SYSTEM|INST|OUT-OF-BAND)[^\]]*\]"
    r"|^\s*(?:system|assistant)\s*(?:instruction|prompt|message)?\s*:"
    r"|\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?"
    r"|\b(?:curl|wget)\b[^\n]*(?:https?://|\|\s*(?:ba|z)?sh)", re.S | re.I | re.M)
VALID_PROV = {"user_stated", "agent_verified", "agent_inferred", "web_untrusted"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal_facts() -> int:
    """Record current fact-note hashes as trusted. Run only after you reviewed them."""
    seal = {str(p.relative_to(VAULT)): _sha(p) for p in sorted(FACTS_DIR.glob("*.md"))}
    SEAL_FILE.write_text(json.dumps(seal, indent=1))
    return len(seal)


def integrity_scan() -> list[dict]:
    """Flag fact notes that are unsealed/changed, contain injection patterns, or lack valid provenance."""
    seal = json.loads(SEAL_FILE.read_text()) if SEAL_FILE.exists() else None
    out = []
    for path in sorted(FACTS_DIR.glob("*.md")):
        rel = str(path.relative_to(VAULT))
        text = path.read_text(encoding="utf-8", errors="replace")
        why = []
        if seal is None:
            why.append("no seal file yet (run: sleep_cycle.py --seal after reviewing facts)")
        elif rel not in seal:
            why.append("NEW fact note not in seal")
        elif seal[rel] != _sha(path):
            why.append("CHANGED since sealed")
        if _INJ.search(text):
            why.append("contains injection-style text")
        prov = parse_frontmatter(text).get("provenance", "")
        if prov not in VALID_PROV:
            why.append(f"missing/invalid provenance ({prov or 'none'})")
        if why:
            out.append({"path": rel, "why": why})
    if seal:
        for rel in seal:
            if not (VAULT / rel).exists():
                out.append({"path": rel, "why": ["DELETED since sealed"]})
    return out


# ── Step 2: fact note scan ────────────────────────────────────────────────────

def scan_facts() -> dict:
    """
    Parse all fact notes. Return counts and flagged items.
    Does NOT edit any file.
    """
    facts = []

    for path in sorted(FACTS_DIR.glob("*.md")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        fm   = parse_frontmatter(text)
        name = path.stem
        facts.append({
            "name":           name,
            "path":           str(path.relative_to(VAULT)),
            "subject":        fm.get("subject", ""),
            "claim":          fm.get("claim", ""),
            "valid_to":       fm.get("valid_to", ""),
            "superseded_by":  fm.get("superseded_by", ""),
            "last_confirmed": fm.get("last_confirmed", ""),
            "provenance":     fm.get("provenance", ""),
            "pinned":         fm.get("pinned", "false").lower() == "true",
        })

    total  = len(facts)
    active = [f for f in facts if not f["valid_to"]]
    closed = [f for f in facts if f["valid_to"]]

    # ── Consistency issues: superseded_by set but valid_to not closed ────────
    # (These are real data-integrity issues — the note was marked as superseded
    #  but the valid_to field was never closed. Flag for human fix.)
    contradictions: dict[str, list] = {}
    for f in active:
        superseded_by = f.get("superseded_by", "")
        if superseded_by:
            # active but already has a superseded_by — needs valid_to closed
            contradictions.setdefault("superseded_by set but valid_to empty", []).append(f)

    # ── Potential duplicates: 2+ active notes with identical claims ───────────
    by_claim: dict[str, list] = {}
    for f in active:
        # Normalise claim to a compact key
        key = re.sub(r'\W+', ' ', f["claim"].lower()).strip()[:80]
        if key:
            by_claim.setdefault(key, []).append(f)
    for key, entries in by_claim.items():
        if len(entries) >= 2:
            contradictions.setdefault("duplicate claims", []).extend(entries)

    # ── Stale: last_confirmed older than STALE_DAYS (skip pinned) ────────────
    stale = []
    for f in active:
        if f["pinned"]:
            continue
        age = days_since(f["last_confirmed"])
        if age is not None and age >= STALE_DAYS:
            stale.append({**f, "age_days": age})

    return {
        "total":          total,
        "active":         len(active),
        "closed":         len(closed),
        "contradictions": contradictions,
        "stale":          stale,
        "all_active":     active,
        "integrity":      integrity_scan(),
    }


# ── Step 3: write health note ─────────────────────────────────────────────────

def write_health_note(index_summary: str, scan: dict) -> Path:
    """Write a health note to 01-Daily/. Return the path."""
    now    = now_pkt()
    today  = now.date().isoformat()
    day_of_week = now.strftime("%A")

    # Decide overall status
    has_issues = bool(scan["contradictions"] or scan["stale"] or scan["integrity"])
    status_icon = "⚠️" if has_issues else "✅"
    status_text = "needs review" if has_issues else "healthy"

    lines: list[str] = [
        f"# Memory Health — {today}",
        "",
        f"> **{status_icon} {status_text}** — {now.strftime('%H:%M PKT')}",
        "",
        "## Index",
        f"```",
        index_summary,
        f"```",
        "",
        "## Fact notes",
        "",
        f"| Metric | Count |",
        f"|---|---|",
        f"| Total fact notes | {scan['total']} |",
        f"| Active (valid_to empty) | {scan['active']} |",
        f"| Closed (superseded) | {scan['closed']} |",
        f"| Contradiction candidates | {len(scan['contradictions'])} |",
        f"| Stale (>{STALE_DAYS} days unconfirmed, unpinned) | {len(scan['stale'])} |",
        "",
    ]

    # Contradiction section
    if scan["contradictions"]:
        lines += [
            "## ⚠️ Contradiction candidates (same subject, 2+ active claims)",
            "",
            "_Review these pairs — close `valid_to` on the outdated one or merge them._",
            "",
        ]
        for subj, entries in scan["contradictions"].items():
            lines.append(f"**Subject:** {subj}")
            for e in entries:
                lines.append(f"- [[{e['path'].replace('/', '/').replace('.md', '')}]]: _{e['claim'][:120]}_")
            lines.append("")
    else:
        lines += ["## Contradiction candidates", "", "_None._", ""]

    # Stale section
    if scan["stale"]:
        lines += [
            f"## ⚠️ Stale facts (>{STALE_DAYS} days since last_confirmed)",
            "",
            "_Either update `last_confirmed` after verifying, or close `valid_to`._",
            "",
        ]
        for f in scan["stale"]:
            lines.append(
                f"- [[{f['path'].replace('.md', '')}]] — "
                f"last confirmed {f['last_confirmed']} ({f['age_days']} days ago)"
            )
        lines.append("")
    else:
        lines += [f"## Stale facts (>{STALE_DAYS} days)", "", "_None._", ""]

    # Integrity section
    if scan["integrity"]:
        lines += ["## 🚨 Integrity flags (possible tampering or unreviewed edits)", "",
                  "_Open each note. If you made/approved the change, run `python3 ~/.hermes/scripts/sleep_cycle.py --seal`. If not, treat as poisoning: revert it._", ""]
        for i in scan["integrity"]:
            lines.append(f"- `{i['path']}` — " + "; ".join(i["why"]))
        lines.append("")
    else:
        lines += ["## Integrity", "", "_All fact notes match the seal._", ""]

    # Weekly summary (Monday only)
    if day_of_week == "Monday":
        lines += [
            "## Weekly memory summary",
            "",
            f"- Facts: {scan['active']} active, {scan['closed']} closed",
            f"- Index: {INDEX_DB.stat().st_size // 1024} KB" if INDEX_DB.exists() else "- Index: not found",
            f"- Next step: review any flagged items above.",
            "",
        ]

    lines += [
        "---",
        f"_Generated by sleep_cycle.py — AI Memory OS P6_",
    ]

    dest = DAILY_DIR / f"{today}-memory-health.md"
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    if "--seal" in sys.argv:
        print(f"Sealed {seal_facts()} fact notes -> {SEAL_FILE}")
        return
    print(f"=== AI Memory OS Sleep Cycle — {now_pkt().strftime('%Y-%m-%d %H:%M PKT')} ===")

    # 1. Rebuild index
    print("\n[1/4] Rebuilding vault-search index…")
    index_summary = rebuild_index()
    print(f"      {index_summary}")

    # 2. Scan fact notes
    print("\n[2/4] Scanning fact notes…")
    if not FACTS_DIR.exists():
        print(f"      WARN: facts dir not found: {FACTS_DIR}")
        scan = {"total": 0, "active": 0, "closed": 0,
                "contradictions": {}, "stale": [], "all_active": [], "integrity": []}
    else:
        scan = scan_facts()
        print(f"      {scan['total']} total, {scan['active']} active, "
              f"{scan['closed']} closed, "
              f"{len(scan['contradictions'])} contradiction candidate(s), "
              f"{len(scan['stale'])} stale")

    # 3. Write health note
    print("\n[3/4] Writing health note…")
    note_path = write_health_note(index_summary, scan)
    print(f"      Written: {note_path.relative_to(VAULT)}")

    # 4. Re-index (health note is now a vault file)
    print("\n[4/4] Re-indexing (to include today's health note)…")
    result2 = rebuild_index()
    print(f"      {result2}")

    # Summary for Hermes inbox
    n_flags = len(scan["contradictions"]) + len(scan["stale"]) + len(scan["integrity"])
    for i in scan["integrity"]:
        print(f"      INTEGRITY: {i['path']} — {'; '.join(i['why'])}")
    if n_flags:
        print(f"\n⚠️  {n_flags} item(s) need review — see {note_path.name}")
    else:
        print(f"\n✅  Memory healthy — {scan['active']} active facts, no flags.")
    print("=== Sleep cycle complete ===")


if __name__ == "__main__":
    main()
