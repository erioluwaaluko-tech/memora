# Memora — Backend

An AI learning system built around the **Memora Learning Loop**:

```
SCAN → SURFACE → CHALLENGE → RESPOND → EVALUATE → [INTERVENE|REINFORCE] → UPDATE
```

The Loop is the product. Every backend component exists because it enables,
improves, or measures one of these stages. See `docs/` for design writeups
of individual components as they're built.

## Status

| Phase | What | Status |
|---|---|---|
| 1 | Scaffolding, DB schema, generic seed-graph loader | Done |
| 1.5 | Two seed files (networking demo + biology portability check) | Done |
| 2 | Learner State + Knowledge Health (`SCAN` input) | Done |
| 3 | Recall Engine (`SCAN`) | Done |
| 4 | Why Now explainability (`SURFACE`) | Done |
| 5 | Context Generator (`CHALLENGE`) | Done |
| 6 | Assessment + Transfer Analysis (`RESPOND`/`EVALUATE`) | Done |
| 7 | Intervention Engine (`INTERVENE`/`REINFORCE`) | Not started |
| 8 | State/graph write-back (`UPDATE`) | Not started |
| 9 | API integration, portability test, demo hardening | Not started |
| 10 | (optional) Content ingestion + AI extraction | Deferred, does not gate MVP |

**Note on scaffolding:** the DB schema (Phase 1) also includes an
`interventions` table, and `app/schemas/` includes `transfer.py`. These
exist as table/schema definitions only; no service, repository logic, or
API endpoint reads or writes them yet. They are not functional until
Phase 7 is built. (`questions`, `why_now_explanations`, and `assessments`,
listed here as unused in earlier phases, are now active as of Phase 5,
Phase 4, and Phase 6 respectively.)

## API surface so far

```
POST /seed/demo-graph?seed_name=...     Load a seed graph (Setup)
GET  /seed/status                       What's currently loaded

GET  /learner/{id}/health               Knowledge Health summary, all concepts
GET  /learner/{id}/health/{concept_id}  Knowledge Health detail, full factor breakdown
GET  /health-model                      Knowledge Health methodology + limitations

POST /session/{id}/scan                 Run SCAN for a session's current topic
GET  /session/{id}/explain/{concept_id} Why Now: full reasoning for a surfaced concept
POST /session/{id}/challenge/{concept_id}?context_distance=APPLIED  Generate a contextual question
GET  /recall-model                      Recall Engine methodology + limitations

POST /session/{id}/respond/{question_id}  Submit an answer, get assessed (RESPOND + EVALUATE)
GET  /assessment-model                  Assessment methodology + limitations (see the
                                         known lexical-similarity limitation, disclosed
                                         prominently — this is not a minor caveat)
```

## Running it

```bash
pip install -r requirements.txt --break-system-packages   # or use a venv
cp .env.example .env                                       # fill in as needed
uvicorn app.main:app --reload
```

Load the demo graph:

```bash
curl -X POST "http://127.0.0.1:8000/seed/demo-graph?seed_name=networking"
```

Or via the CLI, without the API:

```bash
python scripts/seed_demo.py --seed networking
```

Available seeds live in `data/seeds/`: `networking` (primary demo domain)
and `biology_portability` (an unrelated domain used only to prove the
architecture doesn't hard-code cybersecurity assumptions — see
"Domain generality" below).

## Tests

```bash
python -m pytest tests/ -v
```

## Key architectural decisions

- **The Loop is canonical.** Content → concept extraction → relationship
  mapping is a one-time, offline "Setup" concern that produces a graph. The
  Loop doesn't care how the graph got there. For the MVP, Setup is just a
  hand-authored, schema-validated JSON file — no AI extraction pipeline is
  required for the Loop to work.
