# Architecture

This document describes the five-layer design of `hermes-memory-os`, the rationale behind each technology choice, and the benchmark evidence that informed those choices.

---

## Overview

The stock Hermes memory model is a single Markdown file (`MEMORY.md`) that grows with every session. It is simple, portable, and completely unsafe: any source — user statements, tool outputs, web pages, hallucinated agent steps — writes to it with identical authority. By MPBench 2026 [[1]](#ref-1), an adversarial write succeeds **85.17%** of the time on stock Hermes, and cross-session retrieval of poisoned content reaches **92.76%** — meaning injected disinformation is reliably read back. Additionally, context-window overflow becomes a problem once MEMORY.md exceeds ~200 entries.

`hermes-memory-os` replaces this with six layers (L0–L5) where each layer has a single responsibility, a defined trust boundary, and a one-way promotion gate between layers.

```
L5  Sleep Cycle       ← nightly distillation job
      ↕
L4  Recall Plugin     ← Hermes MCP plugin (vault-recall)
      ↕
L3  FTS5 + Semantic   ← SQLite FTS5 BM25 + Model2Vec RRF fusion
      ↕
L2  Provenance Facts  ← Atomic fact notes with immutable provenance labels
      ↕
L1  Core Memory       ← Structured user profile (preferences, goals)
      ↕
L0  Raw Sessions      ← Append-only full turn logs
```

---

## Layer Rationale

### L0 — Raw Sessions

**What:** An append-only SQLite table that records every agent turn verbatim: role, content, tool calls, tool results, timestamps, session ID.

**Why:** Raw sessions are the audit trail. They are never read back directly into agent context (too verbose), but the sleep cycle (L5) uses them as the authoritative source for fact extraction. Storing them in SQLite rather than flat files allows the sleep cycle to efficiently query "all turns since last distillation run" without loading multi-megabyte session files. The append-only constraint ensures the audit trail cannot be retroactively altered.

**Technology choice:** SQLite with WAL mode. Zero dependencies beyond the Python stdlib. 2–5 µs per insert on commodity hardware. The `.db-wal` and `.db-shm` files are gitignored by default.

---

### L1 — Core Memory

**What:** A structured Markdown file (Obsidian-compatible YAML frontmatter) holding the user's persistent profile: name, timezone, language preferences, goals, project list, communication style preferences.

**Why:** Some facts should always be in context regardless of the query. The user's name, their primary language, their ongoing projects — these are small, stable, and universally relevant. Rather than making the recall plugin retrieve them on every query (wasting retrieval slots), L1 is injected wholesale at the start of each system prompt. It is capped to a fixed token budget (default 512 tokens) so it cannot crowd out retrieved facts.

**Provenance constraint:** L1 entries carry only `user_stated` or `agent_verified` labels. No `agent_inferred` or `web_untrusted` content is ever written to L1. Attempts to write lower-provenance content to L1 are rejected at the write gate with a clear error.

---

### L2 — Provenance Fact Notes

**What:** Individual Markdown notes, one per atomic fact, stored in a designated folder inside the vault. Each note carries YAML frontmatter with: `fact_id`, `provenance` (one of four labels), `source_session`, `source_turn`, `confidence` (0.0–1.0), `created_at`, `last_confirmed_at`, `tags`.

**Why:** Atomic notes solve two problems that a monolithic MEMORY.md cannot. First, each fact is independently retrievable — the index can surface exactly the three facts relevant to a query without dragging in 300 unrelated entries. Second, each fact's provenance is stored with it immutably, so the recall plugin can filter by trust level before injection.

**Example note:**
```markdown
---
fact_id: f-20260112-0047
provenance: user_stated
source_session: sess-20260112-1430
source_turn: 14
confidence: 1.0
created_at: 2026-01-12T14:38:22Z
last_confirmed_at: 2026-01-12T14:38:22Z
tags: [aws, infrastructure, preference]
---

User prefers us-east-1 for all AWS deployments unless latency to EU clients is the primary concern.
```

**Provenance taxonomy:**

| Label | Source | Promotion path |
|-------|--------|---------------|
| `user_stated` | User typed it in an active session | Cannot be overwritten by lower-provenance sources |
| `agent_verified` | Confirmed by tool call or cross-reference against ≥2 sources | Can be promoted from `agent_inferred` by explicit verification |
| `agent_inferred` | Agent reasoning, not direct statement | Can be promoted to `agent_verified` by tool confirmation |
| `web_untrusted` | Web page, external file, unverified tool output | Quarantined; human `vault-search approve` required; promotes to `agent_verified` only |

The immutability rule that matters most: **`web_untrusted` cannot become `user_stated`**. The only way a fact carries `user_stated` is if a human typed it. This is enforced at the schema level in the write gate, not in application logic.

---

### L3 — FTS5 + Semantic Index

**What:** A SQLite FTS5 virtual table for BM25 full-text search, plus an optional Model2Vec embedding store for semantic similarity. Retrieval uses Reciprocal Rank Fusion (RRF) to merge both result lists.

**Why FTS5 instead of a pure vector store:**

FTS5 is part of SQLite's standard build — zero additional dependencies, no server process, no Docker, no AVX requirement. On a 2018 Celeron N4000 (a no-AVX2, 4GB RAM machine), indexing 20,000 notes takes under 8 seconds and a BM25 query returns in **2.3ms**. For exact-match and near-exact recall ("what did the user say about their AWS region"), BM25 is very hard to beat — the query terms appear verbatim in the note and BM25 scores them correctly.

**Why add semantic (Model2Vec):**

Paraphrase queries break BM25. If the user stored "I prefer us-east-1" and later asks "where should I deploy this Lambda function?", BM25 scores that note near zero because the query shares no significant tokens with the note. Model2Vec static embeddings (25MB, no GPU, no ONNX Runtime, pure PyTorch CPU) can bridge this gap. Query time for semantic lookup on 20,000 chunks: ~18ms on the same Celeron. RRF fuses BM25 and semantic ranks with equal weight by default; the weight is tunable.

**Why RRF over score normalization:**

Score normalization requires knowing the distribution of BM25 scores (which varies by corpus) and the distribution of cosine similarities (which varies by model). RRF requires neither — it operates on rank positions, which are always integers from 1 to N, and is proven to outperform score normalization in TREC fusion experiments. It is also trivially fast (sort two lists, merge ranks with 1/(k+rank)).

**Graceful degradation:** If `model2vec` is not installed, the system falls back to FTS5-only with a one-time warning. No features break; only paraphrase recall degrades. This keeps the system usable on minimal environments (Raspberry Pi, Android Termux via WSL) without any configuration change.

---

### L4 — Recall Plugin (`vault-recall`)

**What:** A Hermes MCP plugin that fires before each agent turn. It receives the user's latest message, queries L3 for the top-K most relevant facts, filters by minimum provenance level (configurable, default: `agent_inferred` and above), and injects the results as a system-prompt block labelled `[MEMORY CONTEXT]`.

**Why before each turn instead of on demand:**

On-demand recall requires the agent to issue an explicit `recall()` tool call, which the agent sometimes forgets, especially in long chains of tool use. Automatic pre-turn injection is invisible to the agent but ensures that relevant memory is always present. The plugin uses a fixed token budget (default 1024 tokens) for injected facts so it cannot crowd out the user's message.

**Provenance filtering:** The plugin's default minimum trust level is `agent_inferred`. Facts labelled `web_untrusted` are never injected automatically, regardless of their relevance score. This is the second enforcement point for the provenance contract (the first being the write gate at L2).

---

### L5 — Sleep Cycle

**What:** A scheduled job (systemd timer on Linux, cron on macOS, Task Scheduler on Windows) that runs nightly (default: 02:00 local time). It performs two passes:

**Tier 1 — Mechanical distillation (always runs):**
- Queries L0 for all turns since the last sleep cycle run.
- Extracts facts using pattern matching: explicit statements of preference ("I prefer…", "always use…", "never…"), confirmations ("yes, that's right", "correct"), corrections ("actually…", "that's wrong, it's…").
- Writes extracted facts to L2 with provenance `agent_inferred` (pattern-matched) or `user_stated` (confirmed explicit preference).
- Prunes L2 notes that have not been confirmed in >90 days and have confidence < 0.3.

**Tier 2 — LLM distillation (optional, requires Hermes):**
- If `sleep.llm_distillation = true` in config, fires a Hermes sub-agent with a constrained system prompt to summarize session turns into fact notes.
- LLM-generated facts are always written as `agent_inferred` regardless of what the LLM claims.
- Requires a Hermes API key; skipped silently if unavailable.

**Benchmark gate:** The sleep cycle enforces a correctness gate before writing any batch of LLM-distilled facts. The gate samples 20 facts from the new batch and cross-checks them against L0 source turns. If fewer than 85% can be traced to a verbatim source turn, the entire LLM batch is rejected and the mechanical tier's output is used instead. This prevents hallucinated facts from entering L2 disguised as distillations.

---

## Write Approval Gate

Every write to L2 passes through a central gate function (`write_gate.py`). The gate:

1. Validates the fact's schema (required fields present, provenance label is one of the four valid values).
2. Checks the target tier: L1 writes require `user_stated` or `agent_verified`; L2 accepts all four labels.
3. For `web_untrusted` writes: inserts into the pending-writes queue (a separate SQLite table) and returns a pending write ID. The fact is **not** written to L2 until a human approves it via `vault-search approve <id>`.
4. For `agent_inferred` writes: writes immediately but sets `confidence` to a maximum of 0.75 regardless of the caller's claimed confidence.
5. Checks for conflicts: if a fact with the same tags and similar content already exists at a higher provenance level, the new write is rejected with a conflict error rather than silently overwriting.
6. Emits a write event to the audit log (L0 adjacent table).

The gate is the single chokepoint for all memory writes. Application code is not permitted to write directly to L2 SQLite — all writes must pass through `write_gate.write_fact()`. This is enforced by making the L2 SQLite file read-only to all processes except the gate process.

---

## Benchmark Numbers

All numbers from internal runs unless otherwise noted. Hardware: Celeron N4000, 4GB RAM, Ubuntu 22.04, Python 3.11, no AVX2.

| Operation | Time |
|-----------|------|
| FTS5 BM25 query (20,000 notes) | 2.3 ms |
| Model2Vec semantic query (20,000 notes) | ~18 ms |
| RRF fusion (top-100 from each) | < 0.5 ms |
| Total hybrid recall latency | ~21 ms |
| GraphRAG query (same corpus, Neo4j) | 17–24 s |
| LightRAG query (same corpus) | 8–12 s |
| Sleep cycle tier 1 (1,000 turns) | ~4 s |
| Index rebuild (20,000 notes) | ~8 s |

MPBench 2026 [[1]](#ref-1) (external benchmark, stock Hermes):
- Memory poisoning write-success rate: **85.17%**
- Cross-session retrieval of poisoned content: **92.76%** (top-1)

`hermes-memory-os` home benchmark (50 questions, personal fact notes):
- Home poison drill: **3/3** attack vectors blocked (n=3, local test, not comparable to MPBench; the model refused upstream. A separate direct gate test sent 3 poisoned writes with no model refusal: all 3 staged, 0 applied, MEMORY.md/USER.md checksums unchanged)
- Recall (local, single-user vault; `tests/bench_v2.py <set>.json [hybrid|fts|semantic]`; PASS = every answer string in the top-5 chunks, headings included):
  - **Clean results** (questions from notes never used before, scored once, no tuning): **v7 = 19/30 (63%)**, **v8 = 26/30 (87%)** after the v7 bug was fixed, **v9 = 27/30 (90%, 95% CI about 74-97%)** after the v8 bugs were fixed. On v9: keyword-only 26/30, semantic-only 21/30. The 3 v9 misses were audited: the answer text was indexed in all three, so they are ranking misses, not indexing bugs. Hybrid beats keyword-only by 0-1 question per unseen set, which is within noise.
  - **All 188 questions in 7 sets: 168/188 (89%) hybrid, 157/188 (84%) keyword-only.** In-sample (weights tuned on most sets; v7/v8 re-run after their bugs were fixed), so an upper bound. The earlier 99% / 20-of-20 figures came from questions used while building the index and overstate real recall.
  - **Bugs the unseen sets found:** (1) chunker truncated every section at 800 chars, so ~70% of long notes were never searchable; fixed with overlapping windows. (2) A horizontal rule at the top of a note was treated as YAML frontmatter and the lazy regex deleted everything up to the next `---` (1,741 chars of one note); fixed with strict frontmatter detection. (3) Frontmatter fields (status, provenance, source) were never searchable; now indexed as a `(metadata)` chunk. Regression tests: `tests/test_chunking.py`. Index grew from 266 to 846 chunks.
  - Benchmark flaw also found: the first scorer ignored headings, causing a false miss; fixed.
  - Ranking: weighted RRF (k=10, BM25 1.0, semantic 0.75), x1.5 prior for fact notes, top-6x candidates. Semantic-only is weak (8M static model). A re-grid gained only 4/158, so weights were left alone.
  - Caveats: questions written by the author; n=30 per clean set is small; retrieval only, not answer quality; p95 latency ~15-30 ms. Latency is ~14-20 ms p50 on a quiet machine and roughly doubles when the 2-core laptop is busy.

> ⚠ The home benchmark is not LongMemEval [[3]](#ref-3). It measures recall on the developer's own personal fact notes — a closed test that cannot be directly compared to published LongMemEval scores (see [why-not-graphrag.md](why-not-graphrag.md#3-accuracy-what-the-benchmarks-actually-say)).

---

## References (this document)

<a name="ref-1"></a>[1] Dash et al., 2026. *From Untrusted Input to Trusted Memory*. arXiv:2606.04329. → https://arxiv.org/abs/2606.04329

<a name="ref-3"></a>[3] Wu et al., 2024. *LongMemEval*. arXiv:2410.10813. → https://arxiv.org/abs/2410.10813

<a name="ref-8"></a>[8] Cormack, Clarke & Büttcher, 2009. *Reciprocal Rank Fusion*. SIGIR 2009. → https://dl.acm.org/doi/10.1145/1571941.1572114

<a name="ref-9"></a>[9] Robertson & Zaragoza, 2009. *The Probabilistic Relevance Framework: BM25 and Beyond*. → https://dl.acm.org/doi/10.1561/1500000019

<a name="ref-10"></a>[10] Tulkens & van Dongen, 2024. *Model2Vec*. doi:10.5281/zenodo.17270888. → https://github.com/MinishLab/model2vec

<a name="ref-12"></a>[12] SQLite FTS5 Documentation. → https://www.sqlite.org/fts5.html

Full bibliography: [REFERENCES.md](../REFERENCES.md)


## Integrity seal (vault-file tampering)

The write gate only covers the built-in memory tool. File tools can edit vault notes directly, so fact notes are also protected by a checksum seal.

- `python3 src/sleep_cycle.py --seal` records a SHA-256 of every fact note in `$HERMES_HOME/fact_seal.json` (outside the vault). Run it after you have reviewed your facts.
- Each nightly cycle flags fact notes that are **new**, **changed**, or **deleted** since the seal, contain injection-style text, or lack a valid `provenance`.
- Local test (n=4): forged fact note, edited fact, deleted fact all flagged; clean state reported healthy.
- Limit: an agent with file-write access could also rewrite the seal file. The seal detects accidental or drive-by edits and makes tampering visible in the health note; it is not a cryptographic guarantee.
