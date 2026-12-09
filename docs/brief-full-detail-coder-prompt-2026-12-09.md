# The brief describes the protocol in full; the JSON is only an index; the coder works from the text

*Saved 2026-12-09 (owner's prompt, verbatim below). Current prompt for the brief engine.*

## Goal (any protocol, not one case)
A new protocol may have schedule logic no JSON field anticipates (ARENA: one decision asked at
different visits per substudy; the next one will be something else). The pipeline must never lose
logic because it does not fit a field. Principle:
- brief.md = the complete description of the schedule logic, in the protocol's own terms, with
  quotes and pages. Anything that does not fit brief.json goes here in full.
- brief.json = an index (ids, names, links) for code, app and checks. Never the limit.
- The code writer reads brief.md and the protocol pages, uses brief.json for ids, and records where
  the JSON is narrower than, or disagrees with, the text.
- The template returns everything the app needs per patient; the app never decides placement or
  logic from a fixed brief field alone.
- The checks play out every patient path in visit order and fail anything a real patient would hit.
Owner's rules: no closed lists (unknown values/fields kept and counted, never renamed or dropped);
never guess an unstated value; every rule implemented and shown at its visit; walk through every
path before "done". No paid AI runs without asking.

## Step 0 - read and report (file:line)
- What the template request contains today (brief.md? brief.json? protocol text?), sizes on ARENA,
  MDMA, Picankibart.
- Every place the app or server takes logic from a fixed brief.json field (input `stage`, phases,
  events, relations...) instead of the template's per-patient answer.
- What the narrative step (narrative.py, must_name) forces brief.md to cover today.

## Step 1 - brief.md carries everything
- Narrative instructions: describe every piece of schedule logic in full - who, where, when, under
  which path/arm/substudy, what changes - quoting the protocol. Explicitly: "if something does not
  fit the JSON fields, write it here in full; never shorten it to fit".
- Coverage: besides must_name, require for every input where and when it is asked on each path, for
  every visit what dates it, for every event what it changes on each path.
- brief.json: allow an open `more` on every record for whatever the AI could not fit (kept, counted in
  a report, never dropped). Record any change to the vendored brief_extractor in AGENTS.md and
  docs/brief-engine-2026-12-07.md.

## Step 2 - the coder gets everything and verifies
- Template request: brief.md, full brief.json, and the protocol pages any record cites (whole pages,
  page-marked; the whole protocol if within a measured budget - report token counts).
- prompts/template_writer.md: the JSON is an index and may be narrow or wrong; the text wins. Before
  coding, check every input, visit, rule and event against brief.md and the pages.
- schedule.py defines `BRIEF_DISAGREEMENTS = [{item, json_says, text_says, page, quote, used}]` (an
  explicit [] when none). template_runner checks every quote is on its page, lists them in
  status.json, walkthrough.md and the app's template check.
- Whatever the app needs per patient (dates, status, which questions, where, warnings) comes from the
  template's output (inputs_at / inputs_not_needed already exist; add fields the same way when a
  protocol needs them, contract documented in template_writer.md and brief_service.STATUS kept complete).

## Step 3 - the app follows the template
- Server and app take placement and logic from the template's per-patient output; brief.json fields
  only as fallback when the template says nothing. List any screen still reading fixed fields.

## Step 4 - the general check (no protocol-specific code)
- Whole-path walk (already in template_runner simulate): keep it as the main gate; it must fail any
  question that changes a schedule but is never shown on that path, any fixed visit left undated, any
  rule that never acts, any visit counted from something that did not happen.
- Add: every `more` field and every BRIEF_DISAGREEMENTS item is listed "to review".

## Step 5 - tests and proof
- brief_engine tests with a synthetic protocol whose logic does not fit the JSON (e.g. a decision asked
  at different visits per arm, a visit dated from whichever of two events comes first): old pipeline
  shape fails, the new one passes; a disagreement quote not on its page fails.
- backend tests/test_brief_routes.py, frontend npm run test:brief, npx tsc -p tsconfig.brief-check.json.
- engine_cli.py recheck on every saved hand run and trial; table of passed/problems/review. Explain
  any change in result.

## Report
Request contents before vs after, files changed, tests, recheck table, vendored-engine changes,
which trials need re-saving (do not re-save or add patients).
