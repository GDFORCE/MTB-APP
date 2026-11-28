# Continue CBS after the eleven-protocol offline test batch

Current continuation for the separate CBS experiment. Supersedes the earlier CBS continuation's
live-generation testing direction: the owner explicitly asked to use assistant intelligence and
avoid LLM API keys/credits for this batch. Historical prompts remain preserved.

Read `AGENTS.md`, `prototypes/cbs/README.md`, and
`docs/cbs-eleven-protocol-offline-results-2026-11-15.md`. Check actual Git status first. Do not discard
unrelated changes. Keep CBS separate from kit and all application/patient planes.

The eleven supplied protocols have been tested sequentially with assistant-authored requirements,
programs and expectations: 401 checks/98 scenarios, 4 rejected negative cases, 54 runtime/guard tests,
zero provider calls. See `.tmp/cbs-corpus/report.html`, `questions.md`, `summary.json`, per-case
`report.json`, schedule samples and Mermaid traces. The original PDF paths are resolved by
`prototypes/cbs/corpus/source.py` and the exact order by `corpus/manifest.json`.

Do not describe these results as automatic extraction accuracy, complete protocol coverage,
independent review, clinical acceptance or proof of arbitrary-protocol support. All normal uploads
remain blocked by context/OCR limits. The explicit offline reader is a source-authoring path, not a
validated automatic upload replacement. Every source page stays retained and unreviewed material
stays `not_reviewed`. Assistant-authored expectations must retain their actual provenance.

Next useful work, if continuing this experiment:

1. Continue source-completeness review one protocol at a time, starting CRD-09. Audit tables,
   footnotes and narrative, not just previously cited passages. Keep genuinely unreviewed text marked.
   Audit each requirement's timing flag and exact anchor passage; do not accept the corpus helper's
   implicit false flag as evidence that a rule is untimed. Do not add keyword heuristics to guess this.
2. Add explicit positive/negative/boundary assertions for each newly reviewed requirement and branch.
   A scenario's `covers` list alone is not proof of its assertions. Preserve independent expected values
   when fixing code; never rewrite an expected result just to match actual output.
3. Keep the 32 per-protocol source questions pending. A resolved question needs an actual authorized
   answer, reviewer identity, time and rationale. The assistant cannot fabricate a sponsor clarification.
   Obtain separate review before treating same-assistant expectations as accepted independent evidence.
4. Address automatic ingestion separately: complete-page chunking with coverage, bounded context,
   image/table transcription provenance and no silent page omission. Retain normal fail-closed limits
   until that path is tested. Do not call providers or load application environment/key files.
5. Maintain source hashes, immutable artifact versions, synthetic record pinning, resource limits and
   stale-report detection. Retest affected cases and guards after meaningful changes. Build the offline
   inspection report only after all selected runs pass.

Run from `prototypes/cbs`:

```powershell
python -m pytest tests/test_cbs.py tests/test_offline_corpus.py -q
python corpus/run.py --only 01-crd09
# Full sequential regression when changes justify it:
python corpus/run.py
python corpus/report.py
```

No paid LLM API calls, automatic production integration, authority changes, real-patient data,
deployment, migration or publication. Keep all document caches and detailed output under ignored
`.tmp/`. Save any new full implementation/continuation prompt in `docs/` and update the index/launcher.
