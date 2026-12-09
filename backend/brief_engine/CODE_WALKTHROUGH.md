# Code walkthrough — brief_extractor

Read in this order: the data flow is `01_parse.json → render.py → stages.py (via llm.py) → checks.py → output.py`, glued by `run_extract.py`. `schema.py` defines every shape that moves between them.

```
01_parse.json ──render.py──► text ──stages.py + llm.py──► Skeleton / TableResult / RuleRecords / Brief
                                                              │
                                     checks.py (free) ◄───────┘──► output.py ──► handoff/brief.md
```

---

## 1. `schema.py` — the shapes of every LLM output

Why it exists: these classes are passed to the OpenAI API as `response_format=`. The API is then **forced** to return JSON with exactly these fields and types. No free text, no missing fields, no invalid YAML. They also double as Python objects (`brief.visits[3].day`).

| Lines | What | Why |
|---|---|---|
| 1–6 | docstring | Notes the two strict-mode rules: no default values, no free-form dict keys. OpenAI strict mode rejects both. |
| 13–16 | `Src` (pages, blocks, rules) | Attached to every fact so you can trace it back to page + text block + sweep rule. This is what makes "was every rule used?" checkable. |
| 20–26 | `ProtocolInfo` | id, title, version, sponsor, design, max duration. The header of the brief. |
| 29–51 | `PeriodStub`, `VisitStub`, `DecisionStub`, `EventStub` | Light "names only" versions used by the skeleton step: just ids + names, no details. |
| 53–60 | `Skeleton` | Output of stage 1: the list of ids everything else attaches to. |
| 64–74 | `TableVisit` | One column of the schedule table: week, day (or day range), window, mode. |
| 77–82 | `ActivityRow` | One row: activity name, optional variant (full/abbreviated, serum/urine), which visits, condition, note. A list of rows instead of a dict because of strict mode. |
| 85–90 | `TableResult` | Output of stage 2. |
| 93–97 | `RuleKind` | Fixed list of rule types (timing, window, condition, event_effect, …) so the sweep can't invent categories. |
| 100–107 | `RuleOut` | What the sweep LLM returns per rule: blocks, kind, applies_to, when, then, changes_dates, new_entity. |
| 110–111 | `SweepOut` | Wrapper: `{"rules": [...]}` (an API response must be an object, not a bare list). |
| 114–116 | `RuleRecord` | `RuleOut` + `rule_id` + `pages`, added by **code** after the call. The LLM never makes up rule ids. |
| — | `ScheduleStub` / `Schedule` | One entry per separate visit schedule ("main" if only one; SSA, SS1… for substudies). Visits and activity rows carry `schedule`; `selected_by` says which input/decision puts a patient on it. |
| 120–237 | `TimeConvention` … `NotScheduling` | One class per section of your brief format: time convention, periods, arms, dosing, visits, activities, relations, decisions, events (with `EffectCase` for "before/after rerandomization"), inputs, conflicts (with `Side` = text + src), not_scheduling. |
| 241–248 | `BriefA` | Structure half (protocol → activities). The first merge call fills it. |
| 251–257 | `BriefB` | Logic half (relations → not_scheduling). The second merge call fills it. |
| 260–261 | `Brief(BriefA, BriefB)` | The full brief = both halves. Split in two so each call's output stays small and focused. |
| 264–265 | `Narrative` | Part A as one markdown string. |

---

## 2. `render.py` — LlamaParse JSON → text the LLM reads

Why it exists: the LLM needs readable text with **page markers** and **block ids**, so every rule it reports can cite `[p38_b12]`. It reads the saved LlamaParse v2 response directly (no conversion step) and is built so that **no text is ever silently dropped**.

