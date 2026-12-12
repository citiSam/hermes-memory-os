#!/usr/bin/env python3
"""
install.py — Cross-platform setup for hermes-memory-os.

Works on Linux, macOS, and Windows (native + WSL2).
Run once after cloning:
    python install.py

What it does:
1. Copies src/ scripts to ~/.hermes/scripts/
2. Copies plugins/vault-recall/ to ~/.hermes/plugins/
3. Installs model2vec into the active Python env (optional — skip with --no-semantic)
4. Creates CLI wrappers appropriate for your platform
5. Runs the first vault-search index build
6. Prints next steps

Flags:
  --no-semantic    Skip model2vec install (FTS5-only mode, no 50MB download)
  --no-index       Skip the first index build
  --hermes-home X  Override Hermes home directory (default: ~/.hermes)
  --vault-path X   Set OBSIDIAN_VAULT_PATH (or set the env var yourself)
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

HERE         = Path(__file__).parent.resolve()
HOME         = Path.home()
IS_WINDOWS   = platform.system() == "Windows"
IS_WSL       = "microsoft" in platform.uname().release.lower() if hasattr(platform.uname(), "release") else False


def run(cmd: list[str], **kwargs) -> int:
    print(f"  $ {' '.join(cmd)}")
    return subprocess.run(cmd, **kwargs).returncode


def copy_tree(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for f in src.rglob("*"):
        if f.is_file() and not f.name.startswith(".") and "__pycache__" not in str(f):
            rel = f.relative_to(src)
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)


def make_cli_wrapper(hermes_home: Path, scripts_dir: Path) -> None:
    """Create platform-appropriate CLI wrapper for vault-search."""
    vault_index = scripts_dir / "vault_index.py"
    vault_mcp   = scripts_dir / "vault_mcp_server.py"

    if IS_WINDOWS and not IS_WSL:
        # Windows .bat wrapper
        bin_dir = HOME / "AppData" / "Local" / "Programs" / "hermes-memory-os"
        bin_dir.mkdir(parents=True, exist_ok=True)
        (bin_dir / "vault-search.bat").write_text(
            f'@echo off\npython "{vault_index}" %*\n'
        )
        (bin_dir / "vault-search-mcp.bat").write_text(
            f'@echo off\npython "{vault_mcp}" %*\n'
        )
        print(f"  Windows wrappers created in: {bin_dir}")
        print(f"  Add {bin_dir} to your PATH to use `vault-search` from anywhere.")
    else:
        # Unix shell wrapper
        bin_dir = HOME / ".local" / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)

        for name, script in [("vault-search", vault_index), ("vault-search-mcp", vault_mcp)]:
            wrapper = bin_dir / name
            wrapper.write_text(
                f"#!/usr/bin/env bash\nexec python3 \"{script}\" \"$@\"\n"
            )
            wrapper.chmod(0o755)
        print(f"  CLI wrappers created: {bin_dir}/vault-search")


def main() -> None:
    parser = argparse.ArgumentParser(description="Install hermes-memory-os")
    parser.add_argument("--no-semantic", action="store_true", help="Skip model2vec install")
    parser.add_argument("--no-index",    action="store_true", help="Skip first index build")
    parser.add_argument("--hermes-home", default=str(HOME / ".hermes"), help="Hermes home dir")
    parser.add_argument("--vault-path",  default="", help="Path to your Obsidian vault")
    args = parser.parse_args()

    hermes_home = Path(args.hermes_home)
    scripts_dir = hermes_home / "scripts"
    plugins_dir = hermes_home / "plugins"

    print("\n── hermes-memory-os installer ──────────────────────────\n")

    # 1. Copy scripts
    print("[1/5] Copying scripts to ~/.hermes/scripts/ ...")
    copy_tree(HERE / "src", scripts_dir)
    print(f"  ✓ {len(list((HERE / 'src').glob('*.py')))} scripts installed")

    # 2. Copy plugin
    print("[2/5] Installing vault-recall plugin ...")
    copy_tree(HERE / "plugins" / "vault-recall", plugins_dir / "vault-recall")
    print("  ✓ vault-recall plugin installed")

    # 3. Install model2vec (optional)
    if not args.no_semantic:
        print("[3/5] Installing model2vec (optional semantic layer) ...")
        rc = run([sys.executable, "-m", "pip", "install", "model2vec", "--quiet"])
        if rc == 0:
            print("  ✓ model2vec installed")
        else:
            print("  ⚠ model2vec install failed — will use FTS5-only mode (still works)")
    else:
        print("[3/5] Skipping model2vec (--no-semantic)")

    # 4. Create CLI wrappers
    print("[4/5] Creating CLI wrappers ...")
    make_cli_wrapper(hermes_home, scripts_dir)

    # 5. First index build
    if not args.no_index:
        vault_path = args.vault_path or os.environ.get("OBSIDIAN_VAULT_PATH", "")
        if not vault_path:
            print("\n[5/5] Skipping index build — OBSIDIAN_VAULT_PATH not set.")
            print("  Set it and run:  vault-search index")
        else:
            print(f"[5/5] Building vault index (vault: {vault_path}) ...")
            env = {**os.environ, "OBSIDIAN_VAULT_PATH": vault_path}
            run([sys.executable, str(scripts_dir / "vault_index.py"), "index"], env=env)
    else:
        print("[5/5] Skipping index build (--no-index)")

    print("\n── Done ──────────────────────────────────────────────────\n")
    print("Next steps:")
    print("  1. Set OBSIDIAN_VAULT_PATH in your shell profile (if not set)")
    print("  2. vault-search index                 ← build/update the index")
    print("  3. hermes config set memory.provider vault-recall  ← activate plugin")
    print("  4. hermes plugins doctor ~/.hermes/plugins/vault-recall  ← verify")
    print("\nOptional — MCP server for Claude Code / Cursor:")
    print('  Add to your MCP config: {"vault-search": {"command": "vault-search-mcp"}}')
    print("\nOptional — nightly sleep cycle:")
    print("  hermes cron create \"0 2 * * *\" --name memory-sleep-cycle \\")
    print("    --script sleep_cycle.py --no-agent --deliver local")
    print()


if __name__ == "__main__":
    main()
