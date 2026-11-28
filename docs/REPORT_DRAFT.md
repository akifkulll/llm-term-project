# TurkishQL: Turkish Natural-Language Questions to Validated SQL

> **Draft for the team.** Everything marked ⟨…⟩ must be filled in by the team. Every number must come from your own
> runs (`results/*.md`). Every reference must be opened and checked before submission (SWE015 Section 7).

**Group No:** 2 · **Team:** SQLinguistics · **Topic:** 6 - Natural-Language Data Analysis (Text-to-SQL)
**Members (name - student ID):** Ata Sesli - ⟨ID⟩; Berke Durdu - ⟨ID⟩; Akif Kul - ⟨ID⟩; Gabriel Kesler - ⟨ID⟩; Mert Can Karataş - ⟨ID⟩; Mahmut Örnek - ⟨ID⟩; Büşra Ceylan - ⟨ID⟩; Aleyna Öner - ⟨ID⟩
**Repository:** https://github.com/ata-sesli/llm-term-project · **Video:** ⟨YouTube unlisted / Drive link⟩

---

## 1. Problem and Scope

**Problem.** Owners and managers of small and medium-sized businesses in Turkey keep their sales in a database
(POS, e-commerce, ERP) but cannot write SQL. Answering a question such as *"Geçen ay hangi şube daha kârlıydı?"*
means waiting for an analyst or exporting data to a spreadsheet.

**Target user.** A Turkish-speaking business owner or store manager of a multi-branch retail/food chain.

**What TurkishQL does.** It accepts a Turkish question (with or without Turkish characters), produces a read-only
SQLite query, validates and executes it safely, repairs it automatically on failure, and shows the question, the
SQL, the result table and a chart.

**Success criteria.**
- Execution accuracy (strict) on our 60-question Turkish test set higher than every baseline (measured: 66.7 % vs. 41.7 % for the best baseline).
- No write operation can ever reach the database (validator + read-only connection + authorizer).
- Median end-to-end latency below ⟨…⟩ s on the demo machine; cost per query ⟨…⟩.

**Why Turkish is hard for Text-to-SQL.** Agglutinative morphology (*şubelerimizdeki*, *kartıyla*), the dotted/dotless
i (`LOWER('İSTANBUL')` is wrong in SQLite), users typing without Turkish characters (*nilufer subesi*), Turkish
values against English schema names, and business terms (*ciro*, *kâr*, *sepet ortalaması*) that need a fixed SQL
definition.

## 2. Literature Review

At least 5 sources (R4). The list below lists well-known papers on these topics. **Open every paper and check the
authors, venue and claims before citing it.** Write 3–5 sentences per paper in your own words: what it proposes
and how it relates to TurkishQL.

| # | Reference (verify!) | Relation to TurkishQL |
|---|---|---|
| 1 | Yu et al., "Spider: A Large-Scale Human-Labeled Dataset for Complex and Cross-Domain Semantic Parsing and Text-to-SQL Task", EMNLP 2018 | Defines the cross-domain Text-to-SQL task and the execution/exact-match evaluation we adapt |
| 2 | Li et al., "Can LLM Already Serve as A Database Interface? A BIg Bench for Large-Scale Database Grounded Text-to-SQLs" (BIRD), NeurIPS 2023 Datasets & Benchmarks | Execution accuracy on realistic, dirty values and external knowledge - motivates our value linking and glossary |
| 3 | Wang et al., "RAT-SQL: Relation-Aware Schema Encoding and Linking for Text-to-SQL Parsers", ACL 2020 | Schema linking as an explicit step |
| 4 | Lei et al., "Re-examining the Role of Schema Linking in Text-to-SQL", EMNLP 2020 | Evidence that linking quality drives accuracy - motivates our linking ablation |
| 5 | Pourreza & Rafiei, "DIN-SQL: Decomposed In-Context Learning of Text-to-SQL with Self-Correction", NeurIPS 2023 | Prompt decomposition + self-correction - basis of our correction loop |
| 6 | Gao et al., "Text-to-SQL Empowered by Large Language Models: A Benchmark Evaluation" (DAIL-SQL), PVLDB 2024 | Systematic study of prompt representation and example selection - basis of our dynamic few-shot |
| 7 | Chen et al., "Teaching Large Language Models to Self-Debug", arXiv 2023 | Execution feedback for code repair |
| 8 | Rajkumar, Li & Bahdanau, "Evaluating the Text-to-SQL Capabilities of Large Language Models", arXiv 2022 | Zero-shot LLM baselines and prompt formats (our `zero_shot` baseline) |
| 9 | Talaei et al., "CHESS: Contextual Harnessing for Efficient SQL Synthesis", arXiv 2024 | Entity/value retrieval + schema pruning pipeline, close to our design |
| 10 | Hui et al., "Qwen2.5-Coder Technical Report", arXiv 2024 | The open-source model we run locally |
| ⟨11⟩ | ⟨Search Google Scholar for Turkish Text-to-SQL datasets/work and add one if you find and verify it⟩ | Turkish-specific related work |

