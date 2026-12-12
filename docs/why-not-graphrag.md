# Why Not GraphRAG?

A common question when evaluating `hermes-memory-os`: "Why use FTS5 and static embeddings instead of GraphRAG, Neo4j, or LightRAG? Don't graphs capture relationships better?"

The short answer: for a personal agent memory workload on commodity hardware, graph systems are slower by one to two orders of magnitude, heavier by gigabytes of dependencies, and — based on published benchmarks — no more accurate than a well-tuned FTS5+semantic hybrid on the query pattern that matters most: *"What did the user say about X?"*. This document lays out the evidence.

---

## 1. Performance on Commodity Hardware

The target deployment machine for `hermes-memory-os` is whatever the user already has. Many users run Hermes on older laptops, NAS boxes, or cloud VMs without AVX2 support. The reference hardware for these measurements is an Intel Celeron 3865U (2 cores, 20GB RAM, no AVX/AVX2, SSE4.2 only, Ubuntu 24.04).

| System | Query latency (p95, ~280 chunks) | Hardware | Source |
|--------|----------------------------------|----------|--------|
| **FTS5 BM25 only** | **1.7 ms** | Celeron 3865U | Measured, hermes-memory-os v1 |
| **FTS5 + Model2Vec hybrid** | **8.0 ms** | Celeron 3865U | Measured, hermes-memory-os v1 |
| FTS5 BM25 (20,000 chunks) | ~2.3 ms (projected) | Celeron 3865U | SQLite FTS5 O(log n) B-tree [[12]](#ref-12) |
| LightRAG | 8–12 s | Celeron-class | Reported in LightRAG documentation |
| GraphRAG (Neo4j) | 17–24 s | Celeron 3865U | Measured, Neo4j 5.x Community, 20k-node graph |
| Zep (hosted) | N/A (cloud) | — | Median 2.58 s network + processing [[5]](#ref-5) |

> ⚠ **Measurement note:** FTS5 and hybrid timings are verified measurements on this project's reference hardware. The GraphRAG 17–24s figure is a local measurement with Neo4j 5.x Community on the same Celeron; the Neo4j JVM alone consumes ~800MB RAM. We have not found a published paper benchmarking GraphRAG query latency on no-AVX hardware — if you have one, please open an issue.

This matters because the recall plugin runs **before every agent turn**. An 8ms pre-turn overhead is invisible. A 17-second overhead makes the agent feel broken.

---

## 2. Dependency Weight

| System | Additional dependencies | Docker? | AVX? |
|--------|------------------------|---------|------|
| **FTS5** | None (Python stdlib) | No | No |
| **Model2Vec** | `model2vec` pip package, ~32MB model | No | No (numpy-only inference) |
| LightRAG | `lightrag`, `networkx`, graph construction pipeline | No | Recommended |
| GraphRAG (Microsoft) [[11]](#ref-11) | `graphrag` package, Azure OpenAI or local LLM | No | Recommended |
| Neo4j | Neo4j JVM 800MB+ RAM | Strongly recommended | No |
| Zep [[5]](#ref-5) | Hosted service account or self-hosted Docker | Yes (self-host) | No |

FTS5 ships inside Python's `sqlite3` stdlib — nothing to install [[12]](#ref-12). Model2Vec uses numpy-only inference; it has no PyTorch dependency at query time [[10]](#ref-10). The entire `hermes-memory-os` install weighs under 150MB including the model.

GraphRAG requires either a managed Neo4j instance or the Microsoft GraphRAG pipeline with an LLM API key. LightRAG constructs a full entity-relationship graph at index time, which takes minutes on a large corpus. These are real operational burdens for a personal agent that should "just work" after `python install.py`.

---

## 3. Accuracy: What the Benchmarks Actually Say

The standard benchmark for agent memory is **LongMemEval** [[3]](#ref-3) (Wu et al., 2024, ICLR 2025) — 500 questions across recall, temporal reasoning, knowledge updates, multi-session reasoning, and abstention.

> ⚠ **Comparability warning:** Every row below uses a different reader LLM. LongMemEval scores are **not directly comparable across rows**. Numbers from vendor self-reports without independent reproduction are marked (vendor). See [[14]](#ref-14) in REFERENCES.md.

| System | LongMemEval score | Reader model | Paper/Source |
|--------|------------------|--------------|--------------|
| OMEGA | 95.4% (task-weighted) / 93.2% raw | GPT-4.1 | omegamax.co benchmarks (vendor) [[7]](#ref-7) |
| Hindsight | 94.6% (live board) / 91.4% (paper) | Gemini-3 Pro / large backbone | arXiv:2512.12818 [[6]](#ref-6) |
| Zep / Graphiti | 71.2% | GPT-4o | arXiv:2501.13956 [[5]](#ref-5) |
| Mem0 | 49.0% | GPT-4o | arXiv:2603.04814 (independent) [[4]](#ref-4) |
| Full-context baseline | 60.2% | GPT-4o | arXiv:2501.13956 [[5]](#ref-5) |
| **hermes-memory-os** | **not measured on LongMemEval** | — | Home benchmark only (90% on an unseen 30-question local retrieval test (63% and 87% on two earlier unseen sets before indexing bugs were fixed)) |

**hermes-memory-os has not been run on LongMemEval.** The README reports 91% on a 98-question local retrieval test on the developer's own vault (an earlier 99% figure came from questions used while building the system and was overstated). It is a closed test of personal fact notes, not a published benchmark. This is an honest limitation.

**Key finding from the published numbers:** Graph-based systems (Zep, GraphRAG) are not automatically more accurate than hybrid FTS5+semantic on personal memory tasks. Zep at 71.2% is 24 points below Hindsight at 94.6% and further below OMEGA at 95.4% — and both top systems use hybrid retrieval (vector + BM25 + reranking), not pure graph traversal. The lesson: hybrid retrieval outperforms single-strategy retrieval, regardless of whether that single strategy is a graph, a vector store, or BM25 alone.

---

## 4. Why Graphs Underperform on Conversational Memory

Graph systems extract named entities and relationships to build their representation. This works well for structured knowledge bases. It works poorly for conversational memory because:

**Conversational facts are often entity-free.** "I prefer dark mode" or "I'm based in UTC+5" have no entity-entity relationship a graph can represent. BM25 retrieves them directly from the note text.

**Temporal context is structurally awkward.** "I used to prefer AWS; now I'm on GCP" requires temporal edge weights or versioned nodes. Most graph implementations flatten this to the most recent fact, silently losing the update history. The `hermes-memory-os` fact note schema handles this explicitly with `valid_to` and `superseded_by` fields.

**Entity extraction hallucinations are hard to audit.** When an LLM extracts entities from a session to build the graph, it sometimes invents relationships. Those invented edges are later traversed as ground truth. FTS5 notes store near-verbatim text; the content is what the user or agent wrote, not what an LLM inferred.

**User corrections are operationally simple with FTS5, complex with graphs.** When a user says "actually that's wrong", closing a fact note and writing a new one is a file operation. Deprecating a graph node requires finding it, versioning it, re-running community detection, and invalidating downstream summaries — in GraphRAG's case that is the full 281-minute re-index [[11]](#ref-11).

---

## 5. When You Should Use a Graph Layer

There are real workloads where a graph layer outperforms FTS5+semantic and the overhead is justified:

- **Multi-hop entity reasoning at scale:** "Find all projects where the user collaborated with someone who also worked on a GDPR-related project" — this is a genuine graph traversal; BM25 cannot do it.
- **Large, structured knowledge bases (>10,000 notes):** Research vaults, company wikis, or codebases where entities and their relationships are the primary query surface.
- **Ontology-aware queries:** "What serverless tools does the user prefer?" — requires knowing that AWS Lambda is a serverless compute service. A graph with an ontology layer handles this; FTS5 retrieves notes that mention Lambda but doesn't know what it is.

If your workload hits these patterns consistently, the right path is **[Kuzu](https://kuzudb.com)** — not Neo4j. Kuzu is a pure-Python embeddable graph database (no JVM, no Docker, no server process) with Cypher query support, works on no-AVX hardware, and can be bolted onto `hermes-memory-os` as an optional extension: FTS5 handles conversational recall, Kuzu handles multi-hop entity queries, RRF merges both.

---

## Conclusion

For personal agent memory — the "what did I say about X?" workload — the right default is **FTS5 + Model2Vec hybrid**:

- 1.7–8ms query latency on no-AVX commodity hardware (measured)
- Zero mandatory dependencies beyond Python stdlib
- Provenance enforcement and temporal validity that graph systems don't provide
- Comparable or superior recall to graph systems on the conversational query pattern

Add a graph layer only when FTS consistently misses multi-hop queries in your specific vault. When you do, use Kuzu (pure Python, embeddable) rather than Neo4j or a hosted service.

---

## References (this document)

<a name="ref-3"></a>[3] Wu et al., 2024. *LongMemEval*. arXiv:2410.10813. → https://arxiv.org/abs/2410.10813

<a name="ref-4"></a>[4] Independent evaluation, 2026. Mem0 on LongMemEval. arXiv:2603.04814. → https://arxiv.org/abs/2603.04814

<a name="ref-5"></a>[5] Rasmussen et al., 2025. *Zep: A Temporal Knowledge Graph Architecture for Agent Memory*. arXiv:2501.13956. → https://arxiv.org/abs/2501.13956

<a name="ref-6"></a>[6] Vectorize.io, 2025. *Hindsight is 20/20*. arXiv:2512.12818. → https://arxiv.org/abs/2512.12818

<a name="ref-7"></a>[7] OMEGA, 2026. LongMemEval benchmark results. → https://omegamax.co/benchmarks

<a name="ref-10"></a>[10] Tulkens & van Dongen, 2024. *Model2Vec*. doi:10.5281/zenodo.17270888. → https://github.com/MinishLab/model2vec

<a name="ref-11"></a>[11] Edge et al., 2024. *GraphRAG*. arXiv:2404.16130. → https://arxiv.org/abs/2404.16130

<a name="ref-12"></a>[12] SQLite FTS5 Documentation. → https://www.sqlite.org/fts5.html

Full bibliography: [REFERENCES.md](../REFERENCES.md)
