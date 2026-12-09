# Step 2 — protocol text → Protocol Brief

Input: `runs/<id>/01_parse.json` = the saved LlamaParse v2 response (no conversion step).
Output: `runs/<id>/handoff/` — what the code-writing step gets.

```
01_parse.json ─► render.py ─► 1 skeleton (STRONG, whole doc) ─► ids: periods, visits, decisions, events, tables
            ├► 2 tables  (STRONG, per schedule table) ─► visits × days × windows, activities × visits
            ├► 3 sweep   (CHEAP, 4-page chunks, parallel) ─► rule records tied to ids
            └► 4 merge A (STRONG) structure ─► merge B1 (STRONG) logic ─► merge B2 (STRONG) conflicts,
                 not_scheduling, dropped skeleton ids (code hands B2 the unused rules + lost skeleton ids)
               5 checks (code) ─► fix-up: targeted edits on parts A and B, applied by code (max 2 rounds)
               6 narrative (STRONG, from brief JSON only) ─► Part A
               7 handoff: brief.json, brief.md (Part A + Part B YAML), blocks.json, decisions.json, report.md
```

## Web UI (upload -> questions -> brief)
```bash
uvicorn server:app --port 8000          # open http://localhost:8000
python tools/demo_server.py runs/bp11_301/01_parse.json   # demo without API keys (fake LLM)
```
Upload a PDF -> watch the stages -> answer the questions (multiple choice, both protocol quotes shown) -> read the brief and download the handoff files. Everything runs locally; the page has no external dependencies.

## Run
```bash
pip install -r requirements.txt
export LLAMA_CLOUD_API_KEY=llx-...
python parse_pdf.py protocol.pdf runs/bp11_301      # step 1: LlamaParse -> runs/bp11_301/01_parse.json + summary
export OPENAI_API_KEY=...   # defaults: MODEL_STRONG=gpt-6.2-sol, MODEL_CHEAP=gpt-6.1-terra
python run_extract.py runs/bp11_301                 # full run (stages checkpointed)
python run_extract.py runs/bp11_301 --redo merge    # after editing prompts/merge_*.md
python eval_gold.py runs/bp11_301/handoff/brief.json gold/BP11-301.brief.json
python resolve.py runs/bp11_301                     # answer open questions (or via the UI), then:
python run_extract.py runs/bp11_301                 # finishes: narrative + handoff with your answers
```

## Timeouts
`LLM_TIMEOUT` (default 600 s) limits each call. A non-streamed call returns nothing until it is done, so this covers the whole answer. Retries happen only in `llm.py`; the OpenAI client's own retries are off. Rate limits and server errors are retried up to 4 times, honouring Retry-After. A timeout is retried once.

## Reviewer questions (before the final output)
`run_extract.py` stops after checks/fix when the brief has open questions (`review_status.json` = `awaiting_review`).
Each comes with a plain `question` and 2-4 `options` (options[0] = recommended). Answer them, then run again:
the narrative and handoff are written WITH the answers as facts (earlier stages are reused, no re-extraction).
- UI via `api.py` (FastAPI router): `GET /protocols/{pid}/status`, `GET .../questions`, `POST .../answers`
  `{"answers": {"C1": {"option": 0}, "C3": {"text": "..."}}}` -> `{pending, ready_to_finish}`, then `POST .../finish`.
- Terminal: `python resolve.py runs/bp11_301`, then `python run_extract.py runs/bp11_301`.
Answers are stored in `50_answers.json` (kept if merge/fix are re-run). After review, the **apply** step makes the brief JSON/YAML agree with the answers: one LLM call proposes targeted edits (e.g. `time_convention.day_zero_exists = false` because of C1), code applies only edits that point at real fields and keep the brief valid, and logs every edit in `handoff/applied_decisions.json`. Changing an answer clears apply/narrative/handoff so they are rewritten.

## LlamaParse settings `render.py` expects
```python
client.parsing.parse(file_id=..., tier="agentic", version="<DATED version, never 'latest'>",
                     cost_optimizer={"enable": True},
                     expand=["items", "markdown", "text", "metadata"])
# save the whole response as runs/<id>/01_parse.json
```
`render.py` reads it directly and: assigns ids `p<page>_b<n>`; skips header/footer; renders tables as HTML (merged cells kept) with the text after the table (footnotes/notes) attached; falls back to page markdown/text for failed or empty pages; renders unknown item types as text; reads every field with defaults (anything may be null); groups table continuations the parser didn't merge (identical/similar header, or repeated "Table N" caption); appends a page's full text as `[p<n>_raw]` when the parser dropped text (coverage < 90%); writes `05_render_report.json` (parser version, warnings, low-coverage pages).

## Files
| File | What |
|---|---|
| `schema.py` | contracts: Skeleton, TableResult, RuleRecord, Brief (= BriefA + BriefB) |
| `prompts/*.md` | one prompt per stage — this is where you tune quality |
| `render.py` | LlamaParse JSON → LLM text (page markers, `[block ids]`, tables + footnotes), with fallbacks and coverage check |
| `llm.py` | one call path: strict structured output, retries, parallel limit, cost log |
| `stages.py` | the 6 LLM stages |
| `apply_decisions.py` | applies the reviewer-driven edits (path syntax: `visits[id=V2].day_to`, `relations[+]`, ...) |
| `checks.py` | free checks: unplaced / misplaced rules, skeleton events+decisions kept or `dropped` with a reason, bad block ids, dangling refs, missing inputs, day/week math |
| `output.py` | Brief → Part B YAML (your format) + brief.md + handoff folder |
| `run_extract.py` | orchestrator with checkpoints (`10_skeleton.json` … `60_narrative.md`) |
| `eval_gold.py` | generated vs gold: visit fields, activity×visit recall/precision, events, inputs, conflicts |
| `gold/` | BP11-301 gold brief (hand-made) |

## Tuning loop
1. Run on BP11-301 → `eval_gold.py`.
2. Missing visit → skeleton/table prompt. Missing rule → sweep prompt. Rule found but not used / misplaced → merge_b1 prompt. Missing conflict (C1) → merge_b2 prompt.
3. `--redo <stage>` re-runs only that stage and later ones.
4. Coder is blocked until every `needs_human` conflict has an `answer` in `handoff/decisions.json`.

## Step 3 — code generation kit (codegen/)
Every handoff also gets the same 2 fixed files: `coder_prompt.md` (generic, no protocol data — the coder reads the brief)
and `check_coverage.py` (reads brief.md + brief.json itself: S-rules, paths, expected dates).
Then give the coding agent the handoff folder and say: "Follow coder_prompt.md."
Check: `python check_coverage.py brief.md brief.json schedule.py` (exit 0 = all rules, paths and dates OK).
