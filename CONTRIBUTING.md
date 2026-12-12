# Contributing to hermes-memory-os

Thank you for considering a contribution. This project is small and focused — the bar for a useful contribution is low.

---

## The most valuable contribution right now

Run `vault-search bench` on your machine and open an issue titled **"Benchmark: [your hardware]"** with:

```
Hardware: [CPU, RAM, OS]
FTS5-only: p50=Xms p95=Xms
Hybrid:    p50=Xms p95=Xms
Hits: X/20
model2vec available: yes/no
```

Every real measurement helps — especially non-x86 hardware (Apple Silicon, ARM, Windows native).

---

## Ways to contribute

| Type | How |
|---|---|
| **Bug report** | Open an issue, include OS/Python version and the full error |
| **Hardware benchmark** | Run `vault-search bench`, open an issue with results |
| **Documentation fix** | PR directly — fix typos, clarify steps, update stale info |
| **New feature** | Open an issue first to discuss, then PR |
| **Citation correction** | Open an issue if you find a wrong arxiv ID, stale URL, or misattributed number |

---

## Setup for development

```bash
git clone https://github.com/citiSam/hermes-memory-os.git
cd hermes-memory-os
python -m venv .venv && source .venv/bin/activate
pip install model2vec mcp
export OBSIDIAN_VAULT_PATH="/path/to/any/markdown/folder"
python src/vault_index.py index
python src/vault_index.py bench
```

---

## Code style

- Python 3.10+, stdlib preferred, minimal dependencies
- No type: ignore except for unavoidable MCP/model2vec stubs
- Every function that changes behaviour needs a comment explaining *why*, not *what*
- No personal data in code (paths via env vars only)
- Failing silently is OK for optional features (semantic layer absent → FTS5 fallback); failing loudly is OK for required features (index not found → clear error message)

---

## Pull request checklist

- [ ] `python src/vault_index.py bench` passes (20/20 hits, p95 < 50ms) on your machine
- [ ] No hardcoded paths or personal data
- [ ] If you change `vault_index.py` schema: bump the index by running `vault-search index --full`
- [ ] If you add a dependency: justify it in the PR description (why stdlib/existing deps can't cover it)

---

## What we won't merge

- Anything that requires AVX, a GPU, or a minimum RAM > 4GB
- Anything that sends data off-machine without explicit opt-in
- LLM consolidation that auto-applies writes without write_approval gating
- Dependencies that break the Windows native or ARM Linux paths

---

## Questions?

Open an issue — there are no dumb questions about memory poisoning or FTS5.
