# TurkishQL - Technical Architecture

## Diagram

```mermaid
flowchart TD
    subgraph Client["User side (browser)"]
        U([User - business owner / analyst]) -->|Turkish question| UI[Streamlit UI<br/>app.py]
    end
    UI --> P[Pipeline<br/>turkishql/pipeline.py]

    subgraph Local["Runs locally (laptop or Docker container)"]
        P --> L[1 - Schema linking<br/>linking.py + catalog.py<br/>synonyms · value linking · glossary · FK join paths]
        L -->|reads distinct values| DB[(SQLite demo DB<br/>data/turkishql.db)]
        L --> E[2 - Dynamic few-shot selection<br/>prompts.py + data/examples.jsonl]
        E --> PR[3 - Prompt builder<br/>pruned schema · glossary · value hints · date hints]
        PR --> G{{4 - SQL generation<br/>LLM}}
        G --> V[5 - Static validation<br/>validator.py - sqlglot AST]
        V -->|valid| X[6 - Sandboxed execution<br/>db.py - read-only, authorizer, timeout, row limit]
        X --> DB
        V -->|error message| C[7 - Automatic correction<br/>error / empty result fed back]
        X -->|SQLite error / 0 rows| C
        C --> G
        X -->|rows| CH[8 - Chart selection<br/>charts.py - rule based]
        CH --> S{{9 - Optional answer summary<br/>LLM}}
    end

    G -.->|OpenAI-compatible HTTP| M[(LLM endpoint<br/>default: Ollama on localhost<br/>qwen2.5-coder:7b)]
    S -.-> M
    S --> UI
    UI -->|question, SQL, result table, chart, trace| U
    RES -.->|Evaluation tab| UI

    subgraph Offline["Offline evaluation"]
        T[data/test_set.jsonl<br/>60 questions + gold SQL] --> R[evaluation/run.py]
        R --> P
        R --> RES[(results/*.json, *.md)]
    end
```

## Components

| # | Component | File | What it does | Runs on |
|---|---|---|---|---|
| 1 | Schema catalog | `catalog.py` | Tables, columns, Turkish descriptions and synonyms, FKs, business glossary (ciro, kâr, sepet ortalaması ...) | local |
| 2 | Schema linking | `linking.py`, `textutil.py` | Turkish-aware matching (I/ı, İ/i, diacritic folding, suffix-tolerant prefix match), value linking with fuzzy matching for typos, glossary linking, greedy Steiner-tree closure over the FK graph to keep JOIN paths | local, no model |
| 3 | Few-shot retrieval | `prompts.py` | Picks the k=4 most similar examples from a 24-example bank (stem overlap + table overlap) | local, no model |
| 4 | SQL generation | `llm.py` | One chat call to the configured LLM, temperature 0 | LLM endpoint |
| 5 | Validation | `validator.py` | sqlglot parse; single read-only query; no write/DDL/PRAGMA/ATTACH nodes; table whitelist; forbids `date('now')` | local |
| 6 | Execution sandbox | `db.py` | `mode=ro` URI, `PRAGMA query_only`, SQLite authorizer that only allows SELECT/READ/FUNCTION, 5 s timeout, 1000-row limit | local |
| 7 | Correction loop | `pipeline.py` | Up to 2 repairs with the validator/SQLite error message, plus one retry on empty results | LLM endpoint |
| 8 | Chart selection | `charts.py` | metric / line (time series) / bar (categories) chosen from column types | local |
| 9 | Answer summary | `prompts.py` | Optional 1-3 sentence Turkish summary of the result table | LLM endpoint |
| 10 | UI | `app.py` | Streamlit: ask, compare methods side by side, evaluation dashboard, schema browser | local |
| 11 | API (optional) | `api.py` | FastAPI `/query`, `/schema`, `/methods` | local |
| 12 | Evaluation | `evaluation/` | Execution accuracy (strict/relaxed), latency p50/p95, tokens, cost | local + LLM |

## Models

| Model | Provider | Precision | Where it runs | Used for |
|---|---|---|---|---|
| `qwen2.5-coder:7b` (default) | open-source (Alibaba Qwen), served by Ollama | 4-bit quantized GGUF (Ollama default tag) | local GPU/CPU | SQL generation, correction, summary, translation (baseline) |
| any OpenAI-compatible model | commercial API (optional) | provider-managed | provider cloud | same roles, set in `.env` |

No embedding model is needed: linking and example retrieval are lexical and run without a GPU.

## Data flow for one question

1. The question arrives from the Streamlit form.
2. Linking selects the relevant tables, exact DB values and glossary definitions (shown in the "Pipeline adımları" panel).
3. The prompt contains only the linked tables' DDL with Turkish comments, glossary rules, value hints, the
   reference date ranges ("geçen ay" = 2026-10-01 .. 2026-10-31) and 4 similar examples.
4. The LLM returns SQL; it is validated and executed read-only.
5. On a validation error, an SQLite error or an empty result, the error is sent back to the LLM in the same
   conversation (max 2 repairs).
6. The result table, a chart and the optional summary are shown with timings, tokens and cost.
