"""Regression test: long sections must be fully indexed (old chunker truncated at 800 chars).
Run: python tests/test_chunking.py"""
import importlib.util, os, sys
from pathlib import Path
p = Path(os.environ.get("VAULT_INDEX_PY", Path(__file__).parent.parent / "src" / "vault_index.py"))
spec = importlib.util.spec_from_file_location("vi", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

para = lambda i: f"Paragraph {i}. " + ("filler words here " * 12) + f"UNIQUE_TOKEN_{i}.\n\n"
body = "".join(para(i) for i in range(40))           # ~10k chars, one section
parts = m._windows(body)
joined = " ".join(parts)
missing = [i for i in range(40) if f"UNIQUE_TOKEN_{i}." not in joined]
print("windows:", len(parts), "| max len:", max(map(len, parts)), "| missing tokens:", missing)
assert not missing, "content dropped"
assert max(map(len, parts)) <= m.CHUNK_SIZE
assert m._windows("") == [] and m._windows("short") == ["short"]
# boundary answer: token straddling a window edge must appear whole in at least one window
edge = "x" * (m.CHUNK_SIZE - 5) + " ANSWER_STRING_ON_EDGE " + "y" * 400
assert any("ANSWER_STRING_ON_EDGE" in w for w in m._windows(edge)), "boundary answer lost"
print("PASS")

# frontmatter detection: a leading horizontal rule must NOT swallow content
fm, bd = m._split_frontmatter("---\n\n## 1. Section\n\nKEEP_ME text\n\n---\n\nmore KEEP_TOO")
assert fm == "" and "KEEP_ME" in bd and "KEEP_TOO" in bd, "horizontal rule treated as frontmatter"
fm, bd = m._split_frontmatter("---\nstatus: pending-review\nprovenance: agent_inferred\n---\n# Title\nbody")
assert "pending-review" in fm and bd.lstrip().startswith("# Title")
fm, bd = m._split_frontmatter("---\nrandom-scan\n---\n[[x]]\ntext")
assert fm == "random-scan"
print("PASS frontmatter")
