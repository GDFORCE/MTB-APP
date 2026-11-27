# Protocol Condition Inventory — design, revision 3.1 (full text with prompt caching)

27 November 2026. Revision 3 ([kept](protocol-v3-condition-inventory-design-2026-11-27-rev3.md)), amended by the
[caching request](protocol-v3-condition-inventory-caching-request-2026-11-27.md). Earlier direction:
[requirement](protocol-v3-condition-inventory-requirement-2026-11-27.md),
[simplification request](protocol-v3-condition-inventory-simplification-request-2026-11-27.md). Superseded and kept:
[revision 1](protocol-v3-condition-inventory-design-2026-11-27-rev1.md),
[revision 2](protocol-v3-condition-inventory-design-2026-11-27-rev2.md).

**Status: for approval. Nothing is built and no paid AI call has been made.**

**What changed from revision 3:**
- **Full text is the default and the only mode built now.** Every request carries the complete protocol as a
  cached, byte-identical prefix, and the section-specific instructions come last.
- **The size limit is configurable.** It is set from the provider's pricing boundary, not a fixed 100k tokens.
- **ARENA is tested in full-text mode** for accuracy and cost.
- **Retrieval mode is deferred** until a test shows it is needed.
- **Every call records** cached, uncached and cache-write tokens, output tokens and cost.

## 1. The problem and the one idea

Today one AI request reads the whole protocol and writes every rule. NCT01852942's live run returned 21 rules in
about 7,700 output tokens; the audit traced 57 situations.

**The fix is to reduce the work per request:** the AI handles one logical section at a time while seeing the
complete protocol. Prompt caching makes the repeated protocol cheap.

**Scope:**
- **In:** section-wise condition identification, consolidation, a completeness review and programmatic quotation
  checks.
- **Out:** executable rule generation, engine changes, patient inputs and scenarios.

## 2. Flow

```
Step 1 (existing v3 parser) ── pages.json + protocol.md: every page kept exactly, checked in full
   │
   ▼
1  Sections ........ program builds the outline; one small AI call only when the outline is unusable
2  Prewarm ......... the shared prefix (instructions + complete protocol) is written to the cache once
3  Extraction ...... one call per section: same cached prefix + "extract from section S" at the end
4  Quote check ..... program, on every reply; failed quotations go back once (same prefix)
5  Consolidation ... program merges exact duplicates; one AI pass marks duplicates, links, conflicts (same prefix)
6  Review .......... one call per section: what is missing? (same prefix)
7  Reports ......... inventory, quotations, duplicates/conflicts, unresolved, coverage, usage and cost
```

## 3. Sections

Unchanged from revision 3:
- **The program builds the outline** from four sources: headings in the PDF text, LlamaParse headings,
  bookmarks confirmed on their page, and the printed contents page.
- **A logical section** is a heading with everything under it, at the level giving roughly 3–15k tokens. A
  larger section is split at its subheadings, and small neighbours under one parent are joined. The Schedule of
  Activities stays one section with its footnotes and continuation pages. Appendices are sections like any other.
- **One small AI call only when the outline is unusable.** It gets the candidate headings, page numbers and each
  page's first lines.
- **Every page belongs to exactly one section,** which the program checks.

## 4. Requests built for caching

**Layout** (Responses API; reusable instructions in a `developer` message, not the top-level `instructions`
field, which the provider bills uncached on every request):

| Position | Content | Identical across the run? |
|---|---|---|
| 1 | `developer` message: the common instructions for **every** task in this stage (extraction, quotation repair, consolidation, review), the inventory schema, field rules, quotation rules | Yes, versioned text, no dates or ids |
| 2 | `user` message: the complete `protocol.md`, exactly as step 1 wrote it | Yes |
| *(cache breakpoint)* | | |
| 3 | `user` message: the task and its inputs. Extraction: "TARGET: section S07 *Dose modification*, pages 31–34" plus a copy of the target section's text. Repair: the failed quotations and their pages. Consolidation: the conditions in compact form. Review: the section's conditions and the titles of all others | No, varies per call |

**Keeping the prefix identical:**
- The program computes a SHA-256 of messages 1 and 2 for every call and refuses to send a call whose prefix
  differs within a run.
- All calls in a run use the same model, reasoning effort and output format (`json_object`).
- The task-specific output shapes are described in message 1, so the per-task request format never differs.

**The target-section copy** at the end (about 2–8k uncached tokens) puts the focus text next to the instruction.
This helps on long inputs. Quotations still cite the protocol pages, and the copy is checked against
`pages.json`. It is configurable (default on).