- **Domain generality is enforced structurally, not just claimed.** Concept
  and relationship schemas have no domain-specific fields, and the seed
  loader, Recall Engine, and Assessment Engine never branch on domain
  anywhere. This is verified by `tests/unit/test_seed_loader.py` and
  `tests/unit/test_recall_engine.py`, which each load/score two unrelated
  domains (cybersecurity/networking and cell biology) through the *exact
  same* code path. This constraint continues to apply to Intervention
  once it's built (Phase 7).
- **Knowledge Health is a heuristic, not a measurement.** See
  `docs/knowledge_health_model.md` for the full writeup, including
  explicit limitations, and `GET /health-model` for the same information
  as a live API response.
- **One shared definition of "at risk."** `app/services/decay.py`'s
  `compute_forgetting_risk()` is the single source of truth for forgetting
  risk. The Recall Engine (Phase 3) calls it directly with the same
  inputs Knowledge Health uses — it does not define a competing notion of
  risk. See `docs/recall_engine.md`.
- **Graph relevance filters before scoring.** The Recall Engine never
  computes a priority score for a concept with no path to the current
  topic — it's excluded outright (`NOT_GRAPH_RELEVANT`), not scored low.
- **Every recall decision is fully inspectable.** `POST /session/{id}/scan`
  returns every concept in the graph, tagged with exactly one reason code
  (`SURFACED`, `BELOW_THRESHOLD`, `IS_CURRENT_TOPIC`,
  `NOT_GRAPH_RELEVANT`, or `NO_RECALL_HISTORY`), plus the full weighted
  factor breakdown for anything actually scored — nothing is dropped
  silently, and this is what powers the "Why Now?" explanation with no
  recomputation needed.
- **AI is deliberately scoped, and isolated behind one interface.** As of
  Phase 5, `app/ai/provider.py` defines an `AIProvider` interface (the
  only file allowed to import the `anthropic` SDK) plus a generic
  schema-validate-retry-fallback wrapper (`app/ai/validators.py`), used by
  the Context Generator. `get_default_provider()` returns `None` —
  forcing the deterministic template fallback — whenever `DEMO_MODE=true`
  (the default) or no API key is configured, which is why every question
  generated in this repo's default setup and test suite is
  `generation_method: "template_fallback"`. Recall Priority, Knowledge
  Health, and Assessment all remain fully deterministic — no AI judge is
  used anywhere in Phase 6 (a deliberate, disclosed scope decision, not
  an oversight — see below).
- **Assessment is deterministic lexical similarity, with an honestly
  documented ceiling.** `app/services/similarity.py` uses TF-IDF (word +
  character n-grams) rather than dense embeddings, because
  `sentence-transformers` requires downloading model weights from
  `huggingface.co`, which is unreachable from this environment (verified
  directly — see `docs/assessment_engine.md`). This was investigated
  thoroughly, including testing real word-vectors as a control (found a
  way to obtain them without a HuggingFace download) — the same
  fundamental limitation persisted. **The engine cannot reliably
  recognize a genuinely correct answer sharing zero vocabulary with the
  concept's definition**, and this is kept as a permanent, intentionally
  failing benchmark test
  (`test_known_limitation_zero_overlap_paraphrase`), not hidden or
  quietly worked around. `GET /assessment-model` surfaces this
  prominently, and `docs/assessment_engine.md` has the full investigation
  with real numbers.

## Project structure

```
app/
├── main.py              FastAPI app entrypoint
├── core/                config, logging, shared enums
├── models/               SQLAlchemy ORM (one file per table)
├── schemas/              Pydantic API/domain contracts
├── db/
│   ├── database.py       engine/session setup
│   └── repositories/     data access functions
├── services/             pure business logic (no DB, no framework coupling)
├── ai/                    AI provider interface (Phase 5+)
└── api/routes/           FastAPI routers

data/seeds/               seed graph JSON files
scripts/                   CLI convenience tools
docs/                      design writeups for individual components
tests/
├── unit/                  pure-function and repository-level tests
└── integration/           full-stack tests via FastAPI's TestClient
```
