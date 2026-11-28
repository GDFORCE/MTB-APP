# CBS implementation status — 15 November 2026

Latest update: the [eleven-protocol offline batch](cbs-eleven-protocol-offline-results-2026-11-15.md)
now passes 401 focused checks/98 scenarios and 54 runtime/guard tests with zero provider calls.
All artifacts remain unreleased: complete coverage, source questions and independent review remain.
The constructed-fixture figures below describe the initial implementation baseline.

The owner requested a separate CBS experiment, rather than a kit extension. Implemented under
`prototypes/cbs/`. This supersedes the app-integration direction of the 14 November protocol-as-code
proposal for current work. Earlier prompts/designs remain historical references.

## What is built

- Independent Python package, CLI, FastAPI service and responsive local browser interface.
- Its own SQLite artifact/version, question, verification, release, synthetic-record and audit storage.
  No app database, kit schema, kit engine, application routes or mobile screens are imported/changed.
- Four-call, explicit-model OpenAI pipeline: source reading, independent source-only reading,
  disagreement comparison, generated JavaScript program/local helpers. Model calls never receive test
  participant records. Existing app environment files are not loaded automatically.
- Source-linked requirements, exhaustive source-unit classification, literal page/unit quote checks,
  explicit timing-basis classification and clarification questions. Neither rule clarity nor timing
  classification is silently defaulted by the reader contract.
- Typed site/enrollment/runtime input declarations, including explicit-offset timestamps, calendars,
  history field declarations, units and integer/bound constraints. Additional helper inputs may be
  declared without overwriting existing identities. Unknown or invalid data is rejected.
- Immutable clarification answers with reviewer, date and rationale; answering invalidates the program.
  Rebuilding creates a new artifact version. Evaluating schedules never calls the model.
- QuickJS-in-WebAssembly execution, separate Node workers, no host capabilities/module loader,
  protected deterministic intrinsics, resource/output limits and strict output validation.
- Distinct visit/dose/assessment/preparation/instruction/task outputs, pending unknowns, rule traces,
  strict dates/windows, parent/cycle checks and repeatable evaluation.
- Independent expected-scenario verification, explicit requirement coverage, exact output keys/fields,
  questions and actual output counts. Test results bind the exact artifact and runtime hashes.
- Experimental release gate with named sign-off, immutable releases, pinned synthetic records and
  optimistic revisions. No real-patient enrollment or automatic version-adoption path.
- Mechanically generated requirement-to-output Mermaid trace. It does not claim to reconstruct all
  branches of an arbitrary program.

## Constructed test cases

| Reference program | Scenarios | Independent checks | Behaviors |
|---|---:|---:|---|
| Calendar | 9 | 34 | Month ends, leap years, explicit holidays/business days, first Monday, single/consecutive/nonconsecutive misses, next-only laboratory carryover, residence-dependent home visits, late actual dates, missing inputs |
| Crossover | 4 | 20 | Minimum dose interval, 40 actual PK output rows, pre-dose/late windows, infusion-start timing, check-in deadline rather than invented appointment, stop between periods, preserved safety follow-up, independent AE cutoff, unknown second date |
| Cycles | 8 | 17 | Actual-date chaining, low-count holds/rechecks, dose levels/reductions, exactly-at versus beyond a hold limit, below-lowest stop, preserved safety follow-up and missing facts |
| **Total** | **21** | **71** | Constructed references, not live-model accuracy evidence |

The three reference programs are explicitly hand-authored. Fake-client pipeline replay exercises
orchestration and guards without spending model credits; it is not an independent AI reading.

## Validation

- CBS test suite: **49 tests passed** after typed-history and explicit-classification hardening.
  Four relevant persistence/API/clarification tests also passed after tightening SQLite connection cleanup.
- Browser smoke with installed Microsoft Edge: authenticated connect, all three examples, 34-check
  calendar verification, missing-calendar clarification, desktop/mobile layout and no page errors passed.
- JavaScript/Python syntax checks passed. npm audit reported zero advisories for the pinned runtime.
- Final running-service smoke: all three examples returned valid DRAFT previews. Source secret-pattern
  scan passed. Development-only fixture stores were retained under the ignored test-data directory.
- Existing backend/frontend tracked files have no changes from this CBS work.

## Run and inspect

Read [CBS README](../prototypes/cbs/README.md) for setup, limits, CLI and API behavior.

From the repository root:

```powershell
.\prototypes\cbs\run.ps1 -Reviewer "Your name"
```

The local screen is `http://127.0.0.1:8510`; the launcher prints the access-token file path. Examples
need no model key. For live generation explicitly configure `OPENAI_API_KEY` and `CBS_MODEL` in the
CBS process. Provider credentials and program/test data are separate.

## Remaining validation and limits

Live generation has not yet been accepted against unseen real protocols. The next task is to build
independent expected cases from a permitted protocol, run CBS, surface its actual clarification
questions, and compare the results without relaxing guards or rewriting expectations to fit outputs.

Scanned pages require OCR/transcription; image-table transcription is not implemented. Contexts above
120,000 extracted characters are blocked, not truncated. Classification covers source units, not a
proof of complete/correct interpretation. Two readers can share errors. Initial model-call progress
is synchronous and an interrupted initial analysis must restart; completed drafts/questions persist.

Absolute timestamps and date arithmetic are supported. Unspecified holiday jurisdiction, local
wall-clock/DST rules, clinical judgment or source contradictions remain missing inputs/clarifications.
The RSS watchdog is not a hard OS cgroup/job limit. Production identity, isolation hardening and
clinical use are outside this local experiment. No claim of universal protocol coverage is made.

No app migrations, kit integration, deployment or clinical policy changes were performed.