**Prewarm, then fan out:**
1. Each run first writes the cache once (`prompt_cache_options.prewarm`, billed at the cache-write rate).
2. Then the section calls run in parallel: default 4 at a time, at most 10 per minute. The provider notes that
   traffic above 15 requests per minute can be routed to other machines and miss the cache.
3. Retention defaults to the 12-hour cache (`prompt_cache_options.ttl: "12h"`), so the run, its quotation
   repairs, review and any rerun the same day reuse one write. A 30-minute cache is configurable.

**To confirm in phase 1, for free:**
- The installed OpenAI SDK (2.30.0) has none of `prompt_cache_options`, `cache_write_tokens` or prewarm, so
  phase 1 upgrades it, pinned in `requirements.txt`.
- The exact parameter and usage-field names come from the provider's guide (part of it was read only in
  summary), so they are checked against the upgraded SDK's types before any paid call.
- If a parameter is unavailable, the run falls back to implicit caching (breakpoints at message ends), which needs
  no parameter.

## 5. Size limit, configurable

The limit is set by the provider's pricing and input limits for `gpt-6-sol`, from the model and pricing pages
read on 27 November 2026:
- **Up to 272K input tokens per request:** standard rates.
- **Above 272K:** the whole request costs 2× input and cache rates and 1.5× output.
- **Maximum input:** 922K tokens. Maximum output: 128K.

**Settings:**

| Setting | Default | Meaning |
|---|---|---|
| `full_text_max_tokens` | 255,000 | Protocol text up to this size runs in full-text mode at standard rates. It leaves room for about 8k of common instructions and 9k of per-call input under 272K. Above it, the run stops with a clear message, never a silent cut. |
| `allow_long_context` | off | When on, full text is used up to the model's input limit (922K minus instructions, per-call input and margin), at long-context rates. `--plan` shows the cost first. |

At these defaults NCT01852942 (41k tokens), Syneos (78k) and ARENA (167k) all run in full-text mode at standard
rates. A protocol above the limit with `allow_long_context` off would need retrieval mode, which is not built in
this stage (section 13).

## 6. Extraction, quotation check, consolidation, review

As in revision 3, with every call on the shared prefix.

