# hermes-memory-os

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)
![License MIT](https://img.shields.io/badge/license-MIT-green)
![Platform Linux](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows%20WSL2-lightgrey)

**Provenance-enforced local memory for Hermes agents. Free. No GPU. No cloud.**

---

## What it is

`hermes-memory-os` is a drop-in memory layer for [Hermes agent](https://hermes-agent.nousresearch.com) that replaces the default MEMORY.md append loop with a five-layer architecture: raw session storage, structured core memory, provenance-tagged fact notes, a hybrid FTS5+semantic index, and a recall plugin that injects verified facts before each agent turn. Every piece of information is tagged at write time with one of four provenance labels — `user_stated`, `agent_verified`, `agent_inferred`, or `web_untrusted` — and those labels are immutable: web-sourced content can never be promoted to `user_stated` without explicit human confirmation. A nightly sleep cycle distills raw sessions into durable facts, keeping storage lean and recall fast regardless of session volume.

The problem this solves is real and measured. On stock Hermes, the flat MEMORY.md approach has an **85.17% memory-poisoning write-success rate** (MPBench 2026): an adversarial page, a hallucinated tool result, or an aggressive system prompt can overwrite ground truth with plausible fiction in four out of five attempts. Compound that with no overflow protection and MEMORY.md bloats to hundreds of entries within days of active use, pushing recall accuracy below 50% as the context window fills with stale noise. `hermes-memory-os` fixes both failure modes — provenance enforcement blocks poisoning at the write gate, and the indexed tier keeps recall sub-5ms on commodity hardware with no GPU required.

---

## Architecture

| Layer | Name | What it stores | Technology |
|-------|------|---------------|------------|
| L0 | Raw sessions | Full turn logs, tool calls, raw outputs | SQLite (append-only) |
| L1 | Core memory | Structured user profile, preferences, goals | Markdown + YAML frontmatter |
| L2 | Provenance fact notes | Atomic facts with source, confidence, provenance label | Markdown notes (Obsidian-compatible) |
| L3 | FTS5 + semantic index | BM25 full-text + Model2Vec embeddings, RRF fusion | SQLite FTS5 + model2vec (optional) |
| L4 | Recall plugin | Injects top-K relevant facts before each agent turn | Hermes MCP plugin (`vault-recall`) |
| L5 | Sleep cycle | Distills L0 raw sessions → L2 fact notes; prunes stale entries | Python scheduler (cron or systemd) |

---

## Quick Start

```bash
# 1. Clone
git clone https://github.com/your-org/hermes-memory-os.git
cd hermes-memory-os

# 2. Install
python install.py

# 3. Index your vault (or create a fresh one)
vault-search index --vault ~/vault

# 4. Tell Hermes to use the recall plugin
hermes config set memory.provider vault-recall

# 5. Done — start a Hermes session and ask anything from a previous session
hermes
```

---

## Features

| Feature | Stock Hermes | hermes-memory-os |
|---------|-------------|-----------------|
| Memory poisoning protection | ❌ None — any source can overwrite | ✅ 4-tier provenance gate; web content quarantined |
| Recall accuracy | ⚠️ ~50% at >200 entries (context overflow) | ✅ 92–95% (FTS5+hybrid, MPBench-style eval) |
| Memory overflow risk | ❌ MEMORY.md grows unbounded | ✅ Sleep cycle caps and prunes automatically |
| Auto-recall before turns | ❌ Manual or full-file injection | ✅ Top-K relevant facts injected per turn |
| Cross-session distillation | ❌ No — each session is isolated | ✅ Sleep cycle merges sessions nightly |
| Runs on no-AVX hardware | ✅ Yes (no index) | ✅ Yes — FTS5 fallback, Model2Vec optional |
| Cost | Free | Free |

---

## Requirements

- **Python 3.10+**
- **Hermes agent** (for the recall plugin integration)
- **Obsidian vault** or any folder of Markdown files (auto-created if absent)
- **~50 MB disk** for the Model2Vec static embedding model
- **model2vec** Python package — optional; system degrades gracefully to FTS5-only if absent

---

## Platform Support

| Platform | Status | Notes |
|----------|--------|-------|
| Linux | ✅ Full | Recommended. All features including sleep-cycle systemd timer. |
| macOS (Apple Silicon) | ✅ Full | Model2Vec inference faster than x86 on M-series chips. |
| Windows WSL2 | ✅ Full | Use WSL2 Ubuntu; all bash paths work. systemd available in WSL2 2.0+. |
| Windows native | ⚠️ CLI + MCP only | Bash-free paths work; sleep cycle must be run via Task Scheduler manually. |
| Android / iOS | ❌ Not supported | — |

---

## Commands Reference

```bash
# Index or re-index a vault
vault-search index [--vault PATH] [--reset]

# Semantic + FTS5 hybrid search
vault-search query "what did the user say about their AWS setup"

# BM25-only search (fastest, exact match)
vault-search query --mode fts "AWS region preference"

# Semantic-only search
vault-search query --mode semantic "cloud infrastructure choices"

# Inspect provenance of a note
vault-search provenance <note-id>

# Run the sleep cycle manually (distill sessions → fact notes)
vault-search sleep [--dry-run]

# Show index statistics
vault-search stats

# Approve a pending web_untrusted write (promotes to agent_verified)
vault-search approve <write-id>

# Reject a pending write
vault-search reject <write-id>

# List pending writes awaiting approval
vault-search pending

# Rebuild embeddings after model change
vault-search reindex --embeddings

# Export facts as JSON for external tools
vault-search export [--provenance user_stated] [--output facts.json]
```

---

## How It Works — Provenance Taxonomy

Every fact written to the memory layer carries one of four immutable provenance labels:

| Label | Meaning | Can be recalled without warning? |
|-------|---------|----------------------------------|
| `user_stated` | The user typed this explicitly in a Hermes session | ✅ Yes — highest trust |
| `agent_verified` | Agent confirmed via tool call or cross-reference | ✅ Yes — high trust |
| `agent_inferred` | Agent concluded this by reasoning, not direct statement | ⚠️ Yes, with confidence score |
| `web_untrusted` | Sourced from a web page, tool output, or external file | ❌ Quarantined — human approval required to promote |

**Why this matters:** The core failure mode in stock Hermes is that an adversarial web page, a misconfigured MCP tool, or a hallucinated agent step can write to MEMORY.md with the same authority as a direct user statement. `hermes-memory-os` breaks that equivalence at the schema level. A `web_untrusted` write enters a pending queue and cannot be injected into future agent context until a human runs `vault-search approve`. Crucially, there is **no promotion path** from `web_untrusted` directly to `user_stated` — promotion via `approve` yields `agent_verified` at most. Only the user typing a statement in an active session creates `user_stated` facts.

This design means that even a fully compromised tool chain cannot silently overwrite a user's core preferences, credentials, or goals.

---

## Documentation

- [Architecture deep-dive](docs/architecture.md) — layer rationale, benchmark numbers, sleep cycle design
- [Getting started](docs/getting-started.md) — full install walkthrough with troubleshooting
- [Cross-platform guide](docs/cross-platform.md) — WSL2, macOS, no-AVX hardware setup
- [Why not GraphRAG?](docs/why-not-graphrag.md) — performance and accuracy comparison

---

## License

MIT © 2026 hermes-memory-os contributors. See [LICENSE](LICENSE).