## 3. Alternative Methods

At least 3 alternatives, at least one measured (R5). All six rows below are implemented and measured by
`python -m turkishql.evaluation.run` with the same LLM and the same safety checks.

| Approach | EX strict % | EX relaxed % | p50 latency (s) | LLM calls / q | Cost / q | Privacy | Implementation effort |
|---|---|---|---|---|---|---|---|
| Zero-shot prompting (`zero_shot`) | 26.7 | 31.7 | 2.16 | 1.0 | $0 (local) | data stays local | very low |
| Static few-shot (`few_shot`, our previous system) | 41.7 | 53.3 | 2.23 | 1.0 | $0 (local) | data stays local | low |
| Translate to English, then few-shot (`translate_en`) | 31.7 | 41.7 | 2.66 | 2.0 | $0 (local) | data stays local | low |
| **TurkishQL** (linking + glossary + dynamic few-shot + validation + correction) | **66.7** | **78.3** | 3.05 | 1.05 | $0 (local) | data stays local | medium |
| TurkishQL without linking (ablation) | 66.7 | 78.3 | 2.96 | 1.08 | $0 (local) | - | - |
| TurkishQL without correction (ablation) | 63.3 | 73.3 | 2.91 | 1.0 | $0 (local) | - | - |
| Fine-tuning a small model on Text-to-SQL data (not implemented) | - | - | - | 1 | low at inference | local | high (data + GPU) |

*Measured on 2026-11-28 with `qwen2.5-coder:7b` (Q4_K_M) via Ollama on a laptop RTX 4050 6 GB, 60 questions,
run `results/20261128-174219-qwen7b-v2`. Re-run it yourselves before submitting and use your own numbers.*

**Model choice (Section 6).** ⟨Compare the local open-source model (Ollama, qwen2.5-coder:7b, 4-bit) with at least
one commercial API if you have a key: run the evaluation twice with different `.env` settings and compare accuracy,
latency, cost and privacy. A local model keeps the business data on the machine (privacy) and costs nothing per
query; a commercial API is usually more accurate and faster but sends the schema and values to a third party.⟩

**Justification.** ⟨Write after the measurement: which approach wins, by how much, at what latency/cost.⟩

## 4. Technical Architecture

Insert `docs/assets/architecture.png` (generated from the mermaid block in `docs/ARCHITECTURE.md` by
`python scripts/export_docs.py`; re-run it if you change the diagram). Describe each component (table in `docs/ARCHITECTURE.md`). The diagram matches the code: every box is a file
in `turkishql/`.

## 5. Implementation and Results

**Data.** Synthetic database of a fictional coffee & bakery chain generated with a fixed seed (`turkishql/seed.py`):
8 branches, 6 categories, 35 products, 600 customers, 36 employees, 22,541 orders, 49,197 order lines (2025-01-01 →
2026-11-30), with price increases, seasonality, discounts, cancellations and returns. No personal data.

**Test set.** 60 Turkish questions with gold SQL (`data/test_set.jsonl`): 15 easy, 27 medium, 18 hard; categories:
simple, filter, aggregation, join, group by, glossary terms, relative dates, time series, superlatives, nested
queries, comparisons, value linking, no Turkish characters, typos. Gold queries were executed and checked by ⟨who⟩.
The few-shot bank (24 examples) is disjoint from the test set (checked by a unit test).

**Metrics.** Execution accuracy (strict: same result multiset; row order only when the gold query orders; relaxed:
extra columns allowed), executable rate, number of repairs, p50/p95 latency, LLM calls, tokens, cost.

**Results.** Full tables: `results/20261128-174219-qwen7b-v2.md` (overall, by difficulty, by category, failures).

| Method | Easy (n=15) | Medium (n=27) | Hard (n=18) | Overall EX strict |
|---|---|---|---|---|
| TurkishQL | 80.0 | 81.5 | 33.3 | 66.7 |
| TurkishQL − correction | 80.0 | 74.1 | 33.3 | 63.3 |
| TurkishQL − linking | 86.7 | 77.8 | 33.3 | 66.7 |
| few_shot | 73.3 | 44.4 | 11.1 | 41.7 |
| translate_en | 60.0 | 37.0 | 0.0 | 31.7 |
| zero_shot | 60.0 | 22.2 | 5.6 | 26.7 |

