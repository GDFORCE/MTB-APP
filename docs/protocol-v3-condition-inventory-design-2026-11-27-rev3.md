# Protocol Condition Inventory — design, revision 3 (simplified)

> **Superseded (revision 3).** Kept for history. The current design is
> [protocol-v3-condition-inventory-design-2026-11-27.md](protocol-v3-condition-inventory-design-2026-11-27.md)
> (revision 3.1, full text with prompt caching), written after the
> [caching request](protocol-v3-condition-inventory-caching-request-2026-11-27.md).


27 November 2026. Written after the [simplification request](protocol-v3-condition-inventory-simplification-request-2026-11-27.md).
It keeps the original [requirement](protocol-v3-condition-inventory-requirement-2026-11-27.md)'s goal with a simpler
architecture. [Revision 1](protocol-v3-condition-inventory-design-2026-11-27-rev1.md) (structural division) and
[revision 2](protocol-v3-condition-inventory-design-2026-11-27-rev2.md) (hybrid semantic division) are superseded
and kept for history.

**Status: for approval. Nothing is built and no paid AI call has been made.**

## 1. The problem and the one idea

Today one AI request reads the whole protocol and writes every rule. NCT01852942's live run returned 21 rules in
about 7,700 output tokens; the audit traced 57 situations.

**The fix is to reduce the work per request:** the AI handles one logical section at a time, while still being
able to see the rest of the protocol. Everything else in this design supports that idea.

**Scope:**
- **In:** independent condition identification, consolidation, a completeness review, and programmatic
  quotation checks.
- **Out:** executable rule generation, engine changes, patient inputs and scenarios.

## 2. Flow

```
Step 1 (existing v3 parser) ── pages.json + protocol.md: every page kept exactly, checked in full
   │
   ▼
1  Sections ........ program builds the outline; one small AI call only when the outline is unusable
2  Extraction ...... one AI call per section: "every if/when X happens, Y changes requirement stated here"
                     context: full protocol (small protocols) or referenced + retrieved passages (large ones)
3  Quote check ..... program, on every reply; failed quotations go back once for correction
4  Consolidation ... program merges exact duplicates; one AI pass marks duplicates, links and conflicts
5  Review .......... one AI call per section: what is missing (conditions, actions, cross-section links)?
6  Reports ......... inventory + quotation, duplicates/conflicts, unresolved and coverage reports
```

## 3. Sections (step 1)

**The program builds the outline from what is already available:**
- headings in the PDF text (short lines in a heading font, numbered or not);
- LlamaParse heading items;
- PDF bookmarks, accepted only when the title is found on the stated page;
- the printed contents page.

Bookmarks are never trusted alone: in Syneos several point to page 1.

**A logical section** is a heading with everything under it, at the level that gives sections of about 3–15k
tokens:
- a larger section is split at its subheadings;
- small neighbours under the same parent are joined;
- the Schedule of Activities, with its footnotes and continuation pages, stays one section;
- appendices are sections like any other.

**AI assistance only where necessary.** If the outline is unusable (too few headings for the page count, or
headings not found on their pages), one small AI call gets the list of candidate headings with page numbers and
each page's first lines. It proposes section boundaries using those headings and pages only. This is about 5–10k
tokens in and 1–2k out.

**The program checks that every page belongs to exactly one section** and stops otherwise. Sections that look
unrelated to scheduling (contents, statistics, references) are processed like the rest.

## 4. Extraction (step 2): one section per request

**Request**, in this order, so the shared part can be cached:
1. instructions;
2. context;
3. the target: "Section 8.2 Dose modification, pages 31–34".

**Two context modes.** The mode is chosen by protocol size; the threshold is configurable, default 100k tokens of
protocol text.

