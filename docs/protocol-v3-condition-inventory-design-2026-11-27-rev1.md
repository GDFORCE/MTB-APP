# Protocol Condition Inventory — design

> **Superseded (revision 1).** Kept for history. The current design is
> [protocol-v3-condition-inventory-design-2026-11-27.md](protocol-v3-condition-inventory-design-2026-11-27.md)
> (revision 2, hybrid semantic division), written after the
> [revision request](protocol-v3-condition-inventory-revision-request-2026-11-27.md).


27 November 2026. Response to the [requirement](protocol-v3-condition-inventory-requirement-2026-11-27.md),
section 24 items 1–9. **Design only: nothing in this document is built yet, and no paid AI call has been made.**
The stage stops at a verified Protocol Condition Inventory; it does not generate executable rules.

## 1. The existing v3 architecture (item 1)

| Part | What it does today | What it means for this requirement |
|---|---|---|
| Step 1 `protocol_v3/parse.py` (rebuilt today) | One record per physical page: the PDF's text exactly, plus LlamaParse table layout, diagram readings, picture text and scanned-page text, each kept as a separate, labelled part. Markdown is built from the records; `check_delivery` proves every word reached its page. | The base for everything below. Every processing unit is a span of these page records, so source parts (PDF text, table, diagram, OCR) stay known for each quotation. |
| Step 2 `protocol_v3/pipeline.py` | Four model calls (frame → activities → rules → coverage). **Every call sends the whole protocol plus the schema** (about 94k tokens for Syneos, 183k for ARENA). Stage 3 writes every rule of the protocol in one reply. | This is the problem the requirement describes. NCT01852942's live run: one rules reply of about 7,700 tokens (output limit 64,000, so not cut off) held 21 rules; the audit traced 57 situations. |
| Checks `protocol_v3/checks.py` | Schema validity per item, ids resolve, each quotation found on its page (normalized; searches other pages and silently corrects the page). | Format and traceability only. Nothing checks completeness. `quote_found` accepts any number of "..." pieces anywhere on the page in order, which can stitch distant words into a quotation (requirement 18.6). |
| Coverage stage | The model marks each schema topic `captured` / `verified_absent`. | Self-graded: NCT01852942 reported 42 captured and 11 absent while the audit found 7 situations with no rule at all. |
| Structure, references, retrieval | None. The model gets one flat text. | Sections, cross-references and retrieval must be built new. |

What the PDFs look like (measured today on the two local protocols):

- **PDF bookmarks cannot be trusted alone.** In Syneos the synopsis, contents and introduction bookmarks all point to page 1; three bookmarks are out of page order in each PDF; ARENA nests the appendices under "List of Appendices". LlamaParse returns heading items with levels (152 in Syneos, 392 in ARENA), and the PDF text has numbered heading lines (86 and 133).
- **Cross-references are dense.** ARENA's text names "Section" 194 times, "Table" 165, "Appendix" 81, "Figure" 29; Syneos 39, 47, 17 and 3.
- Sizes: NCT01852942 41k tokens (53 pages), Syneos 78k (100 pages), ARENA 167k (191 pages).

## 2. What can be reused (item 2)

