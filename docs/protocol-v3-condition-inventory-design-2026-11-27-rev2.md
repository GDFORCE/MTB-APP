# Protocol Condition Inventory — design, revision 2 (hybrid semantic division)

> **Superseded (revision 2).** Kept for history. The current design is
> [protocol-v3-condition-inventory-design-2026-11-27.md](protocol-v3-condition-inventory-design-2026-11-27.md)
> (revision 3, simplified), written after the
> [simplification request](protocol-v3-condition-inventory-simplification-request-2026-11-27.md).


27 November 2026. Responds to the [requirement](protocol-v3-condition-inventory-requirement-2026-11-27.md) and its
[revision request](protocol-v3-condition-inventory-revision-request-2026-11-27.md).
[Revision 1](protocol-v3-condition-inventory-design-2026-11-27-rev1.md), which divided the protocol by its physical
structure only, is superseded and kept for history.

**Status: for approval. Nothing is built and no paid AI call has been made.** The stage ends at a verified Protocol
Condition Inventory.

## 0. What changed from revision 1, and the scope

**Changes:**
- **Division by meaning.** The protocol is divided by clinical meaning (Layer 2, made by the model) on top of a
  lossless block store (Layer 1). Physical structure is kept only for addressing and as a fallback.
- **Units need not be continuous pages.** A processing unit can pull focus and context from anywhere in the
  protocol. Division decides what the model focuses on, never what it may read.
- **Every block is accounted for.** Each block has one primary owner and must be cited or explicitly declared
  condition-free by its owner. An independent second look reviews every block declared condition-free.
- **Retrieval includes embeddings.** Embeddings are one retrieval signal, measured by ablation rather than ruled
  out.
- **The map is refined during extraction**, with a change log, and affected units are re-run.
- **Approaches compared.** A, B, C and a fourth variant D, with a controlled 2×2 benchmark on NCT01852942.
- **Removed:** revision 1's informational event checklist (requirement scope, section 9).

**In scope:**
- dynamic division;
- semantic understanding;
- cross-section context;
- retrieval;
- independent condition identification;
- consolidation;
- programmatic quotation verification.

**Out of scope:**
- executable rule generation;
- mandatory event checklists;
- patient inputs;
- rule tests;
- patient scenarios;
- engine changes.

## 1. Starting point

- **Step 1** (`protocol_v3/parse.py`, rebuilt today) keeps every PDF page exactly, as page records with separate,
  labelled parts: PDF text, LlamaParse tables, diagram readings, picture text and scanned-page text.
- **The current step 2** sends the whole protocol in each of four calls and writes all rules in one reply.
  NCT01852942's live run produced 21 rules in about 7,700 output tokens; the audit traced 57 situations.