| Mode | Used for | Context in each request |
|---|---|---|
| **Full text** | Protocols up to the threshold (NCT01852942 41k, Syneos 78k) | The whole `protocol.md`, with the target section marked. The same protocol text is in every request, so the provider's prompt caching applies. |
| **Retrieval** | Larger protocols (ARENA 167k) | The target section; the protocol outline (headings and pages); the definitions and abbreviations section; every section, table or appendix the target refers to explicitly (`Section 6.4`, `Table 3`, `Appendix 2`, "Schedule of Activities"), resolved by the program; and **passages the AI asks for** |

**Asking for more in retrieval mode.**
- The reply may list what it is missing: "resumption criteria after interruption", or a section name.
- The program finds the passages by heading match, exact phrase, and a simple keyword search over page
  sections. It sends them back in one follow-up request; a second round is possible and the limit is
  configurable.
- Anything still not found stays in the condition as unresolved, with what was searched.
- No embeddings for now.

**What the AI is asked for:**
- **Every requirement whose main statement is in the target section,** of the form "if or when X happens, Y must,
  may, changes or stops", including ones written without if/when: eligibility, thresholds, footnotes,
  flowcharts, durations, investigator decisions.
- **Related instructions from anywhere in the protocol** (exceptions, definitions, actions, timing, reporting),
  cited as supporting quotations with their pages.
- **Each distinct action listed separately,** with must/should/may kept.
- **Branches kept as separate alternatives.**
- **Fields** marked stated / not applicable / not specified / unresolved, and never filled in by assumption.
- **If the section has no such requirement,** a statement saying so, with a reason.

**Output limits.** A reply cut short (detected by the client from `finish_reason`) makes the program split the
section at its subheadings and run it again. Input is token-counted before sending and never cut.

## 5. Inventory entry

Revision 1's schema, kept (its section 5), without block ids, topics or map revisions:

- **Per condition:**
  - `title`, `trigger`, `population`, `period`, `criteria`, `timing`;
  - `actions[]`, each with `role` required or additional, `modality` must, should, may, must_not or may_not,
    affected visits and activities, and evidence;
  - `alternatives[]`, `exceptions[]`;
  - `related[]`: other conditions or supporting passages, with a one-word relation such as `resumes_after`,
    `exception_to`, `reporting_for`, `requires`, `conflicts_with`;
  - `evidence`: one primary quotation, plus supporting quotations, each with page, section and source part
    (PDF text, table, diagram, scanned text);
  - `status`: identified, ambiguous or unresolved;
  - `unresolved[]`;
  - `provenance`: section, call and stage.
- **Field states:** each descriptive field is stated (needs text and evidence), not applicable, not specified, or
  unresolved.

A JSON Schema file is written in phase 1.

## 6. Quotation check (step 3, program)

Revision 1's verifier (its section 6):
- the page exists;
- the quotation is on that page in the stated source part, after controlled normalization only (whitespace,
  line breaks, hyphenated line ends, typographic quotes and dashes, table markup);
- "..." may join at most 3 pieces of at least 4 words on one page;
- wrong page, a quotation spanning two pages, and not found are sent back once for correction, and recorded;
- whatever still fails is kept, marked, and reported. A condition needs one verified quotation to count as
  identified.
- diagram relations are marked as interpreted, and scanned text as reading-dependent;
- physical and printed page numbers are kept apart.

## 7. Consolidation (step 4)

1. **Program:**
   - conditions with the same primary quotation on the same page are merged, keeping every source and section;
   - conditions are grouped by section and by the pages they cite, to make small batches.
2. **AI, one call for a small protocol, a few for a large one.** It gets every condition in compact form
   (title, trigger, actions, primary quotation and page). It returns duplicates with a reason, related pairs with
   a relation word, and conflicts citing both passages.
3. **Program applies:**
   - a merge only with a stated reason;
   - no condition and no action is deleted;
   - section results stay on disk unchanged;
   - each condition keeps a short history of what consolidation changed.

## 8. Completeness review (step 5)

