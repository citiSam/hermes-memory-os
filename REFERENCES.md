# References

Full bibliography for all claims in hermes-memory-os documentation.
Entries are numbered sequentially and grouped by topic.

---

## Memory Poisoning & Security

**[1]** Dash, P., Ge, T., Jain, A., Shah, T., & Shang, Z. (2026).
*From Untrusted Input to Trusted Memory: A Systematic Study of Memory Poisoning Attacks in LLM Agents.*
arXiv:2606.04329 [cs.CR/cs.AI]. June 3, 2026.
Introduces MPBench. Reports 85.17% write-success rate and 92.76% cross-session retrieval on Hermes (Nous Research) with the write-approval gate off. Tests show standard prompt-injection defenses do not cover memory poisoning.
→ https://arxiv.org/abs/2606.04329

**[2]** Chen, B. et al. (2024).
*AgentPoison: Red-teaming LLM Agents via Poisoning Memory or Knowledge Bases.*
arXiv:2407.12784. July 2024.
Foundational prior work on memory/knowledge-base poisoning in agent systems; precursor to MPBench taxonomy.
→ https://arxiv.org/abs/2407.12784

---

## Memory Benchmarks

**[3]** Wu, X. et al. (2024).
*LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory.*
arXiv:2410.10813. October 2024.
Standard benchmark for agent memory systems. 500 questions across 5 categories: information extraction, multi-session reasoning, temporal reasoning, knowledge updates, and abstention. ICLR 2025.
→ https://arxiv.org/abs/2410.10813

**[4]** An independent evaluation (arXiv:2603.04814, 2026) measured Mem0 at **49.0%** on LongMemEval using GPT-4o as the reader model. Mem0 itself has not published an official LongMemEval score.
→ https://arxiv.org/abs/2603.04814

---

## Existing Memory Systems

**[5]** Rasmussen, D. et al. (2025).
*Zep: A Temporal Knowledge Graph Architecture for Agent Memory.*
arXiv:2501.13956. January 2025.
Bi-temporal knowledge graph (Graphiti). Reports **71.2%** on LongMemEval_S with GPT-4o (vs full-context baseline 60.2%). Latency drops from 28.9s → 2.58s. Context tokens: 115k → 1.6k.
⚠ Note: tested with GPT-4o; not directly comparable to systems tested with other models.
→ https://arxiv.org/abs/2501.13956

**[6]** Vectorize.io (2025).
*Hindsight is 20/20: Building Agent Memory that Retains, Recalls, and Reflects.*
arXiv:2512.12818. December 2025. MIT license.
Four-network architecture (RETAIN, RECALL, REFLECT). Paper reports **91.4%** on LongMemEval with a large backbone; vendor's live benchmark page (benchmarks.hindsight.vectorize.io, September 2026) shows **94.6%** with Gemini-3 Pro.
⚠ Note: 94.6% uses Gemini-3 Pro; 91.4% from the paper uses a different backbone — the two numbers are not directly comparable. Independent reproduction by Virginia Tech Sanghani Center and Washington Post researchers.
→ https://arxiv.org/abs/2512.12818

**[7]** OMEGA (OmegaMax, 2026).
Hybrid retrieval pipeline (vector similarity + FTS5 + semantic reranking). Reports **95.4%** (task-weighted average; raw: 466/500 = 93.2%) on LongMemEval with GPT-4.1. Measured February 2026.
⚠ Note: 95.4% is task-weighted, not raw accuracy. Uses GPT-4.1 — not directly comparable to Zep (GPT-4o) or Hindsight (Gemini-3 Pro).
→ https://omegamax.co/benchmarks

---

## Retrieval Algorithms

**[8]** Cormack, G. V., Clarke, C. L. A., & Büttcher, S. (2009).
*Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods.*
SIGIR '09: Proceedings of the 32nd International ACM SIGIR Conference. July 2009.
Introduces RRF: `score(d) = Σ 1/(k + rank_i(d))`. Finds k = 60 robust across TREC runs. No score normalisation or training data required.
→ https://dl.acm.org/doi/10.1145/1571941.1572114

**[9]** Robertson, S. E., & Zaragoza, H. (2009).
*The Probabilistic Relevance Framework: BM25 and Beyond.*
Foundations and Trends in Information Retrieval, 3(4), 333–389.
Definitive retrospective on the BM25 scoring function. SQLite FTS5 implements a variant of this ranking (k₁=1.2, b=0.75 by default).
→ https://dl.acm.org/doi/10.1561/1500000019

---

## Embedding Models

**[10]** Tulkens, S., & van Dongen, T. (2024).
*Model2Vec: Fast State-of-the-Art Static Embeddings.*
Zenodo. doi:10.5281/zenodo.17270888. MIT license.
Distils sentence transformers into small, fast static embedding models (~30-50×smaller, ~500× faster). `potion-base-8M` (8M params, 256-dim) is the model used in this project.
→ https://github.com/MinishLab/model2vec
→ https://doi.org/10.5281/zenodo.17270888

---

## Graph RAG Systems

**[11]** Edge, D., Trinh, H., Cheng, N., Bradley, J. et al. (2024).
*From Local to Global: A Graph RAG Approach to Query-Focused Summarization.*
arXiv:2404.16130. April 24, 2024. Microsoft Research.
Introduces GraphRAG: LLM-extracted entity graph + community detection + per-community summaries. Evaluated on global sensemaking over ~1M-token corpora. Indexing (community extraction) takes ~281 minutes on the paper's dataset — appropriate for offline batch, not interactive personal memory.
→ https://arxiv.org/abs/2404.16130
→ https://github.com/microsoft/graphrag

---

## Databases & Storage

**[12]** SQLite FTS5 Documentation. SQLite Consortium.
Full-text search extension implementing BM25 (Okapi variant) with porter stemmer and unicode61 tokeniser. Ships with Python's stdlib `sqlite3` module; no separate install required.
→ https://www.sqlite.org/fts5.html

**[13]** Hipp, D. R. et al. SQLite: Small. Fast. Reliable. Choose any three.
SQLite is in the public domain. Used in every iOS device, every Firefox installation, Android, and macOS.
→ https://www.sqlite.org

---

## Benchmarking Methodology

**[14]** ⚠ **Comparability note (required reading):**
The LongMemEval scores cited above (**[4]–[7]**) use different reader models (GPT-4.1, Gemini-3 Pro, GPT-4o), different evaluation setups, and different test-set variants (LongMemEval_S vs full). They are **not directly comparable to each other** and are presented as reference points only.

`hermes-memory-os` has **not been measured on LongMemEval**. The 99% accuracy figure in this repository is from a home benchmark of 50 personal fact-recall questions — a closed test on the developer's own vault, not LongMemEval. It measures recall quality for a single-user personal memory workload and is not comparable to published LongMemEval scores.

---

*Last updated: 2026-12-12. If you find a citation error or a stale URL, please open an issue.*
