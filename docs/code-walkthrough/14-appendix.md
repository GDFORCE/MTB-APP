# Appendix. What this file does not explain line by line

These files are used by the pipeline but were not written for it, or are large and unchanged. Their code is in
`docs/schedule-pipeline-code-2026-12-01.md` (all lines, numbered). One paragraph each:

- **`app/protocol_v3/__main__.py` and `parse.py` (step 1, pages):** opens the PDF (resetting cropped pages), keeps
  each physical page's own text exactly, adds LlamaParse's table layout and the text it reads in pictures and scanned
  pages (marked as LlamaParse's reading), and writes `pages.json` and `protocol.md` (the whole protocol with
  `<!-- Page N -->` markers, which is what every AI request carries). It checks every word of every page reached its
  page section, and stops before any AI call if not. LlamaParse's reply is saved in `llamaparse.json` and reused.
- **`app/protocol_v3/checks.py`:** text normalisation for quote checks: spaces, line breaks, hyphenated line ends,
  typographic quotes and dashes, table markup. Wording, numbers and order are never normalised away.
- **`app/protocol_v3/conditions/sections.py`:** finds headings from four sources (bold or large text, LlamaParse's
  headings, PDF bookmarks confirmed on their page, the printed contents page), keeps the ones whose numbering
  continues, and cuts sections of about 800 to 8,000 tokens. Every character belongs to exactly one section. The
  schedule table stays with its footnotes.
- **`app/protocol_v3/conditions/verify.py`:** `PageIndex` keeps every page's parts (PDF text, table, picture text) in
  normal form; `check` says whether a quote is in one part of one page, and fixes a wrong part, a wrong page or a
  quote over two pages. "..." may join at most 3 pieces of at least 4 words, so distant words cannot be stitched
  together.
- **`app/protocol_v3/conditions/client.py`:** the OpenAI client. It sends the messages with cache breakpoints after
  the shared blocks, asks for the Flex tier (half price, slower) and falls back to Standard when Flex is refused or
  busy, retries with waits (10, 30, 60, 120 s), and turns provider errors into codes (`no_credits`, `auth`,
  `cut_short`…). It records the tier each reply was billed at.
- **`app/protocol_v3/conditions/usage.py`:** reads the provider's token counts and works out the cost from
  `prices.json` (input, cached input, cache writes, output; Flex prices when billed at Flex).
- **The rest of `app/protocol_v3/conditions/run.py` and `requests.py`:** the condition list's own steps: EXTRACT per
  section, REVIEW per section (with one shared list of all condition titles), CONSOLIDATE (duplicates, links,
  conflicts), and its reports. The instructions ci-1 and ci-2 are kept word for word (their hashes are pinned in
  tests); ci-3 is the default.
- **`app/kit/pdf_input.py`:** kit's PDF reader. Used here: `open_pdf`, `schedule_tables`, `link_continued_tables`,
  `mark_word`, `table_marks`, `merge_letter_footnotes` (Part 4).
- **The older flow map (`app/flowmap/draw/`, `check.py`, `follow.py`, `timing.py`…):** stage 4 in the app today. It
  still runs beside the new step 3 and still draws from the condition list.

## The tests

All use a scripted AI (no network, no cost):
- `tests/test_protocol_v3_visits.py` (20): the table reader, the partial-PDF check, a whole stage 2b run, nothing
  dropped or renamed, rebuild with no calls, cached prefix and shared blocks, every check, merging, the condition list
  keeping unlisted values (ci-3), and the theory test (the answer key's own structure forms exactly its 9 paths).
- `tests/test_protocol_v3_schedule.py` (6): the cases, exact offsets only, a wrong program fixed until every case
  passes, the sandbox refusing `import os`, rebuild with no calls, one participant's dates.
- `tests/test_visit_path_score.py` (4): the scorer used to test a real run against the answer key.
- `tests/test_flowmap_pipeline.py`, `tests/test_flowmap_trial_routes.py`: the stages in the one-command pipeline and in
  Add Trial.