**One AI call per section** (small sections can be batched), in the same context mode as extraction. It gets the
section's text, the consolidated conditions that cite it, and the titles of all other conditions. It is asked
what is missing:
- conditions the section states but the inventory lacks;
- actions or branches missing from existing conditions;
- cross-section relationships not yet recorded.

Each finding needs a quotation, which the program verifies. Findings are added with provenance "review", and
their count is reported, since it is itself a measure of what extraction missed.

The review is per section, not one review of everything, because one review of the whole protocol would recreate
the original overload.

## 9. Outputs (step 6)

| File | Contents |
|---|---|
| `sections.json` | The section map: every page's section, and whether AI assistance was used |
| `sections/<id>.json` | Request manifest, raw reply, parsed conditions, retrieval requests and results |
| `inventory.json`, `inventory.md` | The consolidated inventory |
| `reports/quotes.json` | Every quotation and its check result |
| `reports/duplicates-conflicts.json` | Merges with reasons, conflicts |
| `reports/unresolved.json` | Unresolved fields, references and needs |
| `reports/coverage.json` | Every page's section; every section's outcome (conditions found, none with reason, failed, split); review findings per section; calls and tokens |

The coverage report states that full page coverage and verified quotations do not prove nothing was missed.

## 10. Test plan

**A. Without AI (deterministic, free):**
- Section map on generated PDFs: numbered and unnumbered headings, broken bookmarks, appendices, every page
  once, and the AI-assist path triggered by an unusable outline (scripted reply).
- Request building: full mode carries the whole text and the target marker; retrieval mode carries referenced
  sections, definitions and the outline; follow-up retrieval finds the asked-for passage.
- Quotation checker: wrong page, invented quotation, cross-page quotation, "..." limits, diagram and scanned
  sources.
- Consolidation bookkeeping: merges only with reasons, nothing deleted, history kept.
- A cut-short reply leads to a split and rerun.
- Replay of saved replies.

**B. Scripted end-to-end.** A generated protocol with the requirement's relevant situations, run with saved
replies, so it is free. It checks:
- condition and action in the same section, and in different sections;
- explicit reference;
- footnote and appendix exceptions;
- the same condition in two sections;
- different populations;
- a condition across two pages;
- missing context left unresolved;
- review findings added.

These prove the plumbing, not the AI's judgment.

**C. NCT01852942 measurement.** This needs your approval for the paid calls.
- **Reference set**, built offline by reading the pages and reviewed by you before use:
  - reference requirements from the 57 audited situations (many-to-many: one situation is not one
    condition), each with its actions and a verbatim quotation and page;
  - the **cross-section relationships** between them, for example interrupt ↔ resume ↔ report.
- **Metrics:**
  - **Condition identification accuracy:** recall of reference requirements; precision, with extra
    findings reviewed as real or wrong.
  - **Action completeness:** for matched conditions, the share of their reference actions captured, with
    modality.
  - **Cross-section relationship accuracy:** the share of reference relationships present as related
    conditions or supporting quotations.
  - Source accuracy (verified quotations, wrong pages), merged requirements, duplicates, and what the review
    added.
- **Runs:**
  - full-text mode, twice, to see run-to-run variation;
  - retrieval mode, forced, once. This shows whether retrieval mode loses anything before ARENA relies on it.
- **Baseline:** the existing v3 run's 21 rules, scored on the same reference set.
- **Matching** uses evidence overlap (same page and passage) plus trigger and action agreement. Borderline cases
  are judged by hand without knowing which run produced them.
- The NCT01852942 PDF is not on this machine (it is public on ClinicalTrials.gov). Step 1 with LlamaParse is
  paid (small); without it, it is free but loses table layout and diagram readings.

## 11. Estimated AI usage

Assumptions:
- sections ≈ NCT01852942 11 / Syneos 16 / ARENA 30;
- extraction output about 6k tokens per section, review output about 2k;
- half of the retrieval-mode sections need one follow-up;
- a quotation repair for about 25% of sections;
- consolidation of 1, 2 and 3 calls.