| Component | Reused for | Change needed |
|---|---|---|
| `parse.py` page records and `pages.json` | Source of all text; source parts; page images; physical page numbers | Add printed page numbers per page (from LlamaParse `printed_page_number` or the footer's "Page N of M"), kept apart from the physical number |
| `checks.normalize`, `quote_found`, `locate_quote` | The quotation verifier | Verify against the stated source part; join hyphenated line breaks; limit "..." pieces; report (not silently fix) wrong pages; detect quotations spanning two pages |
| Pipeline repair loop (problems go back to the model, at most N repairs, the rest recorded) and call saving | Every AI call in this stage | Generalized to "checked call" keyed by stage and unit |
| `ReplayClient` | Deterministic re-runs and tests from saved replies | Match by call key (stage + unit + attempt), not only by stage |
| `app/kit/llm.py` `OpenAIKitClient` | The model client | Already reports `prompt_too_large` and a reply cut short (`finish_reason == "length"`); both become explicit unit outcomes |
| `app/kit/pdf_input.py` `link_continued_tables`, `schedule_tables` | Keeping a table and its continuation together when no LlamaParse reply is used | None |
| The kit events check (`app/kit/events.py`) | The idea of a fixed checklist answered with a status | Used only as an informational category report, never as a limit on what is extracted |
| v3 schema vocabulary (Evidence `kind`, OpenItem reasons such as `ambiguous`, `evidence_conflict`, `missing_protocol_detail`) | Field and status names | None |
| `tiktoken` | Counting tokens to build requests within budget | Installed locally but missing from `backend/requirements.txt`; add it |

Not reused: the four stage prompts (they ask for executable rules, which is out of scope here) and the engine.

## 3. Proposed architecture (item 3)

New package `backend/app/protocol_v3/conditions/`, run after step 1 on its output folder:
`python -m app.protocol_v3.conditions <step-1 folder> [--plan] [--replay <calls>]`. It is separate from the
definition pipeline; nothing consumes the inventory yet.

```
pages.json (step 1)
  │
  ├─ S1 Section map ............ program: structure signals → section tree, every character owned once
  ├─ S2 Processing units ....... program: sections split/merged to size, keep-together rules, overlap marked
  ├─ S3 Reference map .......... program: explicit references resolved to spans (multi-level, cycle-safe)
  ├─ S4 Global context ......... AI, 1 call: design, arms, periods, visits, definitions, entity index (quotes verified)
  ├─ S5 Implicit links ......... program: shared protocol-specific entities and terms between units
  ├─ S6 Unit extraction ........ AI, 1 call per unit + retrieval rounds: conditions with verified evidence
  ├─ S7 Consolidation .......... program + AI per cluster: duplicates, links, conflicts, re-evaluation, history
  └─ S8 Reports ................ program: inventory, quotes, duplicates/conflicts, unresolved, coverage
```

### S1 Section map (program, no AI)

Heading candidates from four independent signals, none trusted alone:

1. Lines in the PDF text layer that look like headings by **form**: short, set apart, larger or bold font
   (PyMuPDF spans, compared with the page's body text), with or without structural numbering (`7`, `7.2.1`,
   `A.`, roman numerals, `Appendix …`, `Annex …`).
2. LlamaParse heading items and their levels.
3. PDF bookmarks, **accepted only when the bookmark's title is found on its target page** (±1 page).
4. The printed table of contents (title … printed page), mapped to physical pages through the footer page numbers.

A heading is accepted when two signals agree, or one strong signal holds (a bookmark confirmed on its page, or
a numbered line in a heading font). Levels come from numbering depth, then LlamaParse level, then font rank.
Each section runs from its heading position to the next heading of the same or a higher level. Text before
the first heading is a front-matter section.

The output is a tree where **every character of every page record belongs to exactly one leaf section**; the
program checks this and stops otherwise. Tables, their captions and footnotes, and diagrams are attached to
the section they sit in, with their page region where LlamaParse gives one. If no headings can be found, the
fallback is page windows cut at paragraph boundaries. The map is never used to skip anything: every section is
processed, including the contents pages and the statistics.

### S2 Processing units (program)

- Leaf sections are processed one by one. Small neighbouring sections are merged into one unit (each keeps
  its own section id), and large ones are split, aiming for 4–8k tokens of target content per unit.
- A split happens only between paragraphs, list items or tables, never inside these keep-together groups:
  - a table with its caption, headings and footnotes, including its continuation on the next page;
  - a paragraph that continues onto the next page (no closing punctuation, next page starts mid-sentence);
  - a lead-in ending with ":" and the list that follows (criteria, decision outcomes);
  - a heading and its first paragraph;
  - a diagram with its caption and notes.
- **Overlap:** each unit carries the paragraph before and after it as marked context, so a condition cut
  at a boundary is still readable. Each unit records its target spans as (page, part, character range).
- Overlap duplicates are handled by **owner assignment**: a condition belongs to the unit whose target span
  holds its primary quotation. A condition found only through overlap is kept and flagged "found from the
  neighbouring unit" when the owner unit did not report it. That gap is exactly the boundary loss to catch.

### S3 Reference map: explicit references (program)

- Structural references are found by their form: `Section 6.4`, `Table 3`, `Figure 1`, `Appendix 2`,
  `Annex B`, `Listing 4`, "Schedule of Activities/Assessments". They are resolved against the section map
  and the table and figure captions to the actual spans, so the referenced text, table, footnote or diagram
  is sent, never just its number.
- Named references with no number ("according to the treatment discontinuation criteria") are resolved
  in S6. The model lists them, and the program searches section titles and the global context's entity
  index.
- **Multi-level:** referenced spans are scanned for their own references, to a configurable depth (default 2).
  A visited set prevents cycles, and a token budget per unit stops uncontrolled growth. Anything left out is
  recorded as "reference not included" in the unit's context log, and anything that cannot be found as
  "unresolved reference", never dropped silently.

### S4 Global Protocol Context (AI, one call)

One request reads the whole protocol once. This is the single place where full text is genuinely needed,
and it asks for no conditions. It returns:
- identification and version;
- design, arms and cohorts, treatment groups, periods and substudies;
- visit names and identifiers;
- definitions and abbreviations;
- common assessments, pathways and scheduling conventions;
- an **entity index**: every protocol-specific name (drug, arm, cohort, visit, assessment, defined event,
  criteria list), each with the pages where it is defined and used, and a one-line topic label per section.

Every definition carries a quotation that the program verifies. The context is a reference aid: unit requests
still receive the original text of their target and supporting spans. If the protocol exceeds the model's
input limit, the call is split by top-level sections and the parts are merged.

### S5 Implicit links (program)

For each unit the program lists the entities it mentions, from the S4 index plus the defined terms in the
glossary. Two units are linked when they share protocol-specific entities, weighted by rarity, so a
drug name or "pregnancy" links strongly and "visit" does not. Lexical search (BM25 over paragraphs) adds
exact-text matches. Per requirement 8.2 this is not the only mechanism:
- explicit references (S3);
- model-requested retrieval (S6);
- model-judged semantic linking in consolidation (S7).

### S6 Unit extraction (AI, one call per unit, plus retrieval rounds)

Each request has labelled parts, with token budgets enforced before sending:

| Part | Role | Budget |
|---|---|---|
| Instructions + inventory schema | shared prefix (cacheable) | ~5k |
| Global context digest | shared prefix (cacheable) | ~6k |
| TARGET: the unit's spans, with page, section and source-part labels | extract from this | ≤ 8k |
| CONTEXT: overlap before and after | read only | ≤ 1k |
| CONTEXT: definitions used in the target | read only | ≤ 2k |
| CONTEXT: explicitly referenced spans (multi-level) | read only | ≤ 8k |
| CONTEXT: implicitly linked spans (S5) | read only | ≤ 6k |

When a budget is exceeded, the lowest-ranked pieces are left out and listed in the unit's context log. Nothing
is cut silently, and the target itself is never cut: a unit too large to fit is split again.

The model returns, for the target only:
- **conditions**: inventory entries, schema in section 5;
- **no-condition statement**, when a target holds none, with a reason;
- **references noticed** that it could not see;
- **needs**: "I found X but cannot tell Y" requests, for example the resumption criteria after an
  interruption;
- **possible exceptions or modifications** of rules stated elsewhere.

Instructions say to look beyond if/when/then wording (eligibility, thresholds, tables, footnotes, flowcharts,
durations, investigator decisions) and to list each distinct action separately.

**Retrieval rounds:** each need is searched in section titles, the entity index and BM25 over the whole
protocol. The top passages, with their pages, go back in a follow-up request for that unit. Each need ends
with one of these statuses:
- `found` (with evidence);
- `not_in_retrieved_context`;
- `not_specified` (only after the search covered the whole protocol; the search trail is kept);
- `ambiguous`;
- `conflicting`.

At most 2 rounds (configurable). After that the condition stays `unresolved` with the need recorded.

**Checks on every reply:**
- schema per item;
- every quotation verified (section 6);
- failing items only are sent back for targeted correction, with the page text, at most 2 times;
- whatever still fails is kept, marked, and reported; never dropped.

A reply cut short is detected by the client, and the unit is split in two and run again.

### S7 Consolidation and re-evaluation

1. **Program first:**
   - conditions with the same primary quotation span from overlapping units are merged, keeping every
     source and unit id;
   - owner assignment (S2) runs;
   - candidate clusters are formed from shared trigger entities, shared evidence pages, and links the units
     reported.
2. **AI per cluster** (clusters capped in size; conditions can be in several clusters). Each call gets all of
   the cluster's conditions and their verified quotations, including footnote and appendix conditions that
   name the same entities. It returns:
   - verified duplicates (with reason);
   - links: `requires`, `resumes_after`, `follows`, `reporting_for`, `exception_to`, `modifies`,
     `alternative_to`, `conflicts_with`;
   - contradictions, citing both passages;
   - **re-evaluated conditions**, such as an appendix exception changing a general rule;
   - unresolved dependencies.
3. **Program applies:**
   - a merge happens only with a recorded reason, and nothing is deleted;
   - every change is written to the condition's history: original, new information (evidence), result,
     and source;
   - unit results stay unchanged in `units/` for inspection.

No condition counts as final before S7 has run over all units.

### S8 Outputs (requirement section 21)

`sections.json`, `context.json`, `references.json`, `units/U##.json` (packet manifest, raw replies, parsed
results, context log), `inventory.json` + `inventory.md` (readable table), `reports/quotes.json`,
`reports/duplicates-conflicts.json`, `reports/unresolved.json`, `reports/coverage.json`. Every entry links to
page, section and source part.

**Coverage report:**
- every character's unit;
- every unit's outcome: conditions found / no conditions with the model's reason / failed;
- retrieval outcomes, quotation outcomes, and unresolved items;
- an informational table of the section-12 categories and the kit checklist events: found, or not found
  in any unit.

It states plainly that full page coverage and verified quotations do not prove every condition was found.

## 4. How cross-section context is preserved (item 4)

| Risk of splitting | Mechanism |
|---|---|
| Condition and action in different sections | Explicit references (S3), implicit links (S5), retrieval rounds (S6), cluster consolidation (S7) |
| Information many pages away | Same; retrieval searches the whole protocol, not neighbours |
| Shared definitions read differently per unit | Global context definitions with verified quotations in every relevant packet |
| Footnote or appendix modifying a general rule | Unit reports "possible exceptions"; S7 clusters bring general rule and exception together; history records the change |
| Several actions in different sections | Conditions carry action lists; S7 links complementary requirements without merging them |
| Later information changing earlier conditions | Nothing final before S7; re-evaluation with history |
| The complete protocol stays available | Every unit, retrieval and cluster call draws from `pages.json`; the global context never replaces source text |

## 5. Protocol Condition Inventory schema (item 5)

A JSON Schema file `docs/schemas/protocol-condition-inventory-v1.schema.json` (written in phase 1). Shape:

```json
{
  "inventoryVersion": "1.0",
  "source": {"sha256": "...", "pages": 191},
  "conditions": {
    "C001": {
      "title": "Interrupt treatment for Grade 3 treatment-related toxicity",
      "categories": ["treatment_interruption"],
      "trigger": {"state": "stated", "text": "Grade 3 treatment-related toxicity", "evidence": ["ev1"]},
      "population": {"state": "not_specified", "note": "No arm or cohort restriction stated; searched pp. 18-60."},
      "period": {"state": "stated", "text": "During study treatment", "evidence": ["ev1"]},
      "criteria": {"state": "stated", "text": "Grade 3; related to study treatment", "evidence": ["ev1"]},
      "actions": [
        {"id": "C001.a1", "role": "required", "modality": "must", "kind": "treatment_interruption",
         "text": "Interrupt study treatment", "affectedVisits": [], "affectedActivities": ["study treatment"],
         "timing": {"state": "not_specified"}, "evidence": ["ev1"]}
      ],
      "alternatives": [],
      "exceptions": [],
      "dependencies": [{"relation": "resumed_by", "condition": "C002"}, {"relation": "triggers", "condition": "C003"}],
      "evidence": {"primary": "ev1", "supporting": []},
      "status": "identified",
      "unresolved": [],
      "provenance": {"units": ["U07"], "history": []}
    }
  },
  "evidence": {
    "ev1": {"page": 20, "printedPage": "18", "section": "S8.2", "sourcePart": "pdf_text",
            "quote": "Patients experiencing Grade 3 treatment-related toxicity must interrupt study treatment.",
            "region": null, "verification": {"state": "exact"}}
  },
  "links": [], "conflicts": [], "duplicates": [], "unresolvedReferences": []
}
```

- **Every descriptive field** (trigger, population, period, criteria, timing, and so on) has a `state`:
  - `stated`: needs text and evidence;
  - `not_applicable`: needs a note saying why;
  - `not_specified`: the protocol was searched and does not state it; the program records where it searched;
  - `unresolved`: ambiguous, conflicting or a reference that could not be found; linked to an unresolved item.

  Unavailable fields are never filled in by assumption.
- **Granularity (requirement 13):**
  - each distinct requirement is its own action, with `role` (`required`, `additional`) and `modality`
    (`must`, `should`, `may`, `must_not`, `may_not`), so the difference between mandatory and permitted
    actions survives;
  - branches are `alternatives`, each with its own condition text, actions and evidence;
  - conditions with different thresholds, populations or timing are separate entries.
- **Requirement 14 mapping:**
  - Required change = `actions` with role `required`;
  - Additional actions = role `additional`;
  - Alternative outcomes = `alternatives`;
  - Affected visits and Affected activities are per action;
  - Supporting quotations = `evidence.supporting`;
  - Extraction status = `status` (`identified`, `ambiguous`, `unresolved`);
  - Unresolved information = `unresolved[]`, each with kind `not_retrieved`, `not_specified`, `ambiguous`,
    `conflicting` or `reference_unresolved`.
- Condition ids are assigned by the program after consolidation. Unit-local ids are kept in `provenance`.

## 6. Quotation and page verification (item 6)

Program only, run on every reply before anything is kept:

1. The stated physical page exists.
2. The quotation is matched against the **stated source part** of that page (PDF text, a table, a diagram
   reading, picture text, page-image text). Allowed normalization:
   - Unicode compatibility forms;
   - whitespace and line breaks;
   - a hyphen at a line end joined;
   - typographic quotes and dashes;
   - markdown table markup;
   - ligatures.

   Wording, numbers, units and order are never normalized away.
3. A quotation may join pieces with "...", but only within one page and one source part, with at most 3
   pieces of at least 4 words each, so distant words cannot be stitched together.
4. Not found on the stated page but found on another: state `wrong_page`, sent back for correction, and the
   correction is recorded. Pieces found across page N and N+1: state `spans_pages`, and the model is asked to
   split it into one quotation per page. Not found anywhere: `not_found`, sent back with the page text.
5. After the repair limit, evidence that still fails stays attached and marked, and the condition is flagged
   `source_unverified` in the reports. Every condition needs at least one verified evidence item to count as
   `identified`.
6. Diagram readings: box text is verified against the diagram reading and, where present, the PDF text.
   Relations taken from arrows are marked `interpreted`, never `exact`. Scanned-page quotations are verified
   against the page-image text and marked as reading-dependent. Page regions (LlamaParse boxes) are kept
   where available.
7. Physical page numbers are the reference everywhere. Printed page numbers are stored next to them,
   never instead of them.

The report says what a passed check means: the text is on that page. It does not mean the interpretation is
right or that nothing is missing.

## 7. Risks introduced by section-wise processing (item 7)

| Risk (requirement 19 and others) | Prevention | Shown by |
|---|---|---|
| Lost at section or chunk boundaries | Keep-together groups, marked overlap, owner assignment flags neighbour-only finds | Tests 13, boundary unit tests |
| Lost cross-section context or implicit relations | S3 + S5 + retrieval + S7 clusters | Tests 2–7 |
| Distant exceptions missed | Units report possible exceptions; clusters include footnote/appendix conditions sharing entities | Tests 8, 9, 14 |
| Definitions read differently | Verified global definitions in packets; S7 sees all interpretations side by side | Consolidation tests |
| Duplicates, or distinct requirements merged | Owner assignment; merges only with recorded reason; actions/alternatives kept separate | Tests 11, 12 |
| Lost actions or supporting quotations | Nothing deleted; history kept; unit results kept | Consolidation tests |
| Earlier conditions not reconsidered | Nothing final before S7; re-evaluation with history | Test 14 |
| Sections silently skipped | Character ownership check; every unit has an outcome | Coverage tests |
| Silent truncation of input or output | Token budgets with logged omissions; target never cut; cut-short replies split and rerun | Test 22 |
| Section map wrong on an unusual PDF | Multiple signals, bookmark verification, page-window fallback | Section map tests (numbered, unnumbered, broken bookmarks, no bookmarks) |
| Retrieval floods the context with noise | Rarity-weighted entities, budgets, ranked pieces | Budget tests |
| The model claims "not specified" too early | Only after a whole-protocol search; search trail kept; evaluation counts these as errors when the protocol does state it | Evaluation |
| Cost and time grow with units | `--plan` shows the exact calls and tokens before any paid run; shared prefix cacheable; units can run in parallel | Section 9 |
| Verified quotations taken as proof of completeness | Reported separately in every output | Coverage report |

## 8. Testing methodology (item 8)

**A. Deterministic component tests (no AI):**
- **Section map** on generated PDFs: numbered and unnumbered headings, broken and missing bookmarks, nested
  appendices, printed versus physical pages.
- **Unit builder:** keep-together rules, continued paragraphs and tables, overlap marking, and full
  character ownership.
- **Reference resolver:** explicit, multi-level, cyclic and unresolvable references.
- **Implicit linking.**
- **Quotation verifier:** every rule in section 6.
- **Consolidation bookkeeping.**
- **Truncation handling.**

Many of the requirement's situations can be tested **without a model** by asserting that the right distant
text is in the unit's request. For example, the request for the "interrupt" unit must contain the page-35
resumption text.

**B. Scripted end-to-end tests:** synthetic protocols generated in the test (as in `test_protocol_v3_parse.py`)
plus saved model replies keyed by call. They cover the 22 situations of requirement section 20:

| # | Situation | Asserted |
|---|---|---|
| 1 | Condition and action in one section | Entry with action; evidence verified |
| 2, 3 | Action in another section / many pages away | The unit's request contains that text; link recorded |
| 4 | Several actions in different sections | All actions kept, linked, none merged away |
| 5, 6 | Explicit and multi-level references | Referenced spans in the request; depth limit and cycle guard; unresolvable one reported |
| 7 | Related text with no cross-reference | Implicit link brings it in |
| 8, 9 | Footnote modifies / appendix makes an exception | Exception linked; history shows the change |
| 10 | Diagram with branches | Each branch an alternative; relations marked interpreted |
| 11 | Same condition in two sections | One condition, both sources, duplicate reason recorded |
| 12 | Similar conditions, different populations | Two conditions |
| 13 | Condition across two pages or units | Kept whole; two evidence items, one per page |
| 14 | Later information changes an earlier condition | History entry with source |
| 15 | Contradictory sections | Conflict entry citing both |
| 16 | Context not found | Status unresolved with the need and search trail |
| 17, 18 | No conditional keywords / unexpected section | Extracted from a unit with no keyword (the scripted reply supplies it; the request is checked to contain the text) |
| 19, 20 | Wrong page / invented quotation | Reported, sent back, correction recorded / flagged unverified |
| 21 | Requirement across several pages | Separate supporting quotations per page |
| 22 | Reply incomplete or cut short | Unit split and rerun; reported; nothing lost |

Scripted replies prove the plumbing: what reaches the model, and how its answers are checked, linked and
reported. They cannot prove that a real model notices a condition. That is the evaluation's job.

**C. Evaluation on real protocols (live calls need your approval; replays afterwards are free):**
- **Reference requirement sets**, built offline by reading the pages, each with a verbatim quotation and
  page, and reviewed by you before use:
  - NCT01852942 from the 57 audited situations (many-to-many, not one situation = one condition);
  - Syneos from the S-103 offline audit (61 cited passages) and the 23 corpus requirements
    (`prototypes/cbs/corpus/cases/11_bp11_v21.py`);
  - ARENA from the 19 corpus requirements (`10_arena.py`) plus new curation.
- **NCT01852942 PDF:** it is not on this machine and would be downloaded from ClinicalTrials.gov. It is public.
- **Matching:** a reference requirement is found when an inventory condition's verified evidence overlaps
  its quotation on the same page and the trigger and action agree. Borderline cases are adjudicated by hand
  and recorded.
- **Metrics:**
  - recall of reference requirements;
  - merged requirements (two references landing in one condition without distinct actions);
  - duplicates;
  - source accuracy (verified / all, wrong-page rate);
  - relation preservation (reference links present);
  - false "not specified" claims;
  - conditions outside the reference set, reviewed as real findings or errors.
- **Baseline:** the current v3 stage-3 rules (NCT01852942: 21 rules). The number of conditions is never the
  measure.

## 9. AI calls and usage estimate (item 9)

Assumptions:
- units of 4–8k target tokens;
- requests of about 22k input tokens on average (30k maximum), 3–8k output;
- 50% of units needing one retrieval round;
- 20% needing a small quotation repair;
- one consolidation call per about 3 units;
- one global-context call with the whole text.

| Protocol | Text | Units | Calls (context + units + retrieval + repairs + consolidation) | Input tokens | Output tokens |
|---|---:|---:|---|---:|---:|
| NCT01852942 (53 pages) | 41k | ~8 | 1 + 8 + 4 + 2 + 3 ≈ **18** | ~0.4M | ~0.09M |
| Syneos (100 pages) | 78k | ~14 | 1 + 14 + 7 + 3 + 5 ≈ **30** | ~0.7M | ~0.15M |
| ARENA (191 pages) | 167k | ~28 | 1 + 28 + 14 + 6 + 10 ≈ **59** | ~1.4M | ~0.29M |

- **Compared with today:** NCT01852942's live run made 8 calls of roughly 60k input tokens each (about 0.5M).
  ARENA would be about 8 × 183k ≈ 1.5M. Input volume is similar; output is larger because the inventory is
  more detailed.
- **Caching:** the instructions and global context (about 11k tokens) are a shared prefix, so most unit calls
  can use the provider's prompt caching.
- **Cost:** apply the current price for the configured model (`gpt-6-sol`); prices are not recorded in the repo.
- **Exact numbers before spending anything:** `--plan` builds every request and prints the call list and
  exact token counts, with no API call. Running all three protocols once is roughly 107 calls, about 2.5M
  input and 0.5M output tokens, plus reruns after fixes.

## 10. Build order

| Phase | Content | Paid calls |
|---|---|---|
| 1 | Inventory schema; section map; units; explicit reference map; quotation verifier v2; coverage invariant; `--plan` | None |
| 2 | Global context, unit extraction, retrieval loop, consolidation, with scripted model replies; the 22 situation tests | None |
| 3 | Reports and `inventory.md`; CLI; replay | None |
| 4 | Reference requirement sets for the three protocols (offline reading); evaluation harness and metrics on scripted runs | None |
| 5 | Live runs on NCT01852942, Syneos and ARENA; evaluation report | **Needs your approval** (estimate above) |

Existing v3 tests must keep passing at every phase.

## 11. Decisions for you

1. Approve this design and phases 1–4 (no paid calls).
2. Global context from **one full-text call** (recommended: once per protocol, no conditions asked for)
   versus selected pages only.
3. Semantic retrieval **without an embeddings service for now** (recommended: entities, references, lexical
   search, model-requested retrieval and model consolidation already cover requirement 8.2) versus adding one.
4. Phase 5 live-run budget: approved separately later, using `--plan` numbers.