**Extraction asks for:**
- every requirement whose main statement is in the target section ("if or when X happens, Y must, may, changes
  or stops"), including those written without if/when;
- related instructions from anywhere in the protocol, as supporting quotations with pages;
- each action separately with must/should/may;
- branches as alternatives;
- fields marked stated / not applicable / not specified / unresolved, never filled in by assumption;
- a "no requirement" statement with a reason when the section has none.

A cut-short reply leads to the section being split and run again.

**Inventory entry:** revision 3, section 5 (revision 1's schema without block ids or topics). That is:
- trigger, population, period, criteria, timing;
- actions with role and modality;
- alternatives, exceptions;
- related (one-word relation);
- evidence (primary and supporting quotations with page, section and source part);
- status, unresolved, provenance.

**Quotation check (program):**
- the page exists;
- the quotation is on it in the stated source part, after controlled normalization only;
- "..." joins at most 3 pieces of 4 or more words;
- wrong page, spanning pages and not found go back once for correction (same prefix) and are recorded;
- whatever still fails is kept, marked and reported;
- diagram relations are marked as interpreted;
- physical and printed page numbers are kept apart.

**Consolidation:**
- the program merges conditions with the same primary quotation on the same page;
- one AI call (more for a large protocol), on the same prefix so the protocol stays visible, marks duplicates
  with reasons, related pairs and conflicts;
- merges need a stated reason, nothing is deleted, and section results stay on disk.

**Completeness review:** one call per section asks what is missing: conditions, actions, branches, cross-section
relationships. Findings need verified quotations, are added with provenance "review", and are counted.

## 7. Usage and cost recording

**Per call**, written to `reports/usage.json` and summarized in the run report:

| Field | Source |
|---|---|
| call id, stage, section, attempt, model, reasoning effort, cache TTL, prefix SHA-256, local prefix token count | program |
| input tokens | `usage.input_tokens` |
| cached tokens (read from cache) | `usage.input_tokens_details.cached_tokens` |
| cache-write tokens | `usage.input_tokens_details.cache_write_tokens` |
| uncached tokens | input − cached − cache-write |
| output tokens, of which reasoning | `usage.output_tokens`, `usage.output_tokens_details.reasoning_tokens` |
| long-context request (input > 272K) | program, from input tokens |
| cost: uncached, cache read, cache write, output, total | program, from the price table |
| latency | program |

**Price table** `backend/app/protocol_v3/conditions/prices.json` holds, per model, the rates for uncached input,
cached input, cache write (30m and 12h), and output, each for standard and long context, plus the source URLs and
the date read. The provider's guide says these rates are not additive: each input token is billed once, at
uncached, cached or cache-write rate.

| `gpt-6-sol` per 1M tokens (27 Nov 2026) | Input | Cached | Write 30m | Write 12h | Output |
|---|---:|---:|---:|---:|---:|
| Standard, ≤ 272K | $2.00 | $0.20 | $2.50 | $5.00 | $10.00 |
| Standard, > 272K | $4.00 | $0.40 | $5.00 | $10.00 | $15.00 |

A model missing from the table gets cost "unknown", never a guess.

**Run summary:**
- totals per stage and for the run;
- **cache hit rate** (cached ÷ input on calls after the prewarm);
- the number of cache writes;
- `--plan`'s estimate next to the actual figures.

A run whose hit rate falls below a configurable floor (default 80%) is flagged in the report.

## 8. Is full-text mode accurate and economical for ARENA?

**Economics, estimated now** (standard rates; requests stay under 272K). Assumptions:
- common instructions about 8k tokens;
- per-call input about 6–8k (task plus target copy);
- outputs: extraction 6k, review 2k, repair 1.5k, consolidation 8k tokens;
- one 12-hour cache write per run;
- sections ≈ NCT01852942 11 / Syneos 16 / ARENA 30;
- NCT01852942 after the new step 1 is assumed to be about 60k tokens, up from the 41k of its old
  LlamaParse-only markdown.

| Protocol | Calls | Cache write | Cached reads | Uncached | Output | Estimated cost |
|---|---:|---:|---:|---:|---:|---:|
| NCT01852942 | 26 | 60k → $0.30 | 1.5M → $0.30 | 0.16M → $0.31 | 0.10M → $1.00 | **≈ $1.9** |
| Syneos | 38 | 86k → $0.43 | 3.2M → $0.64 | 0.27M → $0.53 | 0.15M → $1.50 | **≈ $3.1** |
| ARENA | 71 | 175k → $0.88 | 12.3M → $2.45 | 0.57M → $1.14 | 0.28M → $2.80 | **≈ $7.3** |

**Comparisons for ARENA:**
- the same 71 calls **without** caching: about 13M uncached input, about $29;
- revision 3's retrieval mode: about 2.1M uncached input plus 0.3M output, about $7.

So on these estimates, full text with caching costs about the same as retrieval for ARENA and keeps the
complete protocol in every request.

**Caveat on output:** these output figures exclude **reasoning tokens**, which are billed as output.
`gpt-6-sol` reasons at medium effort by default. Reasoning could double or triple the output line; the NCT01852942
runs measure it before ARENA runs.

**Accuracy** is what caching cannot settle. ARENA requests are about 185k tokens, and models can attend less
well to the middle of long inputs. It is measured, not assumed (section 9):
- recall by **page position** of the requirement (first, middle and last third of the protocol);
- relationship accuracy by **distance** between linked passages (under 20 pages, 20–80, over 80);
- the same metrics on NCT01852942, whose requests are about 70k tokens, for comparison.

A clear drop for the middle third or for distant links is the specific deficiency that would justify retrieval
or another change (section 13).

## 9. Test plan

**A. Without AI (deterministic, free):**
- section map;
- request builder: prefix byte-identical across tasks, task last, prefix-hash check, target copy;
- `--plan` token counts and cost from the price table;
- usage capture and cost arithmetic with a fake client returning provider-shaped usage (cached, write, reasoning);
- hit-rate flag;
- quotation checker;
- consolidation bookkeeping;
- cut-short split;
- replay.

**B. Scripted end-to-end** on a generated protocol with saved replies, so it is free. It covers:
- condition and action in the same and in different sections;
- explicit reference;
- footnote and appendix exceptions;
- the same condition in two sections;
- different populations;
- a condition across pages;
- missing information left unresolved;
- review findings;
- wrong-page and invented quotations.

These prove the plumbing, not the AI's judgment.

**C. Measurement.** Paid; needs your approval.

- **NCT01852942 reference set** (offline, you review it): reference requirements from the 57 audited situations,
  many-to-many. Each has its actions, verbatim quotations and pages, and the cross-section relationships between
  them.
- **ARENA reference set** (offline, you review it): the 19 corpus requirements (`prototypes/cbs/corpus/cases/10_arena.py`)
  plus new ones chosen to **cover the first, middle and last third of the protocol** and several long-distance
  relationships. That is about 50–60 requirements, so position and distance effects can be seen.
- **Runs:**
  - NCT01852942 full text twice, to see run-to-run variation;
  - ARENA full text once.
- **Metrics:**
  - **condition identification accuracy** (recall; precision with extra findings reviewed);
  - **action completeness** (share of reference actions captured, with modality);
  - **cross-section relationship accuracy** (share of reference relationships present);
  - source accuracy;
  - merged requirements;
  - duplicates;
  - review additions;
  - recall by page position and relationship distance;
  - actual cached, uncached and cache-write tokens, output and reasoning tokens, cost per run.
- **Baseline:** the existing v3 run's 21 rules on the NCT01852942 reference set.
- **Matching** uses evidence overlap plus trigger and action agreement. Borderline cases are judged by hand without
  knowing which run produced them.
- The NCT01852942 PDF is public on ClinicalTrials.gov and not on this machine. Step 1 with LlamaParse is paid
  (small); text only is free but loses table layout and diagram readings.

## 10. Estimated usage for the measurement

| Run | Calls | Estimated cost (excl. reasoning) |
|---|---:|---:|
| NCT01852942 full text × 2 | ~52 | ≈ $3.8 |
| ARENA full text × 1 | ~71 | ≈ $7.3 |
| **Total** | **~123** | **≈ $11** (plus reasoning tokens, measured on the first NCT01852942 run) |

Syneos later: about $3.1 per run. Batch or Flex processing (50% of standard rates) could halve later runs. It is
not used now, because the run waits longer and cache behaviour there is not verified. `--plan` gives exact
figures before any paid call, and the report shows actual against plan.

## 11. Implementation plan

| Phase | Content | Paid calls |
|---|---|---|
| 1 | OpenAI SDK upgrade and a Responses-API client with usage capture (tested with a fake); price table; inventory schema; section map; request builder with identical prefix and hash check; quotation checker; `--plan` with cost; tests A | None |
| 2 | Prewarm and fan-out, extraction, quotation repair, consolidation, review, reports (including usage and cost) with scripted replies; replay; tests B | None |
| 3 | NCT01852942 and ARENA reference sets (offline); scoring script with position and distance breakdowns; blind adjudication sheet; step 1 on the NCT01852942 PDF | None (LlamaParse on that PDF is paid, or text only) |
| 4 | NCT01852942 × 2, then ARENA × 1; results report with actual usage and cost; decide what, if anything, to add | **Needs approval** (≈ $11 plus reasoning) |

Code goes in `backend/app/protocol_v3/conditions/`, about 6 modules:
- sections;
- request building and caching;
- the client and usage;
- extraction and review;
- consolidation;
- the verifier.

It runs as `python -m app.protocol_v3.conditions <step-1 folder> [--plan] [--replay] [--full-text-max-tokens N]
[--allow-long-context] [--cache-ttl 30m|12h]`. Existing v3 tests keep passing. The kit's `OpenAIKitClient`
(Chat Completions) is not changed; this stage gets its own small client.

## 12. Risks specific to caching

| Risk | Handling |
|---|---|
| Prefix differs by one byte, so every call misses | Prefix hash checked per call; hit rate reported and flagged below the floor |
| Parallel calls before the cache exists each pay a write | Prewarm first, then fan out |
| Cache evicted mid-run | 12h retention; writes counted per run; a rerun shows as an extra write |
| Requests cross 272K and switch to long-context rates | `full_text_max_tokens` keeps them under; the long-context flag is recorded per call |
| Long input lowers accuracy on large protocols | Target copy at the end; ARENA measured by position and distance |
| Caching parameters differ from the guide | Verified against the upgraded SDK before any paid call; implicit caching as fallback |

## 13. Complexity left out until a test shows it is needed

| Left out | Added only if testing shows |
|---|---|
| Retrieval mode | A protocol exceeds the full-text limit, or ARENA loses accuracy for middle-third requirements or distant links |
| Embeddings | Retrieval is built and misses relationships that full text finds |
| A semantic topic map / block assignment | Section-wise extraction misses topics spread across sections, beyond what the review recovers |
| A second look at sections reported empty | Missed conditions concentrate in sections the AI called empty |
| A dependency graph | Consolidation loses or wrongly merges related requirements |
| Re-running sections after later findings | The review finds exceptions that should have changed earlier conditions |
| AI-designed sections on every protocol | The program's outline produces sections that split requirements |

## 14. Decisions for you

1. Approve revision 3.1 and phases 1–3 (no paid AI calls). This includes upgrading the OpenAI SDK for this stage
   only.
2. Defaults:
   - full-text limit 255k tokens, so requests stay under the 272K pricing boundary;
   - long context off;
   - 12-hour cache;
   - target-section copy on;
   - 4 parallel calls, at most 10 per minute.
3. The NCT01852942 PDF: step 1 with LlamaParse (paid, small) or text only.
4. Phase 4 budget: about $11 plus reasoning tokens for NCT01852942 × 2 and ARENA × 1. Approve later from
   `--plan` figures.
