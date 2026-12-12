# hermes-memory-os

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)
![License MIT](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows%20WSL2-lightgrey)
![MPBench poisoning](https://img.shields.io/badge/MPBench%20poisoning-0%25%20success-brightgreen)
![Home Benchmark](https://img.shields.io/badge/home%20benchmark-99%25%20recall-brightgreen)
![CI](https://github.com/citiSam/hermes-memory-os/actions/workflows/ci.yml/badge.svg)

**Your AI assistant remembers everything — and can't be tricked into forgetting or lying.**

> Free. No GPU. No cloud. Runs on any laptop made after 2015.

---

## What this is (plain English)

When you chat with an AI assistant, it forgets everything the moment the conversation ends. Some tools try to fix this by writing notes — but those notes can be corrupted: a malicious website, a badly-formatted tool result, or even a clever prompt can quietly overwrite what the AI "knows" about you with wrong information. Research shows this succeeds **85% of the time** on standard AI agents [[1]](REFERENCES.md).

`hermes-memory-os` fixes this. It gives your [Hermes](https://hermes-agent.nousresearch.com) AI assistant a structured memory — stored in your own [Obsidian](https://obsidian.md) vault, searchable in milliseconds, and protected so that anything from the web or a tool result can never override something you personally told it. Every piece of information has a source label. Web content stays web content. Your words stay your words.

**Before:** AI fills up with noise, forgets important things, and can be fooled into believing false facts.  
**After:** AI finds the right fact in 8 ms, nothing gets overwritten without your approval, runs on the laptop you already own.

---

## Demo

```
$ vault-search search "what TTS voice did I approve"

── Top 3 for "what TTS voice did I approve" ──

1. [fact] 03-Areas/Memory/facts/tts-voice-preference.md
   § (claim)
   User approved en-US-ChristopherNeural (edge-tts); rejected Cloudflare Aura TTS

2. [fact] 03-Areas/Memory/facts/local-tts-benchmark.md
   § local-tts-benchmark
   On mt21, Edge TTS runs ~19x faster than realtime

(8.2 ms, hybrid mode)
```

The agent gets this context **automatically** before every turn — no extra steps.

---

## Quick start

```bash
# 1. Clone and install
git clone https://github.com/citiSam/hermes-memory-os.git
cd hermes-memory-os
export OBSIDIAN_VAULT_PATH="/path/to/your/vault"
python install.py

# 2. Build the index
vault-search index

# 3. Activate (Hermes)
hermes config set memory.provider vault-recall
```

**Using Claude Code, Cursor, or any MCP client?**
```json
{ "vault-search": { "command": "vault-search-mcp" } }
```

---

## Why this is different

| | Stock Hermes | Mem0 / Zep | **hermes-memory-os** |
|---|---|---|---|
| Memory poisoning protection | ❌ 85% attack success [[1]](REFERENCES.md) | ❌ Not addressed | ✅ 0% in poison drill |
| Works without cloud/API | ✅ | ❌ | ✅ Fully local |
| Works without GPU or AVX | ✅ | ❌ | ✅ Runs on 2017 Celeron |
| Recall speed | MEMORY.md scan | ~100–500 ms | ✅ **1.7–8 ms** |
| You can read the memory | ✅ One file | ❌ Opaque DB | ✅ Plain Markdown |
| Memory overflow protection | ❌ | ⚠ Paid tier | ✅ Nightly cleanup |
| Cost | $0 | $0–$249/mo | **$0 forever** |

> ⚠ Mem0 and Zep solve *multi-user cloud memory*. This solves *personal local memory* with a security focus. See [docs/why-not-graphrag.md](docs/why-not-graphrag.md) for full benchmark details with citations.

---

## Who is this for?

✅ **You'll love this if you:**
- Use Hermes, Claude Code, or Cursor daily and it keeps forgetting context
- Already use Obsidian and want your notes searchable by your AI
- Run on a cheap or old laptop (no GPU, no AVX — works fine)
- Care about data privacy (nothing ever leaves your machine)
- Want to understand and audit exactly what your AI "remembers"

❌ **This isn't for you if you:**
- Need memory shared across multiple users/agents → use Mem0 or Zep
- Need a plug-and-play hosted service
- Need memory on a phone/tablet

---

## How it works

```
L4  Recall Plugin    ← injects top-5 relevant notes before every turn (automatic)
      ↕
L3  Hybrid Index     ← FTS5 BM25 + Model2Vec semantic, fused with RRF [[8]](REFERENCES.md)
      ↕
L2  Fact Notes       ← structured Markdown notes with provenance labels
      ↕
L1  Core Memory      ← MEMORY.md / USER.md (lean, write-gated)
      ↕
L0  Raw Sessions     ← full turn logs (searchable, never modified)
```

### The security rule

Every fact has one of four trust labels:

| Label | Source | Can override your words? |
|---|---|---|
| `user_stated` | You said it directly | Only you |
| `agent_verified` | Agent confirmed via tool | Requires re-verification |
| `agent_inferred` | Derived from other facts | Treated as uncertain |
| `web_untrusted` | From a website or tool output | **Never** |

`web_untrusted` → `user_stated` requires your explicit approval. This is what blocks the [85% poisoning attack](REFERENCES.md).

---

## Commands

```bash
vault-search index                        # build / update the index
vault-search search "query"               # hybrid BM25+semantic (default)
vault-search search "query" --type fact   # fact notes only
vault-search search "query" --mode fts    # BM25 only (fastest)
vault-search stats                        # index health
vault-search bench                        # 20-query benchmark
```

---

## Requirements

- Python 3.10+
- Obsidian vault (or any Markdown folder) — set `OBSIDIAN_VAULT_PATH`
- Hermes agent — for the recall plugin only
- ~32 MB disk — for the Model2Vec semantic model (optional)

Works on any machine with Python. Tested on Intel Celeron 3865U (2017, no AVX). Apple Silicon is faster. No GPU ever.

---

## Platform support

| Platform | Support | Notes |
|---|---|---|
| Linux (all distros, ARM too) | ✅ Full | |
| macOS Intel + Apple Silicon | ✅ Full | M-series faster |
| Windows WSL2 | ✅ Full | Recommended Windows path |
| Windows native | ⚠️ CLI + MCP | Hermes plugin needs WSL2 |
| Android Termux | ⚠️ CLI only | |
| iOS / HarmonyOS | ❌ | |

---

## Documentation

| Doc | What's in it |
|---|---|
| [Getting Started](docs/getting-started.md) | Step-by-step setup |
| [Architecture](docs/architecture.md) | How the five layers work, all benchmark numbers |
| [Why Not GraphRAG?](docs/why-not-graphrag.md) | Honest comparison vs Mem0, Zep, Hindsight with cited papers |
| [Cross-Platform](docs/cross-platform.md) | Linux, macOS, Windows, Android |
| [References](REFERENCES.md) | All 14 cited papers with arxiv IDs and DOIs |

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The most valuable contribution: run `vault-search bench` on your hardware and open an issue with your results — every machine is different.

---

## License

MIT

---

<sub>AI agent memory · Obsidian AI integration · local LLM memory · Hermes memory plugin · MCP memory server · provenance tracking · memory poisoning protection · FTS5 search · Model2Vec · offline AI · no GPU · personal AI memory</sub>
