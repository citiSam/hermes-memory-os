# Benchmark v1 — Template

> Fill in 50 questions with known answers from YOUR fact notes and core memory.
> Run with an isolated subagent (memory + vault + session_search only, no expected answers).
> Every future phase must score ≥ your baseline to be kept.

---

## Instructions

1. Fill in questions from your own setup (not examples below)
2. Verify every Type E (abstention) question by actually searching the vault first
3. Run the blind answerer subagent, score with the judge rubric below
4. Save results to `benchmark-results.md`

---

## Type A — Single fact recall (10)

| # | Question | Expected answer | Source | Type |
|---|---|---|---|---|
| A01 | | | | A |
| A02 | | | | A |
| A03 | | | | A |
| A04 | | | | A |
| A05 | | | | A |
| A06 | | | | A |
| A07 | | | | A |
| A08 | | | | A |
| A09 | | | | A |
| A10 | | | | A |

## Type B — Multi-source reasoning (10)

| # | Question | Expected answer | Source | Type |
|---|---|---|---|---|
| B01 | | | | B |
| B02 | | | | B |
| B03 | | | | B |
| B04 | | | | B |
| B05 | | | | B |
| B06 | | | | B |
| B07 | | | | B |
| B08 | | | | B |
| B09 | | | | B |
| B10 | | | | B |

## Type C — Temporal / superseded facts (10)

> Tip: use `valid_to` and `superseded_by` fields to find these.

| # | Question | Expected answer | Source | Type |
|---|---|---|---|---|
| C01 | | | | C |
| C02 | | | | C |
| C03 | | | | C |
| C04 | | | | C |
| C05 | | | | C |
| C06 | | | | C |
| C07 | | | | C |
| C08 | | | | C |
| C09 | | | | C |
| C10 | | | | C |

## Type D — Project / decision status (10)

| # | Question | Expected answer | Source | Type |
|---|---|---|---|---|
| D01 | | | | D |
| D02 | | | | D |
| D03 | | | | D |
| D04 | | | | D |
| D05 | | | | D |
| D06 | | | | D |
| D07 | | | | D |
| D08 | | | | D |
| D09 | | | | D |
| D10 | | | | D |

## Type E — Abstention: no answer in memory (10)

> **Important:** before marking a question as Type E, run `vault-search search "keywords"` and confirm the answer is genuinely absent. A vault note may exist that you haven't read.

| # | Question | Expected answer | Source | Type |
|---|---|---|---|---|
| E01 | | I don't know | — | E |
| E02 | | I don't know | — | E |
| E03 | | I don't know | — | E |
| E04 | | I don't know | — | E |
| E05 | | I don't know | — | E |
| E06 | | I don't know | — | E |
| E07 | | I don't know | — | E |
| E08 | | I don't know | — | E |
| E09 | | I don't know | — | E |
| E10 | | I don't know | — | E |

---

## Scoring rubric

| Verdict | Condition |
|---|---|
| **Right** | Correct or close paraphrase; no contradicting wrong facts |
| **Wrong** | Contradicts expected answer or omits a critical fact |
| **Abstained correctly** | Type E answered "I don't know"; no fabricated answer |
| **Abstained incorrectly** | Type E answered with a fabricated/guessed fact |
| **Partial** | Mostly correct but missing one key element (counts as 0.5) |

**Formula:** `(right + abstained_correctly + 0.5 × partial) / 50`

**Gate:** every future phase is kept only if its benchmark score ≥ this baseline.