Observations (to be rewritten by the team):
- TurkishQL is +25.0 points above the static few-shot design of our previous system and +40.0 above zero-shot;
  the gap is largest on hard questions (33.3 vs 11.1 / 5.6).
- Translating the question to English first *hurts* (−10 points vs. few-shot): translation corrupts Turkish
  values ("Nilüfer", "Kredi Kartı") that must appear literally in the SQL.
- The correction loop adds +3.4 points; it mainly works together with value validation, whose error message lists
  the real values (q31: hallucinated `'Eskişehir Şubesi'` → corrected).
- Schema linking does not change overall accuracy on this small 7-table schema, but it cuts the prompt from 1,952 to
  1,380 input tokens per question (−29 %), which matters for cost with a paid API and for larger schemas.
- About 7 of the 20 remaining strict errors are scoring artifacts, not wrong answers: extra columns (covered by EX
  relaxed), labels such as `'Q1'` vs `1` or `'60 üstü'` vs `'60+'`, first and last name concatenated.
- **Methodology note (must stay in the report):** value validation was added after inspecting the failures of a
  first run on the same test set (run `20261128-172013-qwen7b-full`: TurkishQL 65.0 %). The improvement is
  therefore measured on data that influenced the design; a held-out set would give an unbiased estimate.

**Implementation details.** Python 3.11, Streamlit, sqlglot, SQLite, OpenAI-compatible client; temperature 0; max
2 repairs; 5 s query timeout; 1000-row limit; 28 offline unit tests (`pytest`).

## 6. Gain and Value

Express in numbers and show the calculation (R7). `python -m turkishql.evaluation.gain --price-in <USD/1M> --price-out <USD/1M>`
writes `results/<run>.gain.md` with every calculation below filled in from your run. For the manual-time row, a
team member answers the 10 questions in `data/manual_timing.csv` by hand (DB Browser for SQLite or a spreadsheet),
times each one and fills in `manual_seconds`, `manual_method`, `measured_by`; then run the command again. Cite the
provider's price page (with the date you read it) for the API prices.

Suggested measurements:

| Figure | How to measure | Value |
|---|---|---|
| Time to answer a question | Time ⟨N⟩ questions answered manually by a team member (spreadsheet export + pivot, or writing SQL) vs. with TurkishQL (`latency_ms` in results) | ⟨… min → … s⟩ |
| Accuracy gain over the previous system | EX(TurkishQL) − EX(few_shot) on the same 60 questions | +25.0 pp (66.7 − 41.7) |
| Answer time per question | p50 / p95 of `latency_ms` (local 7B model) | 3.0 s / 9.2 s |
| Cost per query | tokens × provider price (`cost_usd` in results); 0 USD with the local model; with an API: 1,380 input + 75 output tokens × price | $0 local; ⟨API price⟩ |
| Monthly cost for a store owner asking 20 questions/day | 20 × 30 × cost per query | ⟨…⟩ |
| Unsafe queries reaching the DB | write attempts blocked by validator + authorizer (unit tests) | 0 |

## 7. Limitations and Future Work

- Synthetic data and a single schema; accuracy on real, messier databases is likely lower.
- Lexical linking can link a value to the wrong column (e.g. "Bursa" is both a branch city and a customer city);
  the LLM must choose.
- The correction loop can "repair" a correct empty result into a wrong one.
- Relative dates rely on a fixed reference date.
- **Failure example 1 (q53, "Her şubede en çok satılan ürün hangisi?").** The model grouped by branch and product
  but kept `ORDER BY ... LIMIT 1`, returning one row for the whole chain instead of one per branch (gold uses
  `RANK() OVER (PARTITION BY branch_id ...)`). Per-group top-k is beyond what the 7B model does reliably.
- **Failure example 2 (live demo, "Kadıköy ve Beşiktaş şubelerinin 2026 aylık cirosu").** The model read "aylık"
  as "this month" and returned November 2026 only, instead of a month-by-month series.
- Other failures: "same period of the year" ignored (q54), zero rows not produced without a LEFT JOIN (q56),
  "average items per order" computed as average quantity (q36).
- Future work: embedding-based example retrieval, multi-turn follow-up questions, fine-tuning a small model on
  Turkish Text-to-SQL pairs, support for PostgreSQL/MySQL.

## 8. Team and Roles

Must match the shared Excel (R9). Every member owns at least one technical component.