| Protocol (mode) | Calls | Input tokens | Of which repeated protocol text (cacheable) | Output tokens |
|---|---:|---:|---:|---:|
| NCT01852942 (full text) | 11 + 3 + 1 + 11 ≈ **26** | ~1.15M | ~0.9M | ~0.1M |
| NCT01852942 (retrieval, forced) | 11 + 6 + 3 + 1 + 11 ≈ **32** | ~0.75M | ~0.1M | ~0.1M |
| Syneos (full text) | 16 + 4 + 2 + 16 ≈ **38** | ~2.9M | ~2.5M | ~0.15M |
| ARENA (retrieval) | 30 + 15 + 8 + 3 + 30 ≈ **86** | ~2.1M | ~0.2M | ~0.3M |

- **The NCT01852942 test** (full text twice and retrieval once) is about **84 calls, about 3.0M input tokens**
  (about 1.9M of it repeated protocol text) and **about 0.3M output tokens**.
- For comparison, revision 2's benchmark was about 14M input tokens, and today's v3 run on NCT01852942 was 8 calls
  of about 60k each.
- **Cost:** prices are not recorded in the repo; apply the current rate for the configured model (`gpt-6-sol`).
- **Exact numbers before spending anything:** `--plan` prints every request and its exact token count, with no
  API call. Every real run logs usage per call.

## 12. Implementation plan

| Phase | Content | Paid calls |
|---|---|---|
| 1 | Inventory schema; section map with the AI-assist path; quotation checker; request builder for both modes; `--plan`; tests A | None |
| 2 | Extraction, retrieval follow-ups, consolidation, review and reports, with scripted replies; replay; tests B | None |
| 3 | NCT01852942 reference set (offline), scoring script, blind adjudication sheet; step 1 on the NCT01852942 PDF | None (LlamaParse on that PDF is paid, or text only) |
| 4 | NCT01852942 runs (section 10C); results report; decide what, if anything, to add | **Needs approval** (about 3.0M input tokens) |

Code goes in `backend/app/protocol_v3/conditions/`, about 6 modules:
- sections;
- requests and retrieval;
- extraction;
- consolidation;
- review;
- the verifier.

It runs as `python -m app.protocol_v3.conditions <step-1 folder> [--mode auto|full|retrieval] [--plan] [--replay]`.
Reused:
- `pages.json` and `protocol.md`;
- `checks.normalize` and quote search;
- the pipeline's repair loop, call saving and replay;
- `OpenAIKitClient` (detects too-large prompts and cut-short replies; add usage logging);
- `tiktoken` (add to `requirements.txt`).

Existing v3 tests keep passing.

## 13. Complexity left out until a test shows it is needed

| Left out | Added only if NCT01852942 (or Syneos/ARENA) shows |
|---|---|
| Embeddings | Retrieval mode misses relationships that full-text mode finds |
| A semantic topic map / exhaustive block assignment | Section-wise extraction misses topics spread across sections, beyond what the review recovers |
| A second, independent look at sections reported empty | Missed conditions concentrate in sections the AI called empty |
| A dependency graph | Consolidation loses or wrongly merges related requirements |
| Re-running sections when later information changes them | The review finds exceptions that should have changed earlier conditions and the related links do not carry them |
| AI-designed sections on every protocol | The program's outline produces sections that split requirements |

## 14. Decisions for you

1. Approve revision 3 and phases 1–3 (no paid AI calls).
2. The full-text threshold of 100k tokens (NCT01852942 and Syneos in full-text mode, ARENA in retrieval mode), and
   one forced retrieval-mode run on NCT01852942 to check that mode.
3. The NCT01852942 PDF: step 1 with LlamaParse (paid, small) or text only.
4. The phase 4 budget: approve later from `--plan` numbers (estimate about 84 calls, about 3.0M input tokens).
