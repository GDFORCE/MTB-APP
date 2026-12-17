Add a protocol checker to the brief pipeline's single test, plus two small fixes the hand runs found.
Do not commit. Make no paid model calls. Keep TMP/TEMP and all output on D: (C: is nearly full).
Save this prompt under docs/ and add it to docs/claude-code-prompts-index.md, as AGENTS.md asks.

## Background
The hand runs on NCT05686928 and NCT02728752 found these weak spots in the testing pipeline:
- The test writer sees the brief and its case wording, so it can copy a brief error. Code written from the
  same brief then passes that wrong test ("same misreading on both sides").
- brief_engine/anchor.py anchor_input_of picks the anchor date input from text scores and ignores the anchor
  visit's own `anchor` field. On NCT05686928, screening_date and day0_date tied ("NOT SETTLED"), although
  V2 has anchor = day0_date.
- A protocol test set aside because the brief lacks an id was not reported in brief_gaps (NCT05686928's
  re-challenge readings test, rule r_p22_1).

## 1. Two fixes (code only)
a) anchor.py: first use the input named by the Day 0 / Day 1 visit's `anchor` field. Use text scores only
   when no visit names one. Add a test where the screening input's note mentions "Day 0".
b) A test set aside only because it needs an id the brief lacks must always appear in brief_gaps
   ("fix the brief, not the code"). Add a test.

## 2. Test writer: works from the brief
Keep the test writer as it is (brief + ids + required cases + protocol pages, never schedule.py), but say
plainly in its prompt that it builds tests from the brief and that a separate checker verifies them against
the protocol.

## 3. Protocol checker (one cheap-model call per test batch, after the tests are written)
- It sees ONLY the protocol pages and the tests (records + expected results). Never the brief.
- For each test it answers one verdict, with a quote:
  - matches, contradicts or not_stated.
- It also answers two coverage questions:
  - Is any date-changing rule in the protocol left without a test? (Code already counts brief and extraction
    cases; the checker adds rules both missed.)
  - Have I missed an important case? Examples: an event at an unusual stage, combinations, window edges,
    missed visits, the same event logged twice, what still happens after drop-out.
  - Each missed case needs a quote of 4+ words on its page and a one-line patient story. Cases without
    a quote are dropped. At most 10, ranked by whether they change dates.
- Code rules (free):
  - every number in an expected date must appear in that test's quote, otherwise the test fails;
  - quotes are checked with ONE quote function everywhere. Today specmethod/reader.quote_problem
    rejects "..." while template_runner.quote_on_page accepts it: make them consistent.
- What happens to each result:
  - contradicts: drop the test and list its brief item as a likely brief error (review + brief_gaps);
  - not_stated: keep the test only if a reviewer answer settles the point, otherwise set it aside and list it;
  - a missed case whose ids the brief has: becomes a required case under the key missed:<slug>, and the test
    writer gets ONE extra round for these cases only (as code_tests.fill_reached does);
  - a missed case needing an id the brief lacks: goes to brief_gaps, not to the tests.
- New tests go into the locked template/protocol_tests.json and template/test.py, so the single test runs
  them like any other: a failure goes into the failure table and on to a fix round, and engine_cli
  recheck reruns them free.
- Settings:
  - a model setting (cheap model by default);
  - BRIEF_PROTOCOL_CHECK=0 turns the checker off;
  - record its timing and cost like the other steps.

## 4. Also fix
fill_reached keeps its once-per-run flag only in memory (docs["reached_round_done"]). A resumed run, and every
restart of a hand run, asks for the extra round again. Persist the flag in template/protocol_tests.json.

## 5. Verify
- Unit tests for every change, run with `cd backend/brief_engine && python -X utf8 -m pytest tests` (TMP on D:).
- Hand-check on the saved runs .tmp/hand-runs/fresh/nct05686928 and nct02728752 with hand_v2.py: answer the
  checker's requests by hand, with no paid calls. Report per protocol:
  - verdicts (matches / contradicts / not_stated);
  - missed cases found and which became tests or brief gaps;
  - whether the single test still passes;
  - the extra tokens and estimated cost (estimate_cost.py).
- Update AGENTS.md (brief-engine bullet) with what changed. Commit nothing.