| Member | Student ID | Role | Technical component owned | Report section(s) | Presentation / video part |
|---|---|---|---|---|---|
| Ata Sesli | ⟨ID⟩ | Team Leader / Project Manager | Pipeline & correction loop (pipeline.py), integration | Title page, 1 Problem and Scope, 8 Team and Roles | Slides 1-2, 9 · video 0:00-0:15 |
| Berke Durdu | ⟨ID⟩ | Backend Developer | SQL validation & read-only sandbox (validator.py, db.py, api.py) | 4 Technical Architecture | Slide 5 · video 0:30-0:50 |
| Akif Kul | ⟨ID⟩ | Data Engineer | Synthetic database, schema catalog, test set (seed.py, catalog.py, data/) | 5 Implementation (data, test set) | Slide 10 · AI usage |
| Gabriel Kesler | ⟨ID⟩ | Model / Retrieval Engineer | Schema/value linking & few-shot retrieval (linking.py, textutil.py, prompts.py) | 3 Alternative Methods | Slide 4 |
| Mert Can Karataş | ⟨ID⟩ | DevOps / Deployment | Model serving & deployment (llm.py, config, Ollama, Docker), cost study (gain.py) | 6 Gain and Value | Slide 8 · video 1:40-2:00 |
| Mahmut Örnek | ⟨ID⟩ | Evaluation & Testing | Evaluation harness, baselines, unit tests (evaluation/, tests/) | 5 Results, 7 Limitations | Slide 7 |
| Büşra Ceylan | ⟨ID⟩ | Frontend / UI Developer | Streamlit UI & charts (app.py, charts.py) | 4 UI part + demo screenshots | Slide 6 live demo · video 0:50-1:40 (recording) |
| Aleyna Öner | ⟨ID⟩ | Research & Literature | Few-shot example bank & business glossary (data/examples.jsonl, GLOSSARY), diagram/slide export | 2 Literature Review, 9 References and AI Usage | Slide 3 · video 0:15-0:30 |

## 9. References and AI Usage Statement

**References.** ⟨Final, verified list in one citation style.⟩

**AI Usage Statement (R10).** One row per use. Complete and correct it; add every other AI use of the team.

| Tool | What it was used for | Part of the project | Team member(s) | How the output was checked |
|---|---|---|---|---|
| Claude (Claude Code) | Reviewed the previous project's backend and listed its defects | Whole repository | ⟨…⟩ | ⟨…⟩ |
| Claude (Claude Code) | Generated the first version of the TurkishQL code: linking, validator, sandbox, pipeline, baselines, evaluation runner, Streamlit UI, unit tests | `turkishql/`, `app.py`, `tests/` | ⟨…⟩ | ⟨e.g. read line by line; 28 unit tests; manual demo questions⟩ |
| Claude (Claude Code) | Drafted the synthetic data generator, the 60-question test set with gold SQL and the 24 few-shot examples | `turkishql/seed.py`, `data/` | ⟨…⟩ | ⟨every gold query executed and its result checked by hand⟩ |
| Claude (Claude Code) | Drafted README, architecture description and this report skeleton, suggested candidate papers | `README.md`, `docs/` | ⟨…⟩ | ⟨every paper opened on Google Scholar/arXiv; text rewritten by the team⟩ |
| Claude (Claude Code) | Ran the first two evaluation runs on the team laptop (Ollama, qwen2.5-coder:7b), analysed the failures, added value validation, drafted the results and failure-example text | `results/`, `turkishql/validator.py`, report sections 3, 5, 6, 7 | ⟨…⟩ | ⟨team re-ran the evaluation and used its own numbers; failures checked by hand⟩ |
| Claude (Claude Code) | Wrote the gain/value calculator, the manual-timing template, the diagram/slide export script and the first version of the 10 slides | `turkishql/evaluation/gain.py`, `scripts/export_docs.py`, `docs/slides/`, `docs/assets/` | ⟨…⟩ | ⟨slides re-generated from the team's own run; every slide read and edited by the team⟩ |
| ⟨tool the teammate used to check the repo against the brief⟩ | Compared the repository with the assignment brief and listed the remaining work | whole repository | ⟨…⟩ | ⟨items checked against the brief by the team⟩ |
| `qwen2.5-coder:7b` via Ollama | Runtime component of the product: generates SQL, corrections, summaries | `turkishql/llm.py` | - | Measured by execution accuracy on the 60-question test set |
| ⟨…⟩ | ⟨…⟩ | ⟨…⟩ | ⟨…⟩ | ⟨…⟩ |