- **Measured on the local PDFs:**
  - PDF bookmarks are unreliable (Syneos points several to page 1);
  - cross-references are dense (ARENA's text cites "Section" 194 times and "Table" 165 times);
  - Syneos has about 590 content blocks and ARENA about 1,320 (LlamaParse content items without headers and
    footers; PyMuPDF splits them finer, into 1,351 and 3,789 text blocks);
  - NCT01852942 is estimated at about 400 blocks.
- Revision 1, section 1, has the full review of the current code.

## 2. Architecture overview

```
pages.json (step 1, exact page records)
   │
   ▼
LAYER 1  Block store (program) ─────────────── every character in exactly one block; stable ids; groups; references
   │
   ▼
LAYER 2  Semantic map (model, references block ids only)
   M1 Protocol understanding: global context + topic catalogue + pathways + cross-topic relations (1 call, full text)
   M2 Block assignment: every block → primary topic, other topics, role (regional calls, exhaustive, checked)
   │
   ▼
LAYER 3  Contextual units (program): focus blocks (by topic) + context blocks (from anywhere), budgets, logs
   │
   ▼
EXTRACTION (model, per unit) ── needs → RETRIEVAL (program, 7 signals, fused) ── rounds ── full-text fallback
   │        └── map feedback → MAP REVISION → affected units re-run (logged)
   ▼
SECOND LOOK (model, independent): blocks declared condition-free
   │
   ▼
RECONCILIATION: program graph → model per cluster + per pathway → inventory with links, conflicts, history
   │
   ▼
REPORTS: inventory, quotations, duplicates/conflicts, unresolved, coverage, map revisions, cost
```

## 3. Layer 1 — the block store, and how every block stays accounted for (items 4 and 8)

**Blocks (program).** Each page record part is cut into blocks:
- heading;
- paragraph;
- list item;
- table (whole, with cells addressable as rows and columns);
- table caption;
- footnote;
- diagram reading;
- picture text;
- page-image text.

Boundaries come from the PDF layout (PyMuPDF blocks, merged line by line) and LlamaParse items, aligned to the
exact page text.

**Each block carries:**
- a **stable id** from page, part and order (`p025.b03`, `p049.t1`, `p033.d1`), plus a content hash, so the same
  PDF always gives the same ids;
- page, part and character range in the page record;
- section path (from the structural outline), printed page number, and LlamaParse region when known.

**The partition is proved by the program.** The blocks of each page part, joined, reproduce that part's text
exactly. A gap or overlap stops the run. This is the guarantee that nothing is omitted, modified or lost.

**Groups that must stay together** are links between blocks, never edits to them:
- a table with its caption, headings, footnotes and continuation on the next page;
- a paragraph continued onto the next page;
- a lead-in and its list;
- a diagram with its caption and notes.

Blocks stay per page, so every quotation remains page-local. A group spanning pages simply holds blocks from
both pages.

**Structural outline and explicit references.** These are revision 1's mechanisms, now attached to blocks:
- **Headings** come from four signals (heading form in the PDF text, LlamaParse headings, bookmarks confirmed on
  their page, the printed contents page). The outline is used for addressing ("Section 6.4"), for the fallback
  owner of a block, and for reporting. It no longer decides units.
- **Explicit references** (`Section 6.4`, `Table 3`, `Appendix 2`, `Figure 1`, "Schedule of Activities") are
  resolved to block ids, following referenced blocks' own references to a configurable depth with a cycle
  guard. An unresolvable reference is recorded.

**The complete protocol stays accessible (item 8).**
- All model inputs are built from `pages.json` blocks. Summaries (global context, topic descriptions) are never
  used as evidence: every quotation must lie in a block's original text.
- Any unit can retrieve any block (section 7).
- A unit still unresolved after retrieval is re-run with the full protocol text (the full-text fallback).
- Division never removes access.

**Accounting (program, end of run).** Every block must have:
- **a primary owner unit**, which is exactly one;
- **an outcome from that owner:** cited as evidence by at least one condition, or declared "no condition" with
  a reason;
- **a second-look result** if declared "no condition" (section 8).

The coverage report lists every block with its owner, outcome and every unit that saw it as context. A block
without these is a failed run, not a footnote in a report.

## 4. Layer 2 — how the model understands the protocol's clinical structure (item 1)

**Input:** the whole protocol as block-annotated text. Every block is preceded by its id marker
(`[[p025.b03]]`) and keeps its original text and source-part label. Ids add about 8 tokens per block (about 3k
for NCT01852942, 11k for ARENA). The model refers to blocks by id and never rewrites them; the program rejects
any unknown id.

**M1 Protocol understanding (one call, full text).** This merges revision 1's Global Context request with the
semantic map. It is the one place where reading everything at once is genuinely necessary, and it asks for no
conditions. It returns:

- **Global context:**
  - identification and version, design, arms and cohorts, treatment groups, periods, substudies;
  - visits;
  - conventions;
  - definitions and abbreviations, each with the block that defines it;
  - an **entity index** (drugs, arms, cohorts, visits, assessments, defined events, criteria lists → defining
    and using blocks).
- **Topic catalogue:**
  - clinical topics such as "treatment interruption for liver toxicity", "pregnancy", "screening validity",
    each with a description, anchor blocks (where it is stated) and key supporting blocks (thresholds,
    definitions, tables, exceptions);
  - populations;
  - the sections it spans;
  - sections holding several topics flagged.
- **Pathways:** ordered chains of topics with branch points, for example toxicity → interrupt → monitor →
  resume or discontinue → report.
- **Cross-topic relations:** typed links (`threshold_for`, `resumes_after`, `exception_to`, `reporting_for`,
  `defines`, `requires`, `alternative_to`, `conflicts_with`), each citing blocks.

**Can the Global Context request also do the semantic mapping?** Yes for the catalogue, pathways and relations:
these need one full reading, and splitting them from the context would mean a second full reading. No for the
**exhaustive** block-to-topic assignment. For ARENA that is about 1,300 blocks, so the reply would be large
enough to risk truncation, and models are weaker at exhaustive bookkeeping in one long answer. That is M2.

**M2 Block assignment (regional calls, exhaustive).**
- **Input:** the catalogue, plus one region of about 25k tokens of blocks, cut at outline boundaries only for
  size. Region edges overlap by a few blocks.
- **Output:** every block in the region gets a primary topic, optional other topics and a role (`states_condition`,
  `action`, `threshold`, `definition`, `exception`, `timing`, `table`, `diagram`, `background`, `administrative`,
  `statistics`, `other`), with **new topics proposed** where the catalogue lacks one.
- **Checked by the program:** every block of the region must appear exactly once, or the call is repaired.
  Roles only order the work: a `background` block still has an owner and is still read for conditions.

**Hierarchical analysis for large protocols.** If the block-annotated text does not fit one request (above
about 400k tokens, beyond the three test protocols), M1 runs per major part with the whole document's outline and
entity list. A merge call then reconciles the part catalogues, and M2 is unchanged. The planner chooses
automatically from token counts.

**Map checks (program, before units are built):**
- every catalogue anchor and relation cites real blocks;
- every outline section is touched by at least one topic or explicitly assigned;
- blocks M2 marks condition-related but tied to no catalogue topic ("orphans") become new topics;
- every block has a primary topic, falling back to its outline section's own unit.

## 5. Layer 3 — contextual processing units (items 2 and 3)

**Focus (what the unit must extract from).**
- The blocks whose **primary topic** is the unit's topic. This partition makes ownership exact.
- Blocks listed under **other topics** with a condition-bearing role are added as **shared focus**: the unit may
  extract from them, and consolidation removes duplicates. Accuracy comes first, so overlap is accepted.
- Blocks whose primary topic could not be set fall to **outline fallback units**, so nothing is ownerless.

**Context (what the unit may read; non-contiguous by design).** Added in this priority order:
1. Group completion: the whole table with its footnotes, the continued paragraph, the diagram with its notes.
2. Explicit references from the focus, depth 1.
3. Definitions and abbreviations for every entity the focus mentions.
4. The topic's supporting blocks from M1 and M2.
5. Anchor blocks of related topics and of neighbouring pathway steps.
6. Explicit references, depth 2.
7. Retrieval results for the focus (section 7).
8. The blocks immediately before and after each focus block.

So the page-25 interruption criteria, page-48 threshold, page-62 resumption, page-80 reporting and page-110
exception from the revision request's example reach one unit. Whichever is the focus, the others come in as
context through relations, references or retrieval.

**Size is a resource limit, never the division principle.**
- Focus aims at 10k tokens or less. A topic larger than that is split along its subtopics, which are asked
  for in M2, or failing that along outline subsections. It is never cut mid-group.
- Context is budgeted (about 20k) in the priority order above. What does not fit is listed in the unit's
  context log and stays retrievable.
- The unit request always also carries the global context digest (about 6k) and the instructions (about 5k),
  which are shared across calls and cacheable.
- Small topics are not merged with unrelated ones.

## 6. Independent condition identification and block accounting

**Each unit call returns, for its focus only:**
- **Conditions**: the revision 1 inventory shape, section 10. That means trigger, population, period, criteria,
  separate actions with modality and role, alternatives, exceptions, dependencies, timing, evidence by block
  id and verbatim quotation, status, and unresolved items. Fields are stated, not applicable, not specified or
  unresolved, and never assumed.
- **Accounting**: for every focus block, the conditions citing it, or "no condition" with a reason category.
  The program rejects a reply that leaves a focus block unaccounted for, and repairs it.
- **Needs**: retrieval requests (section 7).
- **Map feedback**: section 8.

The instructions say requirements can be stated without if/when wording (eligibility, thresholds, tables,
footnotes, flowcharts, durations, decisions). They also say to list each distinct action separately and to
extract without regard to what any engine can execute.

## 7. Relationship discovery, retrieval, and the case for embeddings (item 5)

**Explicit relationships.**
- Layer 1 resolves structural references (multi-level, cycle-safe).
- Named references ("according to the discontinuation criteria") are resolved at retrieval time against outline
  titles, the topic catalogue and the entity index.

**Implicit relationships** are found by several independent mechanisms, so no single one is relied on:
- M1 relations and pathways (model, whole protocol);
- M2 multi-topic assignments;
- shared protocol-specific entities, weighted by rarity;
- glossary and abbreviation expansion ("AESI" ↔ "adverse event of special interest");
- lexical search;
- embeddings;
- the unit model's own needs;
- the reconciliation model's cluster and pathway review.

**Retrieval (during extraction).** A need ("criteria for resuming treatment after interruption", with key terms
and any reference string) is run through seven signals: explicit reference resolution, exact phrase,
glossary/abbreviation expansion, entity index, BM25, embeddings, and map relations. Results are fused by
reciprocal rank. The top k blocks go back with their pages and the signals that matched.
- k, the number of rounds (default 2) and the context budget are configurable.
- Each need ends `found`, `not_in_retrieved_context`, `not_specified` (only after a whole-protocol search, with the
  search trail kept), `ambiguous` or `conflicting`.
- Unresolved needs stay visible. With the full-text fallback on (recommended), units with unresolved needs are
  re-run once with the full protocol text.

**Would embeddings materially help?** Likely yes, for the relations other signals miss: the same idea in
different words with no shared entity. Examples: "women of childbearing potential" ↔ "pregnancy test" ↔
"contraception", or "hepatic decompensation" ↔ "ALT > 3 × ULN".
- **Cost** is small next to the language model: embedding every block once is about the protocol's size in
  tokens (about 45k for NCT01852942, 170k for ARENA).
- **Risks:** similarity is not relevance (noise), and it is one more external call carrying protocol text.
- **Design:** an embeddings adapter behind the retrieval interface, using the same provider as the language
  model. A local model is possible but heavy on this machine.
- **The benchmark measures it** by ablation (retrieval with and without embeddings), rather than assuming it
  helps or excluding it to keep things simple.

## 8. Recovering missed relationships and refining the map (items 6 and 7)

**Map feedback from each unit:**
- new topics, with blocks;
- missing relations between blocks or topics, with evidence;
- wrong groupings;
- missing definitions.

The program validates the ids and writes **map revision n+1** with a change log entry: the change, the unit that
proposed it, the evidence blocks, and the time.

**Effects of a revision:**
- Units whose context gains blocks of role `exception`, `threshold`, `definition`, `action` or `timing` get a
  **delta re-extraction**: their previous conditions plus the new blocks, asking what changes. Changes go into
  each condition's history.
- New topics become new units.
- Primary ownership moves only from a fallback unit to a real topic. The change is logged.
- Rounds are capped (default 2). Feedback left over is reported, not dropped.

**Recovery paths for anything still missed:**
- retrieval rounds;
- the full-text fallback;
- the **second look**: an independent model call, with a different prompt and no knowledge of the first
  answer, reviews every block declared "no condition". Its findings become conditions with provenance
  "second look", and the original declaration is counted as a miss in the metrics;
- reconciliation's pathway review, which reports gaps such as an interruption with no resumption found. Each
  gap gets one targeted retrieval round, then stays unresolved. Gaps are never filled by invention.

## 9. Global reconciliation (item 10)

1. **Program:**
   - builds a condition graph, linking conditions through shared evidence blocks, shared topics, map relations
     and the dependencies units reported;
   - merges identical primary evidence spans (overlap duplicates), keeping all sources;
   - flags conditions about the same entity with conflicting attributes (thresholds, timing, populations).
2. **Model, per cluster** (connected parts, capped in size and split by topic). Each call returns:
   - verified duplicates (with reason);
   - typed links;
   - conflicts citing both passages;
   - **re-evaluation** of conditions in the light of the cluster, for example an appendix exception;
   - unresolved dependencies.
3. **Model, per pathway:** the pathway's conditions in order, to check consistency across units and report
   gaps (section 8).
4. **Program applies:**
   - merges only with a recorded reason, and nothing is deleted;
   - every change goes into the condition's history: original, new information, result, source;
   - unit results and map revisions stay unchanged on disk for inspection.

No condition counts as final before reconciliation.

## 10. Inventory schema and quotation verification

The inventory schema is revision 1's (its section 5), with three changes:
- evidence cites **block ids** as well as page, quotation and source part;
- each condition lists its topics and the map revision it was last checked against;
- provenance names the unit, or "second look", or "reconciliation".

Quotation verification is revision 1's (its section 6), applied at block level:
- the cited block exists and is on the stated page;
- the quotation is inside that block's text, or across contiguous blocks of the same page and part, after
  controlled normalization only;
- "..." joins at most 3 pieces of at least 4 words, inside one page;
- **wrong page**, **spans pages** and **not found** are sent back for targeted correction and recorded;
- diagram relations are marked **interpreted**, never exact;
- scanned text is marked reading-dependent;
- physical and printed page numbers are kept apart.

A passed check means only that the text is on that page.

## 11. Failure modes and safeguards (item 11; revision request section 5)

| Failure mode | Safeguards | Detected or measured by |
|---|---|---|
| Model classes content as irrelevant | Roles never exclude; every block has an owner and must be cited or declared; independent second look on every declared block | Accounting check (hard gate); second-look miss rate |
| Topic missed in the initial map | Orphan check; outline sections must be touched; M2 proposes topics; units propose topics; fallback owners | Map revisions count; benchmark topic recall |
| Unrelated instructions grouped | Units extract per block with verbatim evidence, so a bad grouping costs context, not content; units flag wrong groupings | Grouping precision (sampled) |
| Condition separated from its consequence | Relations, references, retrieval, pathway review, full-text fallback | Context-availability recall |
| Implicit relationship missed | Eight independent mechanisms (section 7) | Relationship recall; ablation |
| Distant exception missed | Exceptions are a role in M2; related-topic anchors in context; cluster re-evaluation | Exception recall on reference set |
| Incomplete retrieval | Fusion of 7 signals; rounds; fallback; unresolved stays visible | Retrieval recall@k |
| Excessive context | Fixed budgets with priority order; logged omissions; fallback only for unresolved units | Context-log reports; tokens per unit |
| Duplicate extraction | Ownership; merge identical spans; cluster duplicates with reasons | Duplicate rate |
| Distinct requirements merged | Actions and alternatives kept separate; merges need a recorded reason; nothing deleted | Merge-error rate |
| Inconsistent interpretation between units | Shared verified definitions in every unit; program attribute-conflict check; pathway review | Consistency report |
| Information lost in summarization | Summaries are never evidence; all inputs are original block text | Quotation verifier (hard gate) |
| Earlier units not revisited | Map revisions trigger delta re-extraction; nothing final before reconciliation | Revision log; re-run count |
| Silent input or output truncation | Token counting before sending; target never cut; cut-short replies detected (`finish_reason`) and split; M2 accounting | Truncation events in reports |

Complete block coverage is reported separately from relationship accuracy. The first is proved by the program;
the second is only measured against reference sets.

## 12. Alternatives compared (revision request section 7)

- **A. Structural division with cross-reference retrieval** (revision 1).
- **B. The complete protocol in every request**, focusing on one structural section at a time.
- **C. Hybrid**: Layers 1–3 with retrieval, refinement, second look and reconciliation.
- **D.** A fourth arm, added to make the comparison fair: semantic focus (Layers 1–2) with the complete protocol
  in every request. A, B, C and D form a 2×2: **focus** (structural or semantic) × **context** (selected with
  retrieval, or full text). This separates the effect of the semantic map from the effect of context selection.

The ratings below are expectations to be tested, not results.

| Criterion | A | B | C | D |
|---|---|---|---|---|
| Condition identification | Medium: depends on headings and explicit references | Medium–high: everything visible, but each call must find relations itself | High if map and retrieval work | High, same map; context never missing |
| Risk of missing requirements | Context gaps for implicit relations | Long-input attention dilution (ARENA ~176k tokens per call); structural focus splits distributed topics | Map or retrieval misses, mitigated by accounting, second look, refinement and fallback | Dilution as in B; map misses as in C |
| Cross-section relationships | Explicit good, implicit weak | Available but re-derived per call, so may be inconsistent | Explicit + implicit, recorded | Recorded via map; context complete |
| Implicit dependencies | Weak | Medium (visible, not targeted) | Strong (map + 8 mechanisms) | Strong |
| Tables and diagrams | Through references | Always whole | Through groups, references and map | Always whole |
| Unseen protocols | Weak on unusual layouts (fallback to page windows) | Good | Good (meaning-based; structure only for addressing) | Good |
| Input/output limits | Fine | Every call carries the whole text; not viable beyond the model's input limit | Fine; M1 needs one full read (hierarchical fallback) | As B |
| Cost (section 14) | Lowest | Moderate–high, mostly cacheable | High: most calls | Highest on large protocols |
| Scalability | O(n) | O(n²) (units × size) | ~O(n) | O(n²) |
| Implementation complexity | Medium | Low | High | High (needs C's map) |
| Failure recovery | Retrieval | Re-run only | Retrieval, refinement, second look, fallback | Second look, refinement |

The most complex option is not assumed to be the most accurate. B or D could match C on a 53-page protocol,
where the whole text is only 41k tokens. The benchmark decides.

**One codebase for all four arms.** Focus source (`structural` or `semantic`) and context policy (`selected` or
`full`) are settings, so A, B, C and D share Layer 1, the extraction prompts, the verifier, the second look,
reconciliation and reporting. Only one variable changes at a time.

## 13. Evaluation of semantic division and retrieval (item 9) and the benchmark

**Reference set for NCT01852942** (built offline by reading the pages, reviewed by you before use):
- **Reference requirements**, each with verbatim quotation, page and block ids, derived from the 57 audited
  situations. The mapping is many-to-many: one situation is not one condition.
- **Reference relationships** between requirements, with types.
- **Needed context set** for each situation: the blocks required to interpret it fully.
- The PDF is not on this machine. It is public, from ClinicalTrials.gov. Parsing it with LlamaParse is paid
  (LlamaParse credits); with `--no-llamaparse` it is free but has no table layout or diagram readings. All arms
  use the same `pages.json`.

**Metrics.** Content coverage and relationship accuracy are reported separately.

| Dimension | Metric |
|---|---|
| Content coverage (program, hard gate) | Blocks with an owner; blocks accounted for; second-look results present: all must be 100% |
| Semantic map | Topic recall (each situation's needed blocks under one topic or linked topics); grouping precision (sampled units judged by hand); relation recall (reference relationships present in the map) |
| Context availability | Share of each reference requirement's needed context that was in its unit's request: initially, after retrieval, after refinement, after fallback. This shows whether recovery works. |
| Retrieval | Recall@k of needed blocks per need; ablation of each signal, embeddings included |
| Condition identification | Recall of reference requirements; merged requirements; duplicates; source accuracy (verified, wrong-page rate); relationship preservation in the inventory; false "not specified"; extra findings reviewed as real or wrong |
| Consistency | Attribute conflicts between units for the same entity |
| Cost | Calls, input, cached and output tokens, wall-clock, per arm |

**Controlled benchmark on NCT01852942.**
- **Held constant:** the same model (`gpt-6-sol`), `pages.json`, inventory schema, extraction and reconciliation
  instructions, verifier and reference set.
- **Arms:** A, B, C, D, plus C without embeddings, each run **twice** to measure run-to-run variance. A difference
  smaller than the variance counts as no difference.
- **Matching** an extracted condition to a reference requirement uses evidence overlap (same blocks or the
  quotation on the same page) plus trigger and action agreement. Borderline matches are adjudicated by hand
  **without knowing which arm produced them** (outputs shuffled and relabelled), and the decisions are recorded.
- **Baseline:** the current v3 stage-3 rules from the existing NCT01852942 run.
- **Then** the winning configuration runs on Syneos and ARENA, using their reference sets: the S-103 audit's 61
  passages and 23 corpus requirements, and ARENA's 19 corpus requirements plus new curation. This checks it
  generalizes beyond the benchmark protocol.

Success is never the number of conditions.

## 14. Reuse, estimates and complexity (items 12 and 13)

**Reused:**
- `parse.py` page records (the block store is cut from them);
- `checks.normalize`, `quote_found`, `locate_quote` (the verifier, extended to blocks);
- the pipeline's repair loop, call saving and `ReplayClient` (generalized to call keys of stage + unit + attempt);
- `app/kit/llm.py` `OpenAIKitClient` (already reports `prompt_too_large` and cut-short replies; it needs
  usage logging per call);
- `app/kit/pdf_input.py` `link_continued_tables` and `schedule_tables` (groups when no LlamaParse reply is used);
- v3 schema vocabulary;
- `tiktoken` for budgets (add to `requirements.txt`).

**New:**
- block store;
- outline;
- reference resolver;
- M1/M2 prompts and checks;
- unit builder;
- retrieval (BM25, entity, glossary and phrase index, embeddings adapter, fusion);
- refinement;
- second look;
- reconciliation;
- reports;
- inventory schema file;
- `--plan`.

Not reused: the four stage prompts (they ask for executable rules) and the engine.

**Estimates per protocol for C.** Assumptions:
- topics ≈ NCT01852942 25 / Syneos 35 / ARENA 70, plus fallback units, giving units ≈ 28 / 40 / 80;
- unit requests ≈ 28k input tokens (about 11k of it a cacheable shared prefix) and 4k output;
- retrieval rounds for 50% of units;
- delta re-extraction for 20%;
- quotation repairs for 20%;
- full-text fallback for 10%;
- one reconciliation call per 3 units, plus one pathway review per 5 or 6 units.

| Protocol | Calls (M1 + M2 + units + retrieval + refinement + repairs + second look + reconciliation + pathways + fallback) | Input tokens | Output tokens |
|---|---|---:|---:|
| NCT01852942 (41k text) | 1 + 3 + 28 + 14 + 6 + 6 + 2 + 9 + 5 + 3 ≈ **77** | ~2.0M | ~0.3M |
| Syneos (78k) | 1 + 5 + 40 + 20 + 8 + 8 + 3 + 13 + 7 + 4 ≈ **109** | ~3.1M | ~0.4M |
| ARENA (167k) | 1 + 8 + 80 + 40 + 16 + 16 + 6 + 27 + 14 + 8 ≈ **216** | ~6.9M | ~0.8M |

**The arms on NCT01852942:**

| Arm | Calls | Input tokens |
|---|---:|---:|
| A | ~18 | ~0.4M |
| B | ~15 | ~0.6M |
| C | ~77 | ~2.0M |
| D | ~50 | ~1.8M |

On ARENA, B would need about 5.5M input tokens and D about 14.6M, much of it cacheable repeats of the full text.

**Benchmark cost:** 5 arm configurations (A, B, C, D, C without embeddings) × 2 runs on NCT01852942. One run of all
five is about 0.4 + 0.6 + 2.0 + 1.8 + 2.0 = 6.8M input tokens, so two runs come to **about 14M input and 2M output
tokens**. Embeddings are negligible. Prices are not recorded in the repo; apply the current rate for the configured model.
`--plan` prints the exact calls and token counts before anything is spent, and every run logs real usage per call.

**Implementation complexity:**
- C is the largest piece: about 12 new modules, a new schema, and more than 60 deterministic and scripted tests.
- A, B and D are configurations of the same code, not separate builds.

## 15. Recommendation and limitations (item 14)

**Recommendation:**
1. Build the shared machinery with focus and context as settings: Layer 1, block accounting, verifier,
   Layer 2, retrieval, units, extraction, refinement, second look, reconciliation, reports.
2. Run the controlled 2×2 benchmark on NCT01852942.
3. Adopt the configuration that wins on reference-requirement recall and relationship accuracy, within its
   measured variance.

My expectation, to be tested: C with full-text fallback is the best default, because it is the only option that
stays accurate as protocols grow. D may do as well on small protocols, in which case the planner could choose
D below a size threshold.

**Limitations:**
- **The semantic map is model-made and can be wrong.** Accounting, the second look and fallback stop that from
  losing content; they cannot guarantee the right relationships.
- **No configuration proves completeness.** Recall is measured only against human-built reference sets, which
  are themselves incomplete.
- **The benchmark is one 53-page protocol.** Results may not carry over to large protocols; Syneos and ARENA
  are the check.
- **Model answers vary between runs.** Two runs per arm estimate this, but do not remove it.
- **Diagram relations depend on LlamaParse's reading** and stay marked as interpreted.
- **Cost:** C costs roughly 4 to 5 times A in calls and input tokens.
- **Embeddings** add an external call and may add noise. The ablation decides whether they stay.

## 16. Build order and approvals

| Phase | Content | Paid calls |
|---|---|---|
| 1 | Layer 1 block store and partition proof; outline; reference resolver; groups; verifier at block level; inventory schema; `--plan` | None |
| 2 | Retrieval index (BM25, entity, glossary, phrase; embeddings adapter tested with fixed fake vectors); M1/M2 prompts and checks with scripted replies; unit builder; accounting | None |
| 3 | Extraction loop, refinement, second look, reconciliation, reports; the requirement's 22 test situations plus safeguard tests, on generated PDFs with saved replies | None |
| 4 | NCT01852942 reference set (offline reading); evaluation harness and blind adjudication tooling | None (LlamaParse of the NCT01852942 PDF is paid, or use text only) |
| 5 | Benchmark on NCT01852942; then the chosen configuration on Syneos and ARENA | **Needs approval** (estimate in section 14) |

Existing v3 parser and pipeline tests keep passing at every phase.

## 17. Decisions for you

1. Approve revision 2 and phases 1–4. No paid AI calls are involved.
2. **Embeddings:** build the adapter and measure it in the benchmark (recommended). This would send block text to
   the provider's embeddings endpoint, the same provider as the language model.
3. **Full-text fallback** for units still unresolved after retrieval: on (recommended).
4. **Second look** on every block declared condition-free: on (recommended for accuracy; about 2 to 6 extra calls
   per protocol).
5. **NCT01852942 PDF:** download from ClinicalTrials.gov and parse with LlamaParse (paid, small), or text only.
6. **Phase 5 budget:** approve later from `--plan` numbers.
