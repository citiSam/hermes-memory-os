# Getting Started

## Prerequisites

| Requirement | Notes |
|---|---|
| Python 3.10+ | Check: `python3 --version` |
| Hermes agent | Required for the recall plugin only |
| Obsidian vault (or any markdown folder) | Set `OBSIDIAN_VAULT_PATH` env var |
| ~50 MB disk | For the Model2Vec semantic model (optional) |

---

## 1. Install

```bash
git clone https://github.com/citiSam/hermes-memory-os.git
cd hermes-memory-os

# Set your vault path (add to ~/.bashrc or ~/.zshrc to persist)
export OBSIDIAN_VAULT_PATH="/path/to/your/obsidian/vault"

python install.py
```

**Options:**
```bash
python install.py --no-semantic   # skip model2vec, FTS5-only (faster install)
python install.py --no-index      # skip first index build
python install.py --vault-path /path/to/vault   # pass vault path directly
```

---

## 2. Build the index

```bash
vault-search index
```

Takes ~200ms for a typical vault. Run again after adding notes.

Verify:
```bash
vault-search stats
# Index: ~/.hermes/vault_index.db  (984 KB)
# Files: 78  |  Chunks: 284  |  Embeddings: 284/284 chunks
# Mode:  hybrid (FTS5 + semantic)
```

---

## 3. Activate the recall plugin (Hermes only)

```bash
hermes config set memory.provider vault-recall
hermes plugins doctor ~/.hermes/plugins/vault-recall
# Should show: OK: runtime discovery, manifest parsing, import, and registration passed
hermes memory status
# Should show: Provider: vault-recall  |  Status: available ✓
```

From this point, the top-5 most relevant vault chunks are automatically injected before every Hermes turn.

---

## 4. Set up the MCP server (optional — Claude Code, Cursor, etc.)

Add to your MCP config:

```json
{
  "vault-search": {
    "command": "vault-search-mcp"
  }
}
```

Or for Claude Desktop (`~/.config/claude/claude_desktop_config.json`):
```json
{
  "mcpServers": {
    "vault-search": {
      "command": "vault-search-mcp"
    }
  }
}
```

Tools exposed: `vault_search`, `vault_stats`, `vault_index`.

---

## 5. Create fact notes

Fact notes are the heart of the system. Copy `templates/fact-note.md` to your vault's `03-Areas/Memory/facts/` folder for each important piece of information:

```bash
cp templates/fact-note.md "$OBSIDIAN_VAULT_PATH/03-Areas/Memory/facts/my-hardware.md"
```

Edit the file, fill in `subject`, `claim`, `provenance`, and `valid_from`. Then:

```bash
vault-search index   # pick up the new fact note
```

**Provenance levels (trust hierarchy):**

| Level | Use when |
|---|---|
| `user_stated` | The user said it directly in chat |
| `agent_verified` | Agent confirmed via tool/terminal |
| `agent_inferred` | Derived from other facts |
| `web_untrusted` | Came from a web page — **can never become `user_stated`** |

---

## 6. Schedule the nightly sleep cycle (optional)

```bash
hermes cron create "0 2 * * *" \
  --name memory-sleep-cycle \
  --script sleep_cycle.py \
  --no-agent \
  --deliver local \
  --timezone "Your/Timezone"   # e.g. America/New_York, Europe/London
```

This runs every night at 02:00 local time, rebuilds the index, checks fact integrity, and writes a health note to your daily log. No LLM calls — purely mechanical.

---

## 7. Run the benchmark (optional but recommended)

Before building on this system, establish your recall baseline:

1. Copy `templates/benchmark-template.md` to your vault
2. Fill in 50 questions from your own fact notes (5 types × 10)
3. Run the blind subagent test (see [architecture.md](architecture.md))
4. Record your baseline — every future change must beat it

---

## Updating

```bash
git pull
python install.py --no-index   # re-copies scripts and plugin
vault-search index             # rebuild index with any new features
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `vault-search: command not found` | Add `~/.local/bin` to your PATH |
| `Index not built` | Run `vault-search index` |
| `model2vec not available` | Run `pip install model2vec` or use `--no-semantic` |
| Plugin shows `unavailable` | Check `vault_index.db` exists: `vault-search stats` |
| Hermes browser conflict | Close Firefox before starting a Hermes session |
