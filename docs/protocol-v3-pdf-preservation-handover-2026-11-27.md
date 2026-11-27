# Protocol v3 PDF preservation handover

Updated 27 November 2026. The PDF preservation experiment passed on S‑100 ARENA and S‑103 Syneos Health. The next implementation decision is how to move the tested page-by-page approach into the standalone v3 CLI.

## Status update, 27 November 2026 (later the same day)

The preservation approach is now in the v3 code, written generically (no protocol-specific checks). `backend/app/protocol_v3/parse.py` keeps one record per physical page: the PDF's own text exactly, plus LlamaParse's table layout, diagram readings and text inside pictures or scanned pages, each labelled as LlamaParse's reading. The markdown is built from those records and `check_delivery` confirms every word of every page reached its section. The CLI caches the LlamaParse reply (`llamaparse.json`), writes `source.pdf`, `pages.json`, `page-images/` and `protocol.md`, and stops before any model call if a page is incomplete. Unreadable pages become blocking open items. New calls ask LlamaParse not to merge continued tables.

Verified on both PDFs from their saved LlamaParse replies (`--llamaparse-json ... --pages-only`), checked by a separate script with two PDF readers: 100 of 100 and 191 of 191 pages delivered in full, page 64's two Syneos sentences in page 64's section. The change also adds diagrams the earlier experiment dropped: Syneos page 33, and ARENA pages 5, 34, 36, 38, 39, 42, 128, 183 (dose action by adverse-event grade) and 184 (PML work-up). First-pass prompt size is now about 94k tokens (Syneos) and 183k (ARENA). Tests: `tests/test_protocol_v3_parse.py` (13), with the other v3 tests 53 passing. Still untested: a live LlamaParse call with the new options, a real scanned PDF, and a live v3 model run. The app's kit upload path was checked separately and already sends every page's text (it misses text inside pictures).

The sections below describe the state before this update.

## Current code

- The Add Trial and amendment upload screens call the kit route `/api/kit/analyze`. The standalone v3 CLI uses LlamaParse to create `protocol.md` and runs four model passes in order: frame, activities, rules, coverage. It accepts a prepared Markdown file directly.
- The active branch at the checkpoint was `kit/protocol-rules` at `876401a`. The v3 package and schemas were already present locally. The preservation experiment used scratch scripts and artifacts in `.tmp/protocol-preservation-test/`.
- The app upload route and standalone v3 parser still use their existing implementations in this checkout. The tested preservation changes are confined to the scratch experiment.

## Verified results

| Protocol | Embedded-text pages preserved exactly in JSON and generated Markdown | Empty bodies in LlamaParse Markdown |
| --- | ---: | ---: |
| S‑100 ARENA | 191 of 191 | 16 |
| S‑103 Syneos Health | 100 of 100 | 11 |

Both archived PDF copies matched the originals byte for byte. Every empty provider Markdown body had text in the original PDF and in LlamaParse's plain-text view. The generated Markdown preserved that text under the original page number.

For S‑103, LlamaParse merged page 64 into page 63 with `merge_continued_tables` enabled. Its structured table output reported a layout disagreement, and page 64's confidence was `1.0`. Its plain text and the generated Markdown retained the 20-week reporting period and associated 24-hour deadline. The original run also showed that interpreting a diagram can introduce errors. The flowchart produced from page 33 contained a duplicate unconnected node.

Artifacts are local and Git-ignored. Use the [ARENA verification](../.tmp/protocol-preservation-test/s100/verification.json) and [generated Markdown](../.tmp/protocol-preservation-test/s100/page-text.md), plus the [Syneos verification](../.tmp/protocol-preservation-test/s103/verification.json) and [generated Markdown](../.tmp/protocol-preservation-test/s103/page-text.md). Each folder also has `source.pdf` and `pages.json`.

## Design decisions and remaining work

- Keep the original PDF and per-page records keyed by physical PDF page number. Retain embedded text and the LlamaParse plain text, structured items, and metadata. Generate Markdown from the page records so table merging cannot overwrite prose. The user's preference is automatic handling without a human review queue. Preserve source images for scanned pages and surface a page-specific extraction error if automated retries still cannot read one.
- Use the full generated text in each v3 pass when the request fits. Local `o200k_base` estimates for the first pass including schema and instructions were 151,888 tokens for ARENA and 74,133 for Syneos. GPT‑6 Sol, GPT‑6.1 Sol, and GPT‑6.2 Sol each have a documented 1,050,000-token API context window. The repo's default model is `gpt-6-sol`. [GPT‑6 Sol](https://developers.openai.com/api/docs/models/gpt-6-sol) · [GPT‑6.1 Sol](https://developers.openai.com/api/docs/models/gpt-6.1-sol) · [GPT‑6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)
- Scope for the PDF preservation implementation is `backend/app/protocol_v3/parse.py` and the v3 CLI. Verify the stored and generated text against both supplied PDFs, including the two Syneos page 64 instructions. Scanned-page OCR and diagram interpretation still need separate validation. A live v3 model extraction from the generated ARENA or Syneos Markdown remains untested.

## S‑103 offline schedule audit checkpoint

The [offline schedule audit](audits/s103-syneos-offline-v3-path-audit-2026-11-27.md) used the same Syneos PDF and a locally authored v3 draft. The draft and probes are under `.tmp/s103-offline-v3/`. No model API calls were needed. The final set ran 37 synthetic scenarios and passed 96 of 105 assertions. It preserved 12 visit targets and 130 table associations and exercised screening, rerandomization, treatment stops, pregnancy, withdrawal, sampling and reporting. The verification loop repaired the PK window and the missing-awareness SAE draft behavior.

The remaining failed assertions expose two current engine gaps. Eight show prerequisites in `onlyIf` alongside an `overdue` status. One shows the absence of an ordering conflict when a required predose procedure was recorded after dosing. Resume from the probe results and audit inventory. The draft has nine blocking open items and additional untested paths. The audit did not change the app or engine source. At this checkpoint the Codex five-hour allowance was 6% remaining.
