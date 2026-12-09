# Visit and path map (step 2b) — design and build record

1 December 2026. Built at the owner's request: "extract all visits, how they relate, the links between them and
the flows of complete paths", reading the whole protocol (not only the schedule table), with **no hardcoded rule
sets** — where a fixed list does not fit, the AI writes its own and the system keeps it.

**Status:** built and tested with a scripted model (no paid call). Not run live yet: that needs the owner's approval
and OpenAI credit.

## 1. Where it sits

```
Step 1 pages ─► 2 condition list ─► 2b VISITS AND PATHS (new) ─► 3 flow map ─► review
```

`python -m app.flowmap.pipeline` runs it after the condition list (`--no-visits` skips it); Add Trial shows it as
"Mapping every visit and path". The flow map does **not** read it yet (step 3 is next), so a failure here is reported
and the map is still drawn. On its own: `python -m app.protocol_v3.visits <step-1 folder> [--plan | --no-calls]`.

## 2. What it produces (`<step-1>/visits/`)

| Item | What it holds |
|---|---|
| **Visit** `V01` | name and every alias, the AI's own label, time order (`seq`), for everyone or only some, entry/end, timing (counted **from** which visit or event, offset, window, repeat, **until**) exactly as written, mode, table columns, activities (with their condition and table row/group), condition ids, quotes |
| **Event** `E01` | something visits depend on that is not a visit (implant, withdrawal, a result), when it can happen, what is recorded |
| **Branch** `B01` | where participants go different ways: decided at a visit, or any time in a span; options with what each **adds / removes / ends / keeps**, `requires`, and `otherwise` |
| **Link** `L001` | any relationship, described by its parts: `from`, `to`, **`changes`** (when / whether / what / how_many / how, or the AI's own word), the protocol's words, a plain sentence, numbers, `if`; the name is the AI's own label |
| **Path** `P01` | **built by the program**, never the AI: every route from entry to an end through the branch points |
| **Overlay** | events that can happen any time in a span (withdrawal, a neurological change): listed on every path they reach, not multiplied |
| **Unplaced** | anything the AI found that no item can hold, with its quote — kept and shown for review |

Files: `visits.json`, `visits.md` (paths as one flowchart, then every table), `reports/` (problems, open items, the
program's table reading, coverage, labels, quotes, usage).

## 3. How it works

1. **Program, free:** the partial-document check (`app/protocol_v3/document.py`: "Page 51 of 200" → the PDF is part
   of a document; NCT02365467's registry PDF is printed pages 51–100 of 200) and **the program's own table reading**
   (`visits/tables.py`), a second reader only.
2. **FRAME** (one call, whole protocol): every visit, event and branch, numbered once.
3. **DETAIL** per section (the condition list's own sections; parallel): everything the section states — timing,
   anchors, windows, repeats, activities, links, new items — and every condition of the section **accounted for**
   (on an item, or "not about visits" with a reason).
4. **Checks and paths** (program, `visits/paths.py`).
5. **REVIEW** per section: what is missing or wrong, and an answer to every problem the checks raised.
6. **Checks and paths again**, reports.

Every request carries the complete protocol as a cached prefix; the current map, the table reading and every
condition title are a second cached block per stage. Replies are merged in section order, so ids are identical on
every rebuild, and `--no-calls` rebuilds from saved replies for free. The client, cache keys, quote verification and
repair, cut-short splitting and cost accounting are the condition list's, reused.

**The table is not the main source.** The AI reads the whole protocol (synopsis, procedures, follow-up, withdrawal,
footnotes, appendices). The program's table reading exists to compare: a column with no visit or a ✓ not carried is a
problem for review; neither side overrides the other. The reader keeps what a plain grid read loses: **group rows**
("ADDITIONAL PROCEDURES REQUIRED IF A POST-OPERATIVE NEUROLOGICAL CHANGE OCCURS" — a condition) and **footnote numbers
glued to a row name** ("Neurological Evaluation80"). It reads ruled tables only and says so when it found none.

## 4. No closed lists (owner's rule, 2026-12-01)

- Labels, link names and visit kinds are the AI's own words; the examples in the instructions are not a list.
- `changes` has five words the program reads; another word is **kept**, and becomes a `review` item
  (`changes_not_understood`) — never dropped, never turned into "other".
- A detail no field holds goes in `more`; a field the AI invents stays on the item; both are counted in
  `reports/labels.json` so new ones that keep appearing are visible across protocols.
- Paths use **what an option or link changes**, never names, so an unfamiliar label never breaks them.
- **What stays hard, on purpose:** evidence. A quote must be on its page; every number in a timing must be in a
  quote of its item; references must resolve. The AI may invent a new way to **describe** something, never a fact.

**The same fix in the condition list (instructions ci-3, now the default):** before, `conditions/run.py` renamed any
unlisted relation to "other" (136 of 236 NCT02365467 links said nothing), forced unknown modalities to "unstated",
set a missing role to "required" and an unknown status to "identified" (guesses), and dropped any field the shape did
not name. Now every value is kept as written, extra fields go in `more`, and `reports/open-values.json` lists every
value outside the usual lists. ci-1 and ci-2 are kept word for word (hashes pinned in tests), so the saved NCT01852942
(ci-1) and NCT02365467 (ci-2) replies still replay.

## 5. Checks

| Level | Problems |
|---|---|
| **blocking** (the map is not complete) | `reference_unknown`, `anchor_not_an_item`, `anchor_not_stated`, `anchor_cycle`, `repeat_end_not_stated`, `number_not_in_quote`, `no_evidence`, `quote_not_verified`, `no_entry`, `restricted_visit_not_placed`, `whether_link_not_on_a_branch`, `visit_on_no_path`, `option_on_no_path`, `path_without_end`, `table_column_without_visit`, `table_mark_not_carried`, `condition_not_accounted`, `document_is_partial` |
| **review** (a person reads it) | `values_differ` (two sections state different values; both kept), `unplaced_finding`, `changes_not_understood`, `changes_not_stated`, `one_way_branch`, `branch_timing_not_placed`, `everyone_visit_added_by_option`, `event_not_used`, `table_group_not_carried`, `activity_not_marked_in_table`, `condition_unknown`, `too_many_paths` |
| **info** | `id_renamed` (an id the AI made up was taken as new), `no_second_reader` |

Nothing is fixed by guessing: what the protocol does not state stays an open item. A map is **complete** only when
every call succeeded and nothing blocking is left.

## 6. Paths

Everyone's visits are those no option adds (minus visits marked for some participants only). Branches decided at one
visit split the routes; the program follows every option whose `requires` are met, applies adds/removes/ends, and
skips a branch whose decision visit is not on the route. A path ends at an end visit, by an option that ends it, or
at a repeat with a stated end; otherwise `path_without_end`. Branches that can happen any time in a span, and branches
where several options apply together, are overlays. More than 500 combinations stops enumeration and says so.

## 7. Tests and checks run

- `tests/test_protocol_v3_visits.py` (17): a constructed protocol with a ruled table (group row, glued footnote),
  screen failure, withdrawal with an early-termination visit, a neurological-change overlay and an annual repeat with
  a stated end. Covers the table reader, the partial-document check, a whole run (the review fixes a ✓ the detail
  missed), nothing dropped or renamed, rebuild with no calls (identical map), cached prefix and shared blocks, every
  check, merging (conflicts kept, made-up ids renamed, removals marked), and ci-3 (ci-2 hash pinned).
- `tests/test_flowmap_pipeline.py`: the stage runs after a finished list, in the right mode, and never stops the map.
- `tests/test_flowmap_trial_routes.py`: Add Trial shows five stages.
- All flow-map and protocol_v3 tests: 313 passed (the Mongo e2e file needs the local replica set and was not run).
  `test_flowmap_routes.py` was updated for the `patterns` example added on 2026-11-30.
- On real files, no calls: NCT02365467 — the partial PDF is reported; the program reads Table 9-1 (7 visit columns,
  56 marks, the neurological-change group); `--plan` estimates 35 calls + prewarm, **about $1.05 on Flex** (output
  sizes not yet measured). NCT01852942 is refused until its condition list is finished (4 calls missing).

## 7b. The step-2 test (1 December 2026, later)

The owner asked to test whether step 2 captures every condition, visit and relationship and forms every complete
path, with no paid call until the answer key is ready.

- **Answer key:** [nct01852942-visit-path-reference-2026-12-01.json](audits/nct01852942-visit-path-reference-2026-12-01.json),
  readable copy [.md](audits/nct01852942-visit-path-reference-2026-12-01.md): 27 visits, 21 events, 18 branches,
  41 relationships, 7 complete paths, 9 conflicts and 4 things not stated (the protocol states **no visit window**),
  written from the protocol text before any visit output existed. All 119 quotations verified on their pages by the
  program. **Not yet reviewed by the owner.** The if-then conditions keep their own key (94 requirements).
- **Scorer:** `backend/scripts/visit_path_score.py <key> <visits.json> [--conditions <inventory.json> --condition-key
  <reference.json>] [--map overrides.json]`. Matches by quotation overlap first, then names; numbers in names must
  agree ("Month 1" ≠ "Month 12"). Measures visits found, counted-from, activities, invented windows, events, branches,
  overlays, relationships, paths (exact/close/partial/missing), conflicts, and the condition list. Tests
  `tests/test_visit_path_score.py`: a map that says what the key says scores full marks; a missing visit, an invented
  window and a broken path are each counted.
- **Theory test** (the key's own structure, written as the AI is told to, through the program's path builder):
  it first formed **no path at all**. Fixed:
  - a decision before the first visit (a cohort with its own screening) can now be stated, `"decided": {"at": "start"}`,
    and is walked first; before, a branch counted only once its decision visit was on the route, and that visit was
    itself added by the cohort choice;
  - a route that has ended (screen failure) takes no later decision (it used to pick up the MRI visit);
  - routes with the same visits are one path with several `ways` (blinded arms, the two-photon sub-study);
  - `requiresAny` (at least one) beside `requires` (all);
  - an end visit with visits ordered after it is a review item `visits_after_the_end`, not "no end".
  Now it forms exactly the key's 9 distinct paths (7 + the dose-escalation call variants) with no problem
  (`test_the_answer_keys_structure_forms_exactly_its_complete_paths`). vi-1 instructions describe "start" and
  `requiresAny` (no paid reply was made with vi-1, so it was changed in place).

**To run the test (needs approval and credit, about $0.25 + $1 on Flex, estimates):** from `backend/`,
1. `python -m app.protocol_v3.conditions ../.tmp/condition-inventory/nct01852942/step1 --instructions ci-1` (the 4
   missing condition calls);
2. `python -m app.protocol_v3.visits ../.tmp/condition-inventory/nct01852942/step1`;
3. `python scripts/visit_path_score.py ../docs/audits/nct01852942-visit-path-reference-2026-12-01.json
   ../.tmp/condition-inventory/nct01852942/step1/visits/visits.json --conditions
   ../.tmp/condition-inventory/nct01852942/step1/conditions/inventory.json --condition-key
   ../docs/audits/nct01852942-condition-reference-2026-11-27.json`.

## 8. Not done / decisions for the owner

- **A live run.** It needs approval and credit. NCT02365467 is half a protocol, so its map can never be complete; a
  complete protocol is better for judging. NCT01852942 needs its condition list finished first (about $0.25).
- **A reference list** of visits, links and paths for one protocol, checked by the owner, to measure recall.
- **Step 3** does not read the map yet; the flow map still draws from the condition list.
- The program table reader reads ruled tables only.
- No screen shows the map yet (the pipeline writes `visits.md`).
