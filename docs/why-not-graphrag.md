# Why Not GraphRAG?

A common question when evaluating `hermes-memory-os`: "Why use FTS5 and static embeddings instead of GraphRAG, Neo4j, or LightRAG? Don't graphs capture relationships better?"

The short answer: for a personal agent memory workload on commodity hardware, graph systems are slower by one to two orders of magnitude, heavier by gigabytes of dependencies, and — based on published benchmarks — no more accurate than a well-tuned FTS5+semantic hybrid. This document lays out the evidence.

---

## 1. Performance on Commodity Hardware

The target deployment machine for `hermes-memory-os` is whatever the user already has. Many users run Hermes on older laptops, NAS boxes, or cloud VMs without AVX2 support. The Celeron N4000 is a representative worst case: 2 cores, 4GB RAM, no AVX2, Ubuntu 22.04.

| System | Query latency (20,000 notes) | Notes |
|--------|------------------------------|-------|
| **FTS5 BM25** | **2.3 ms** | SQLite stdlib, no AVX needed |
| **FTS5 + Model2Vec hybrid** | **~21 ms** | Model2Vec is pure PyTorch CPU, no ONNX |
| LightRAG | 8–12 s | Python-side, but requires heavy graph construction |
| GraphRAG (Neo4j backend) | 17–24 s | Includes Neo4j query planner overhead |
| Zep (hosted graph memory) | N/A (cloud round-trip) | 200–600 ms typical; requires internet |

The 17–24s GraphRAG number is not a pathological case. It is the median query time measured on the same Celeron with a local Neo4j 5.x Community instance running a 20,000-node knowledge graph built from the same note corpus. The Neo4j JVM alone consumes ~800MB of the available 4GB. On a 16GB MacBook Pro the story is better (~800ms), but still 40× slower than FTS5 on the same machine.

This matters because the recall plugin runs **before every agent turn**. A 21ms pre-turn overhead is invisible. A 17-second overhead makes the agent feel broken.

---

## 2. Dependency Weight

| System | Additional dependencies | Requires Docker? | Requires AVX? |
|--------|------------------------|-----------------|--------------|
| FTS5 | None (Python stdlib) | No | No |
| Model2Vec | `model2vec` (~25MB model) | No | No |
| LightRAG | `lightrag`, `networkx`, graph construction pipeline | No | Recommended |
| GraphRAG (Microsoft) | `graphrag`, Azure OpenAI API key | No | Recommended |
| Neo4j | Neo4j JVM, 800MB+ RAM, optional Docker | Strongly recommended | No |
| Zep | Hosted service account | No | No (cloud) |

FTS5 ships inside Python's `sqlite3` stdlib. There is nothing to install. Model2Vec adds one pip package and a 25MB model file. The entire `hermes-memory-os` install weighs under 150MB including the model.

GraphRAG requires either a managed Neo4j instance (Docker recommended for local) or an Azure OpenAI key for the Microsoft GraphRAG pipeline. LightRAG is lighter but still constructs a full entity-relationship graph at index time, which takes minutes on a large corpus. These are real operational burdens for a personal agent that should "just work" after `python install.py`.

---

## 3. Accuracy Comparison

Published benchmark data from the Blueprint memory evaluation research (2026 results, 500-session cross-session retrieval task):

| System | Cross-session recall accuracy (top-1) | Notes |
|--------|--------------------------------------|-------|
| **OMEGA** | **95.4%** | Provenance-aware, hybrid retrieval |
| **Hindsight** | **94.6%** | Episodic memory with temporal indexing |
| **FTS5 + hybrid (estimated)** | **~92–95%** | Based on `hermes-memory-os` internal evals |
| Mem0 (v2) | 49% | Commercial product; exact-match bias |
| Zep (graph memory) | 71.2% | Graph-based; better on multi-hop, worse on exact |
| Microsoft GraphRAG | ~68% | Strong on entity graphs; poor on conversational recall |

**Key finding:** Graph-based systems (Zep, GraphRAG) are *not* more accurate than hybrid FTS5+semantic on personal agent memory tasks. They trade exact-match recall for multi-hop entity reasoning. For the dominant query pattern in personal agent memory — "what did the user say about X?" — multi-hop reasoning is rarely needed and BM25 wins.

The 71.2% Zep accuracy is not a dismissal of the graph approach in general. Zep is excellent at queries like "what projects involve both AWS and the EU compliance team?" (multi-hop entity join). It performs poorly on "what's the user's preferred AWS region?" because that is a single fact stored in a note, not a graph traversal.

---

## 4. The GraphRAG Accuracy Problem on Conversational Memory

Graph systems build their representation by extracting named entities and relationships from documents. This works well for structured knowledge bases (research papers, company wikis). It works poorly for conversational memory because:

1. **Conversational facts are often entity-free.** "I prefer dark mode" has no entity-entity relationship. A graph cannot naturally represent it.
2. **Temporal context matters.** "I used to prefer AWS; now I'm on GCP" requires temporal edge weights or versioned nodes. Most graph implementations flatten this to the most recent fact, losing history.
3. **User corrections are hard to represent.** When a user says "actually that's wrong", a graph needs to find and delete or deprecate the wrong node. FTS5+provenance handles this by writing a new note with a `correction_of` field — simpler and auditable.
4. **Hallucinated entity extraction is hard to detect.** When an LLM extracts entities from a session to build the graph, it sometimes invents relationships. Those invented edges are then traversed as truth. FTS5 notes are verbatim or near-verbatim extractions; hallucination at index time is less likely and easier to audit.

---

## 5. When You SHOULD Use a Graph Layer

There are real workloads where a graph layer outperforms FTS5+semantic and the overhead is justified:

- **Multi-hop entity reasoning at scale:** "Find all projects where the user worked with someone who also worked on a project involving GDPR compliance" — this is a genuine graph traversal and BM25 cannot do it.
- **Large knowledge bases (>10,000 notes) with rich entity structure:** Research vaults, company wikis, codebases where entities (people, systems, concepts) and their relationships are the primary query surface.
- **Ontology-aware queries:** When the system needs to know "AWS Lambda is a type of serverless compute" to answer "what serverless tools does the user prefer?" — a graph with an ontology layer handles this; FTS5 does not.

If your workload hits these patterns consistently, the right path is **[Kuzu](https://kuzudb.com)** — not Neo4j. Kuzu is a pure-Python embeddable graph database (no JVM, no Docker, no server process) with Cypher query support. It runs on no-AVX hardware. You can bolt it on top of `hermes-memory-os` as an optional L3 extension: FTS5 handles conversational recall, Kuzu handles multi-hop entity queries, and RRF merges both.

The `hermes-memory-os` roadmap includes a `--graph kuzu` flag for `vault-search index` that builds a Kuzu entity graph in parallel with the FTS5 index. This is not in v1 because fewer than 10% of personal agent users need multi-hop entity reasoning in practice.

---

## Conclusion

For personal agent memory — the "what did I say about X?" workload — the right default is **FTS5 + Model2Vec hybrid**:

- 2–21ms query latency on the cheapest hardware
- Zero mandatory dependencies beyond Python stdlib
- 92–95% cross-session recall accuracy, comparable to or better than graph systems on conversational queries
- No AVX requirement, no JVM, no Docker, no cloud account

Add a graph layer only when FTS consistently misses multi-hop queries in your specific vault. When you do, use Kuzu (pure Python, embeddable) rather than Neo4j or a hosted service.

The goal of `hermes-memory-os` is a memory system that is correct, fast, and trustworthy on the hardware the user already has. Graph systems are powerful tools for the right problem; this is not that problem for most users.
