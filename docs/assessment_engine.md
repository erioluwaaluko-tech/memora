# Assessment Engine (RESPOND / EVALUATE)

## What this is

The Assessment Engine implements RESPOND + EVALUATE: given a learner's
answer to a CHALLENGE question, decide whether it demonstrates recall
(SAME), application (APPLIED), or transfer (NOVEL) — and expose *why*,
not just a pass/fail bit.

**This is a heuristic, deterministic MVP — not a validated model of human
understanding.** Every number is a lexical/structural signal, not a
measurement of what the learner actually knows. See "The core limitation"
below for exactly where this breaks down, backed by real numbers.

## The central design constraint

Comparing a learner's answer against the whole `correct_answer` string
as one blended score would systematically over-reward simply naming the
concept — `correct_answer` opens by naming it, and a rare word carries
disproportionate weight in lexical similarity. **This engine never does
that.** `concept_understanding` is always computed against the `Concept`
row's own name/definition, fetched independently — never from
`correct_answer` text.

## Signals, kept separate by design

| Field | Populated for | What it checks |
|---|---|---|
| `concept_understanding_score` | SAME, APPLIED, NOVEL | Concept name mentioned **OR** lexical similarity to its definition (+ graph-neighbor enrichment for APPLIED/NOVEL) |
| `topic_engagement_score` | APPLIED only | Topic name mentioned **OR** lexical similarity to the topic's definition |
| `transfer_level` | NOVEL only | `concept_understanding_score`, gated (not scaled) by a minimum word count |

**Never AND, always OR:** naming the concept is sufficient evidence on its
own; a similar-enough paraphrase with zero name mention is *equally*
sufficient. Never keyword-matching alone, never a hard requirement to use
the exact name.

Fields not applicable to a given `context_distance` are `None`, not `0.0`
— "not applicable" is never confused with "scored zero."

## Graph-neighbor enrichment

`concept_understanding`'s reference text is the concept's own definition
**plus** the definitions of concepts directly connected to it in the
knowledge graph (both directions), **excluding the current topic** (which
is scored as its own independent signal — including it here would blur
the two signals back together).

**Why this is legitimate:** it uses only structural graph data Phase 3
already computed (`app.services.knowledge_graph.build_graph`, called
unmodified) and `Concept` rows already loaded. No invented per-domain
vocabulary, no hardcoded synonyms, no new data source — it's a structural
fact about the curriculum ("these concepts are related") used as weak
supporting evidence.

