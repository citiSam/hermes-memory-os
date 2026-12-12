# Cross-Platform Support

## Linux — Full support ✅

All distributions with Python 3.10+. Tested on Ubuntu 22.04/24.04, works on Debian, Fedora, Arch, Alpine.

**ARM Linux (Raspberry Pi, etc.):** Works — Model2Vec uses numpy only, no SIMD requirements.

```bash
export OBSIDIAN_VAULT_PATH="/path/to/vault"
python install.py
```

---

## macOS — Full support ✅

Intel and Apple Silicon both work. Apple Silicon (M1/M2/M3) is actually faster than the reference hardware (Intel Celeron) since numpy uses NEON SIMD on ARM.

```bash
export OBSIDIAN_VAULT_PATH="/path/to/vault"
python3 install.py
```

If `vault-search` isn't found after install, add `~/.local/bin` to PATH in `~/.zshrc`:
```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

---

## Windows WSL2 — Full support ✅

Run everything inside WSL2. Performance is identical to Linux.

1. Install WSL2 with Ubuntu: `wsl --install`
2. Inside WSL: `export OBSIDIAN_VAULT_PATH="/mnt/c/Users/YourName/Documents/ObsidianVault"`
3. Run `python install.py` as normal

Your vault on the Windows filesystem is accessible via `/mnt/c/...`.

---

## Windows Native — CLI + MCP only ⚠️

The core scripts work on Windows native. The only limitation is that Hermes itself has limited Windows support, so the recall plugin may not work outside WSL2.

**What works natively:**
- `vault-search` CLI (all commands)
- `vault-search-mcp` MCP server (Claude Code, Cursor)
- `sleep_cycle.py` (run via Task Scheduler)

**What needs WSL2:**
- `vault-recall` Hermes plugin

**Setup:**
```bat
set OBSIDIAN_VAULT_PATH=C:\Users\YourName\Documents\ObsidianVault
python install.py
```

The installer creates `.bat` wrappers in `%LOCALAPPDATA%\Programs\hermes-memory-os\`. Add that folder to your PATH.

**Task Scheduler** (instead of cron):
1. Open Task Scheduler → Create Basic Task
2. Trigger: Daily at 02:00
3. Action: `python C:\Users\YourName\.hermes\scripts\sleep_cycle.py`

---

## Android (Termux) — CLI only ⚠️

Install Termux from F-Droid (not Google Play). Python and SQLite are available.

```bash
pkg install python
pip install model2vec
export OBSIDIAN_VAULT_PATH="/storage/emulated/0/ObsidianVault"
python vault_index.py index
python vault_index.py search "your query"
```

The MCP server and Hermes plugin are not available on Android.

---

## HarmonyOS / iOS — Not supported ❌

No Python runtime available outside jailbroken/developer environments.