| Part | What | Why |
|---|---|---|
| docstring | Required LlamaParse settings + what the file guarantees | Pinned version, `expand=["items","markdown","text","metadata"]` |
| `SKIP_TYPES`, `KNOWN_TYPES`, `SOA_RE` | header/footer are skipped (page boilerplate); known item types; regex that spots "Schedule of Assessments/Activities/Events" captions | |
| `Block`, `Page`, `Doc` | In-memory view: each block has id, page, type, plain `text` (for quote checks) and `rendered` (what the LLM sees) | |
| `_s`, `_by_page` | Read any field safely (null → ""), index each LlamaParse section by `page_number` | LlamaParse may return null for many fields |
| `_list_lines` | Nested lists → `- item` / `1. item` lines with indentation | |
| `_table_plain` | Table as plain text (rows → `a \| b`), for quote checking | |
| `_render_item` | One LlamaParse item → one Block. Heading → `## title [id]`; text → `[id] text`; list → `[id]` + lines; table → `=== TABLE [id] (pages 49-50) ===` + HTML (merged cells kept) + any `parse_concerns`; a table fragment that was merged into an earlier page → a one-line pointer (so the table isn't sent twice); image caption / code / link; **unknown type → rendered from md/value and logged** | Never drop content |
| `load` | Builds the Doc: for each page assigns ids `p<page>_b<n>` in reading order; collects skipped header/footer text; **failed page (`success: false`) or no usable items → falls back to the page markdown, then plain text, as one block, with a warning**; records the parser version and warns if it's missing or "latest" | The 5 safety rules |
| `page_md`, `full_doc` | `=== PAGE n ===` + rendered blocks; the whole document for the skeleton call | |
| `chunks` | 4-page groups with 1-page overlap for the sweep | |
| `_after`, `tables` | Every table (not counting merged fragments) with the 2 blocks before it (caption) and the blocks after it **and after its continuation fragment** up to the next heading/table, which is where footnotes and notes live, since LlamaParse has no footnote type. Plus an `is_soa` guess from the caption | Footnotes reach the table step with their own block ids |
| `block_index` | id → {page, type, text}, used to drop invented ids and for `blocks.json` | |
| `_squash`, `_caption`, `_similar`, `_continuation` | Finds table parts the parser didn't merge: on the next page, skip a repeated "Table N" caption and short stamp lines; if the first real block is a table whose caption repeated or whose header is the same/≥85% similar, it's a continuation | Real cases: BP11 Table 3 (p49→50), APD334 Tables 29 and 32 (footnote pages) |
| `_looks_like_schedule` | Schedule table = ≥10 check marks + a schedule caption or visit-like header | Keeps lists of tables / lab panels out |
| `coverage` | Per page: share of words in LlamaParse's own page text found in our text (spaces removed, so letter-spaced text and table word order don't matter; HTML tag names and stamps ignored) | Makes silent text loss visible |
| `repair` | Pages under 90%: append the full page text as `[p<n>_raw]` so the sweep still reads it | Real case: APD334 p125, where the parser dropped 3 paragraphs |

## 3. `llm.py` — the one place the API is called

Why it exists: ~40 parallel calls need retries, a parallel limit and cost tracking. Writing that once means every stage gets it for free.

| Lines | What | Why |
|---|---|---|
| 17–19 | `STRONG`, `CHEAP`, `MAX_PARALLEL` | Model names and parallelism from environment variables, so you can switch models without editing code. Defaults are placeholders; check the names on your account. |
| 22–25 | `PRICES` | $/1M tokens (input, cached input, output) for the cost log. Update from OpenAI's pricing page. |
| 27–31 | `prompt(name)` | Reads `prompts/<name>.md`. Prompts live in files so you can tune them without touching code. |
| 37–41 | `LLM.__init__` | Async OpenAI client (needed to run the sweep chunks in parallel) + a semaphore capping simultaneous calls at 15, which keeps you under rate limits. |
| 43–47 | `call(...)` signature + messages | `system` = general rules; user message = `prefix` (instructions + skeleton, identical for every sweep call) **then** `payload` (the pages). Same prefix first → OpenAI's automatic prompt cache bills it ~10× cheaper after the first call. |
| 48 | `async with self.sem` | Waits for a free slot if 15 calls are already running. |
| 49–58 | the call | `chat.completions.parse(..., response_format=out)` is the "just call the LLM" line, with the schema attached so the reply comes back as a validated Python object (`msg.parsed`). A refusal raises an error instead of returning garbage. |
| 59–64 | retry | Rate-limit / timeout / connection / 5xx errors → wait 1, 2, 4, 8 s (+ jitter) and retry, up to 4 times. Any other error (bad prompt, bad schema) fails immediately so you see it. |
| 66–74 | `_log` | Writes one line per call to `costs.jsonl`: stage, model, tokens in/cached/out, USD, seconds. That's how you know what each stage costs. |
| 77–88 | `cost_summary` | Totals `costs.jsonl` per stage + overall. Printed at the end of a run. |

---

## 4. `stages.py` — the actual LLM steps

Why it exists: your "just call the LLM", split into steps so nothing gets skimmed. Each function = prepare input → `llm.call` → light post-processing.