**Why it helps:** a correct application answer often uses vocabulary
closer to a *neighboring* concept's definition than to the target
concept's own formal one. Example: for Subnetting under Firewall
Configuration, Network Segmentation ("splitting a network into distinct
zones... traffic... controlled between them") is a direct graph neighbor,
and its vocabulary overlaps much better with a natural "isolate traffic
between departments" answer than Subnetting's own formal definition does.

**Why it does not solve the general problem** — see below.

## The core limitation, with real numbers

This system can assess **lexical and structural evidence** of
understanding. It **cannot reliably recognize a genuinely correct answer
that shares zero vocabulary or substrings** with the concept's definition
and its graph neighbors.

This was investigated thoroughly, not assumed. The benchmark sentence:

> Concept: Subnetting. Question: *"A company needs to isolate traffic
> between several departments while keeping its network manageable. How
> would you approach this?"*
> Answer: *"I would allocate different address ranges to each department
> so their traffic can be separated and managed independently."*

This is a textbook-correct application. It **fails** under this engine.
Concrete evidence:

| Method | This sentence vs. concept definition | A genuinely wrong answer (ad-hoc IP allowlisting) |
|---|---|---|
| TF-IDF, concept definition alone | 0.0165 | 0.0318 (**higher than the correct answer**) |
| TF-IDF, + graph-neighbor enrichment | 0.0536 | 0.0576 (**still higher**) |
| Real word vectors (spaCy `en_core_web_md`, average pooling) | 0.650 | 0.741 (**still higher**) |
| Real word vectors, best-word-alignment pooling | 0.587 | 0.541 (fixed for *this pair*) |

The last row looked promising until tested against a broader set: **the
same alignment method's score ranges for correct paraphrases (0.516–0.602)
and wrong answers (0.513–0.565) overlap substantially** — no threshold
separates them reliably. This is a well-documented weakness of averaged
or aligned word vectors at sentence level (the entire reason sentence
encoders like sentence-transformers exist as a separate technique), not a
tuning failure specific to this project.

**`sentence-transformers` was not used** because it requires downloading
model weights from `huggingface.co`, which returns HTTP 403 from this
environment (verified directly). A workaround — `spacy`'s `en_core_web_md`,
which ships real word vectors and installs via a GitHub release URL — was
found and tested (see table above) specifically to check whether the
constraint was unique to TF-IDF. It was not: the same failure mode
persisted with real embeddings, just relocated to a different pooling
method's edge cases.

**This benchmark sentence is kept permanently in the test suite**
(`test_known_limitation_zero_overlap_paraphrase`) as a documented,
intentionally-failing test — not silently dropped, not swapped for an
easier example, not hidden by a passing threshold chosen after the fact.

## A second documented limitation: the broader benchmark

Testing a wider set of correct/wrong answer pairs (not just the one
sentence above) surfaced a **known false positive**: an answer describing
VPN encryption (unrelated to subnetting, but genuinely about network
security) scores `concept_understanding ≈ 0.08` — *higher* than the
lowest-scoring genuinely-correct paraphrase (`≈ 0.06`). No single
threshold value can separate both correctly at once. This is asserted as
true, current behavior in `test_broader_benchmark_wrong_answers_including_one_documented_false_positive`,
not hidden.

Overall broader-benchmark separation: **3/3 correct paraphrases pass, 2/3
wrong answers correctly fail, 1/3 wrong answers is a known false
positive** — a real, disclosed number, not a rounded-up claim.

## What the engine *does* get right

The four required acceptance cases, and the structural distinctions that
matter for Phase 7:

1. **Names the concept, doesn't apply it** → `concept_understanding=1.0`,
   `topic_engagement<0.06` → `APPLICATION_FAILURE`, reasoning explicitly
   says "application gap, not a recall failure."
2. **Applies correctly without naming it** (a paraphrase *with* some
   shared vocabulary — see limitation above for the zero-overlap case) →
   both signals pass via similarity alone → `APPLICATION_SUCCESS`.
3. **Genuinely correct, named** → both signals near 1.0 →
   `APPLICATION_SUCCESS`.
4. **Plausible but wrong** → `topic_engagement=1.0` (genuinely about
   firewalls), `concept_understanding<0.06` (not actually subnetting) →
   fails for a *visibly different, correctly identified* reason than
   case 1.

**Bug found and fixed during this phase:** an earlier draft had no
minimum-length gate on APPLIED, so `"Subnetting. Firewall
Configuration."` (naming both terms, explaining neither) incorrectly
passed both signals trivially. Fixed with the same word-count gate NOVEL
already had — a gate, never a positive score contributor
(`test_bare_name_drop_of_both_terms_fails_substance_gate`).

## Swappability

Every signal is computed by its own small, independently named function
(`_estimate_concept_understanding`, `_estimate_topic_engagement`,
`_estimate_transfer_level`). Graph-neighbor enrichment is passed in as
plain `list[str]` data, not a graph object — a future implementation
(real sentence embeddings, or an LLM-as-judge using the Phase 5 Anthropic
provider infrastructure that already exists) can replace any one
function's body without touching `assess()`, the other signals, or the
`AssessmentResult` schema.

**Explicitly deferred, not forgotten:** an LLM-as-judge would very likely
handle the zero-overlap case well. This is a deliberate scope decision
for a later phase — not an oversight, and not something quietly worked
around in this MVP.

## needs_intervention

`True` whenever `outcome` is any `*_FAILURE` value. This is the
single, unambiguous signal Phase 7 (Intervention, not yet built) is
expected to key off — with the separated scores telling it *what kind* of
gap to address (concept vs. application vs. transfer).
