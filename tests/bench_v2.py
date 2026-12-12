"""50-question held-out retrieval benchmark (v2). Run: python tests/bench_v2.py
Usage: bench_v2.py [questions.json] [hybrid|fts|semantic]. Scores answerable questions: PASS if ALL required strings appear in the top-5 recalled chunks.
6 unanswerable questions are reported (top hit shown) but NOT scored; judging abstention needs an LLM or a human.
Retrieval-only: it measures whether the right text is recalled, not whether a model answers correctly."""
import importlib.util, json, os, sys, time
from pathlib import Path
vi = Path(os.environ.get("VAULT_INDEX_PY", os.path.expanduser("~/.hermes/scripts/vault_index.py")))
spec = importlib.util.spec_from_file_location("vi", vi); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
qf = sys.argv[1] if len(sys.argv) > 1 else "bench_v2_questions.json"
MODE = sys.argv[2] if len(sys.argv) > 2 else "hybrid"   # hybrid | fts | semantic
data = json.load(open(Path(__file__).parent / qf))
em = m._load_embedder(silent=True)
if em: em.encode(["warmup"])
by, fails, times = {}, [], []
for it in data["answerable"]:
    t0 = time.perf_counter(); res, _ = m.timed_search(it["q"], top=5, mode=MODE); ms = (time.perf_counter()-t0)*1000; times.append(ms)
    blob = " ".join(r["heading"]+" "+r["body"]+" "+r["path"] for r in res).lower()
    ok = all(k.lower() in blob for k in it["must"])
    by.setdefault(it["type"], [0,0]); by[it["type"]][1] += 1; by[it["type"]][0] += ok
    if not ok: fails.append((it["id"], it["q"], it["must"], [r["path"].split("/")[-1] for r in res[:3]]))
n = len(data["answerable"]); p = sum(v[0] for v in by.values()); times.sort()
print(f"Answerable: {p}/{n} ({p/n*100:.0f}%)   p50 {times[n//2]:.1f} ms   p95 {times[int(n*.95)]:.1f} ms")
for t,(a,b) in sorted(by.items()): print(f"  type {t}: {a}/{b}")
for f in fails: print("FAIL", f[0], f[1], "need", f[2], "got", f[3])
print("\nUnanswerable (not scored) - top hit shown, a correct system should surface nothing relevant:")
for q in data["unanswerable"]:
    r, _ = m.timed_search(q, top=1, mode=MODE); print("  -", q, "->", (r[0]["path"].split("/")[-1] + " | " + r[0]["body"][:70].replace("\n"," ")) if r else "no results")
sys.exit(0)