| Lines | What | Why |
|---|---|---|
| 13 | `SYSTEM = prompt("system")` | Shared ground rules (use only given text, cite block ids, don't silently pick a reading). |
| 16–19 | `_dump` | Turns models / lists of models into JSON text for the next prompt. |
| 23–26 | **`skeleton`** | 1 call, strong model, whole document → `Skeleton` (ids). |
| 30–32 | `schedule_tables` | Which tables to send: those the skeleton named + those the parser flagged `is_soa`. Union, so one source missing a table doesn't drop it. |
| 35–39 | **`tables`** | One call per schedule table (in parallel): table text + skeleton → `TableResult`. |
| 43–50 | `_page_of` | Page number of a block id (from the index, or parsed from `p38_…`). |
| 53–59 | **`sweep`** setup + calls | Build the prefix once (instructions + skeleton), split the doc into chunks, fire all chunk calls in parallel with the cheap model. |
| 61–66 | post-process: drop invented ids | Only keep block ids that really exist; a rule with no real block is dropped. This is what stops invented quotes. |
| 67–70 | dedupe | Overlapping chunks see the same page twice; same blocks + same kind + same targets = same rule, kept once. |
| 71–75 | assign ids | Code gives each rule `r_p<page>_<n>` and its pages. Stable ids that the merge must account for. |
| 80–82 | **`merge`** input | Merge never sees the PDF, only skeleton + table results + rules (much smaller, and grounded). |
| 83–84 | merge call A | Structure → `BriefA`. |
| 85 | `used_a` | Rule ids already used in A, told to call B so it doesn't have to repeat them. |
| 86–90 | merge call B | Logic + conflicts → `BriefB`, with A as context so ids match. |
| 91 | join | `Brief` = A + B. |
| 94–110 | `used_rule_ids` | Walks any brief and collects every rule id cited in any `src`, plus everything in `not_scheduling`. Used by the checks to find unplaced rules. |
| — | **`fixup`** | Only runs if the checks find fixable errors. Sends the issues, the rules and skeleton entries they name, and the whole brief. Gets back targeted edits (same path syntax as the apply step), which `apply_all` applies one by one; any edit that breaks the brief is rejected. It can repair parts A and B, and may not change an existing conflict's question, options or answer. Log: `45_fix_log.json`, also listed in report.md. |
| 128–132 | **`narrative`** | Part A written from the brief JSON only, so the narrative can't contradict the YAML. |

---

## 5. `checks.py` — free code checks

Why it exists: an LLM output always *looks* complete. This is the only part that tells you what's missing or broken, and it costs nothing.

| Lines | What | Why |
|---|---|---|
| 9 | `FIXABLE` | Issue types the fix-up call is allowed to repair automatically. Everything else goes to the human report. |
| 12–13 | `_issue` | One issue = type, which id, detail, error/warn. |
| 16–26 | `_all_src` | Finds every `src` object anywhere in the brief. |
| 34–40 | check 1 | **Every sweep rule is used or explicitly excluded.** This is the recall guarantee. Also warns on rule ids the merge made up. |
| 42–44 | check 2 | Every cited block id exists in the document. |
| 46–51 | check 3 | No duplicate visit/event/decision/input ids. |
| 53–91 | check 4 | Every reference points to something real: visit anchors, period start/end, arm visits, dosing visits, activity visits, decision visits, event inputs declared in `inputs`, input triggers, the anchor visit. Plus `actual_visit_dates` must exist. A missing input here = the coder would have no way to get that date. |
| 93–104 | check 5 | Every visit the skeleton or table found made it into the brief (catches the merge dropping a visit). |
| — | check 4b | Every visit/activity belongs to a declared schedule; an activity row may not list visits of another schedule; with several schedules each needs a `selected_by` that exists; no empty schedules. |
| 106–121 | check 6 | Day/week arithmetic: with no Day 0, Week w should be Day 7w+1 (Week 2 → Day 15). A mismatch is a warning (some protocols really differ) so you look at it. Windows must be ≥ 0. |

---

## 6. `output.py` — brief JSON → your file format

Why it exists: the LLM outputs strict JSON (reliable); this code converts it into exactly the YAML layout of your hand-made brief. The LLM never writes YAML, so the YAML is always valid.

| Lines | What | Why |
|---|---|---|
| 13–14 | `_pages` | src → `"p49, p51"` (your format shows pages, not block ids). |
| 17–18 | `_clean` | Drops empty/None fields so the YAML stays short. |
| 21–80 | `to_yaml_dict` | Maps each Brief section to your layout: arms as a mapping, visits with `day` as a number or `[from, to]` and `window` as `[-3, 3]`, activities as `name: [visits]` or `name: {full: [...], abbreviated: [...]}` or `{visits, condition}`, relations as `"V1 -> V3: rule"` strings, events with `effect` as text or a case map, conflicts with `a:`/`b:` sides. |
| 83–93 | `_Flow`, `_Dumper`, `ONE_LINE` | Makes visits, periods, inputs, decisions print one item per line `{id: V4, day: 15, ...}` like your file. |
| 96–104 | `to_yaml` | Dumps each section separately with a blank line between them. |
| 107–112 | `to_markdown` | Title + Part A narrative + Part B YAML in a code block = `brief.md`. |
| 115–133 | `write_handoff` | Writes the folder the coder gets: `brief.json` (source of truth), `brief.md`, `blocks.json` (only the cited text blocks), `decisions.json` (one entry per needs-human conflict, `answer: null` for you to fill; it's never overwritten once it exists), `report.md` (remaining issues + what needs your decision). |
| 136–145 | `_iter_src` | Same walker as in checks, used to collect cited blocks. |

---

## 7. `run_extract.py` — runs the steps in order

Why it exists: order + saving each step's result, so a rerun after a prompt edit only pays for what changed.

| Lines | What | Why |
|---|---|---|
| 23–25 | `ORDER`, `FILES` | Stage names and the checkpoint file each one writes (`10_skeleton.json` … `60_narrative.md`). |
| 28–35 | `cached` | If the stage's file exists → load it (no LLM call). Otherwise run it, save, return. `TypeAdapter` turns the JSON back into the right Python objects. |
| 39–42 | load doc | Reads `01_parse.json` through `render.load`, writes `05_render_report.json` (parser version, warnings, low-coverage pages). |
| 41 | skeleton | Must run first (everything else needs its ids). |
| 42–44 | tables + sweep | Don't depend on each other → run at the same time. |
| 45 | merge | Needs both. |
| — | fix loop | Up to 2 rounds: run checks; if there are fixable errors, call `fixup` and apply its edits; repeat. The brief is checkpointed (`45_brief_fixed.json`), and so is the edit log (`45_fix_log.json`). |
| 57 | final checks | For the report. |
| 58 | narrative | From the final brief. |
| 59–60 | handoff + cost summary | Write the output folder and the per-stage costs. |
| 64–75 | `main` | Command line. `--redo merge` deletes the merge checkpoint and everything after it, then reruns. Skeleton/sweep stay cached, so you only pay for merge onward. |

---

## 8. `prompts/*.md` — the instructions (prose, not code)

| File | Read by | Key instruction |
|---|---|---|
| `system.md` | every call | Only the given text; cite block ids; never silently resolve ambiguity. |
| `skeleton.md` | stage 1 | List every visit (incl. phone/ET/EOS), decision and event; assign ids; no details. |
| `table.md` | stage 2 | Columns → visits with day/window; rows → activities; empty cell = not done; merged cells span columns; footnotes → conditions; watch for off-by-one columns. |
| `sweep.md` | stage 3 | Every rule that changes when/whether/what; attach to skeleton ids; cite blocks; when unsure, include it. |
| `merge_a.md` | stage 4a | Build the structure from skeleton + table + rules; enforce day/week consistency. |
| `merge_b1.md` | stage 4b | Relations, decisions, events, inputs. Keep the skeleton's event/decision ids. Cite each rule on the object it is about, never on a broad catch-all. Keep "stops treatment" and "leaves study" apart. |
| `merge_b2.md` | stage 4c | Conflicts (read all rules); `not_scheduling` only for the code-listed unused rules that change nothing; `dropped` (with a reason) for skeleton ids rightly left out. Date-relevant leftovers are left for the fix-up step. |
| `fix_unplaced.md` | fix-up | Return path edits that fix the listed issues: place or move rules, restore lost skeleton ids or drop them with a reason, fix refs. Change nothing else. |
| `narrative.md` | stage 6 | Part A layout, facts from the JSON only. |

---

## 9. Development-only files

| File | Why | Needed in production? |
|---|---|---|
| `eval_gold.py` | Scores a generated brief against your hand-made one: visit fields, activity×visit recall/precision (fuzzy name matching), events/decisions/inputs/conflicts found. | No, but it's how you tell whether a prompt change helped. |
| `gold/make_gold.py`, `gold/BP11-301.brief.json` | Your BP11-301 brief rebuilt as `Brief` JSON. Proved the schema fits your format. | No. |
| `tests/test_render.py` | One test per render safety rule (failed page, missing items, unknown type, nulls, nested lists, multi-page table + footnotes, coverage, chunk overlap). | No. |
| `tests/test_pipeline.py` | Runs the whole pipeline with a fake LLM (zero tokens): end-to-end output, fix loop, free reruns, dedupe, checks. | No. |
| `tools/pypdf_to_llamaparse.py` | Fake LlamaParse response from pypdf, for testing without a LlamaParse key. No tables. | No. |

---

## What you could cut, honestly

- Start without `tables` (stage 2): the sweep also reads the table text. You'd lose some precision on activity × visit.
- Merge A + B could be one call for short protocols.
- The fix loop is optional: without it, the unplaced rules just show up in `report.md` for you to look at.
- The core you can't drop without losing something real: `schema.py` (valid output), `render.py` (block ids), `stages.py` (the calls), `checks.py` (knowing what was missed), `output.py` (your format).
