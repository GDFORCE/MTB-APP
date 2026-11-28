# CBS: independent code-based scheduling lab

CBS is a separate experiment under `prototypes/cbs`. It does not import kit, change the application,
use Mongo/Postgres, enroll real patients, adopt versions or publish a service. Its own SQLite database,
tokens and outputs default to the repository's ignored `.tmp/cbs-lab/` directory.

The experiment is: **source requirements -> AI-written program and local helpers -> declared inputs
and clarification questions -> isolated execution -> independently expected scenarios -> human review**.
The generated program never has to become a kit model or call kit's scheduling engine.

## Start on this machine

Python 3.11+ and Node 24 are used by the tested setup. The app's existing Python environment contains
the Python dependencies; for a new environment, install `requirements.txt` in an isolated venv.
The CBS JavaScript dependencies are local and pinned in `runtime/package-lock.json`.

From the repository root:

```powershell
cd prototypes/cbs/runtime
npm ci --ignore-scripts --no-fund --no-audit
cd ..
python -m cbs serve --reviewer "Your name" --port 8510
```

Or, from the repository root:

```powershell
.\prototypes\cbs\run.ps1 -Reviewer "Your name"
```

Open **http://127.0.0.1:8510**. Paste the local token from the `access-token.txt` path printed at startup
into Connect. No provider key is needed for the three constructed examples. The token stays in tab
memory; neither it nor provider credentials are passed to generated code. The server binds only to
loopback. This is a local lab token identity, not production organizational authentication.

Choose **Calendar & missed visits**, **Crossover & follow-up**, or **Cycles & dose checks**. Edit the
generated input form, recompute, inspect pending questions, view source text and run the independent
expected cases. The hand-authored examples remain DRAFT: they do not have an independent model reading.
They deliberately cannot be released by clicking the sign-off button.

## Test the actual AI path

Configure CBS explicitly in the same terminal before starting. It never reads `backend/.env` or kit's
model/fallback settings. Use your existing OpenAI provider and an explicitly selected model:

```powershell
$env:OPENAI_API_KEY = "your-key"
$env:CBS_MODEL = "gpt-6-sol"
python -m cbs serve --reviewer "Your name"
```

Upload a permitted PDF or UTF-8 text file. A form-feed character separates text pages.
Analysis makes at most **four model requests**, with no automatic retries or provider/model fallback:

The completion cap is 12,000 tokens per request. This is a request/token ceiling, not a price guarantee.

1. Read and classify all source units; extract source-linked requirements and input declarations.
2. Independently read the original document again in a different unit order. The first result is not supplied.
3. Compare the readings. Missing/different requirements, input contracts or classifications become
   questions; nothing is silently chosen or merged away.
4. Generate a pure JavaScript `schedule(ctx, core)` program, with any local helper functions needed.
   Additional typed inputs discovered during implementation may be declared; existing identities cannot
   be overwritten. The program receives protocol requirements and clarification answers, never participant records.

On the test screen, answer protocol questions with a rationale/authority reference, then rebuild.
An answer creates a new immutable version and invalidates its program. Rebuilding creates another version
and requires fresh verification. Site/enrollment/runtime questions are answered in the input form;
evaluation itself never calls the LLM. False and zero are valid answers, not unknown values.

A provider failure does not trigger retries or a weaker check. Completed artifacts/questions survive
restarts; an interrupted initial analysis currently needs to be restarted. Do not use real participant data.

## Offline CLI

From `prototypes/cbs/`:

```powershell
python -m cbs demo
python -m cbs list
python -m cbs preview ARTIFACT_ID ../../.tmp/cbs-lab/demo-values.json
python -m cbs verify ARTIFACT_ID ../../.tmp/cbs-lab/demo-oracle.json --reviewer "Independent reviewer"
python -m cbs analyze path/to/permitted-protocol.pdf --protocol PROTOCOL-ID --model gpt-6-sol
python -m cbs answer ARTIFACT_ID QUESTION_ID "Approved interpretation" --reviewer "Reviewer" --rationale "Source/authority reference"
python -m cbs rebuild ARTIFACT_ID --model gpt-6-sol
```

`demo` runs a hand-authored reference program, clearly labeled as such. It is an execution/guardrail
demonstration, not a claim that an LLM correctly extracted a protocol. `--data <folder>` before the
subcommand chooses another local store. Never put generated stores or confidential source files in Git.

## Output and question contracts

Requirements are arbitrary statements with IDs, citations and STATED/DOUBT/JUDGMENT/CLARIFIED states.
Inputs can be booleans, numbers, choices, dates, explicit-offset timestamps, versioned holiday calendars
or history records with protocol-declared typed fields. Numeric inputs can declare units, integer
constraints and bounds. There is no finite clinical action vocabulary in the generated code.

The UI contract distinguishes visits, doses, assessments, preparation, instructions and tasks. Rows have
stable keys, rules, explanations, optional parent/group keys, and date or timestamp bounds. A range can
have no chosen appointment. Pending items cannot carry plausible guessed dates. The trace diagram is
derived from the saved requirements and evaluated outputs; it is not an LLM-drawn second schedule or a
claim to recover every branch of an arbitrary program.

Protocol questions carry quoted evidence and reviewer answers with identity, timestamp and rationale.
Questions about missing patient/site inputs reference the input declaration. Questions are conservative:
requirements sharing a missing dependency can remain pending until it is supplied. A local helper stays
inside its protocol program; no helper is automatically promoted to shared trusted code.

## Guardrails

| Boundary | Enforced behavior |
|---|---|
| Source | 25 MiB upload, at most 500 pages/120,000 extracted characters, no truncation/keyword page selection; cropped pages read to their media boxes. Empty/scanned pages, malformed/encrypted PDFs and excessive context fail explicitly. |
| Evidence | Every source unit classified exactly once; no unknown/duplicate requirement IDs or orphan evidence links. Quotes must exist on their declared unit/page. Timed requirements need an explicit anchor passage. |
| Reading | Independent source-only second read; disagreement becomes a persisted protocol question. Neither reader can claim a human clarification. |
| Program | Acorn structural policy plus a **QuickJS WebAssembly VM**, never Node `eval`/`vm` or Python `exec`. No host callbacks/module loader. Imports, process/network APIs, randomness, Date, async and reflection are rejected or unavailable. Trusted intrinsic bindings are protected. |
| Resources | QuickJS allocation budget 32 MiB, WebAssembly linear-memory ceiling 64 MiB, Node heap 96 MiB, stack 256 KiB; guest interrupt deadline at most 1 s (default 500 ms), outer worker wall limit 8 s, RSS watchdog 384 MiB. Input 2 MiB/output 1 MiB/code 128 KiB. RSS monitoring is an outer watchdog, not a hard OS job/cgroup limit. |
| Data | No provider credentials or application environment in workers; frozen input snapshots; undeclared inputs and invalid calendars/times/history rejected. Only synthetic.* test-record identifiers can be saved. |
| Missing facts | Required questions are added by the host; a dated/cancelled outcome depending on an unanswered question is rejected rather than silently repaired. Investigator judgment remains an instruction/pending action. |
| Output | Strict schema, rule accountability, unique keys, valid date/instant windows, no missing parents/cycles, stable category/group identity across scenarios. Errors never log source/input values. |
| Verification | Repeated identical evaluation, independently authored expected results, explicit requirement coverage, exact keys/fields/counts and questions. Preparations and instructions are checked in their own categories. Self-declared sample totals cannot replace output counts. |
| Release | Independent second reading, resolved protocol questions, passing independent scenarios bound to exact artifact/runtime hashes, and explicit named sign-off. Verification is not silently reused after edits. |
| Versions | Append-only artifacts; clarification/rebuild create versions; releases/verification immutable after release. Test records pin an artifact and use optimistic revision checks. No migration/adoption endpoint. |
| Local API | Loopback binding, access token, local Host validation, request-byte limits, no permissive CORS or access logging. No production deployment/auth/clinical enrollment. |

Sandbox reference: [QuickJS runtime resource controls](https://github.com/justjake/quickjs-emscripten/blob/main/doc/quickjs-emscripten/classes/QuickJSRuntime.md).
The WebAssembly boundary supplies isolation; source-policy checks alone are not a security sandbox.
Dependencies are lockfile-pinned. A runtime/host change requires revalidation of saved test records.

## Verification commands

```powershell
python -m pytest tests/test_cbs.py -q
cd runtime
npm audit --omit=dev --audit-level=moderate
```

The constructed scenario suite covers:

- Month-end/leap-year arithmetic; explicit holidays, business-day deadlines and first weekday rules.
- One versus two consecutive versus nonconsecutive misses; next-visit-only sample carryover;
  conditional home visits; late actual visits without shifting the monthly grid.
- Minimum crossover gaps; 20 PK samples per period/40 total; pre-dose windows and two-minute
  post-start windows; 15-minute checks during a 30-minute infusion; non-invented check-in deadlines.
- Treatment stop between periods; follow-up from the last dose; independent AE cutoff and safety-call
  dates; a missing second-period date leaves the first period computable.
- Actual-date chained cycles, low-count holds, weekly rechecks, dose levels/reductions, exactly-at
  versus beyond a maximum hold, below-lowest stop, and preserved safety follow-up.
- Missing/invalid inputs; false/zero; wrong-page/fabricated quotes; incomplete coverage; conflicting
  readers; human judgment; immutable clarification versions; stale verification; pinned records.
- Loops, recursion, allocation/output exhaustion, forbidden host/network/filesystem/import access,
  computed-name probes, frozen inputs and request/API authorization.

## Limits and what has not been established

### Eleven supplied protocols: offline representation tests

From `prototypes/cbs`, run `python corpus/run.py` to test the eleven files in the supplied order,
or `python corpus/run.py --only 01-crd09` for one. `corpus/manifest.json` identifies the exact filenames.
`corpus/source.py` reads the supplied local folder; PDFs are never copied into this repository.

This runner sets `CBS_OFFLINE_ONLY=1` and removes provider-key variables in its own process.
The provider client rejects both creation and requests under that flag. The assistant authored
requirements, expected scenarios and separate per-protocol JavaScript programs from source review.
This exercises the language/runtime/representation, **not automatic LLM extraction accuracy**.
The same assistant authored both programs and expectations; this is explicitly not independent review.

Private source caches, source hashes, versioned artifacts, per-protocol results, schedule examples and
Mermaid requirement/output traces are under `.tmp/cbs-corpus/`. Run `python corpus/report.py` after
the corpus to build `.tmp/cbs-corpus/report.html` and `questions.md` for inspection.
Unreviewed source units are retained as `not_reviewed`, and both incomplete coverage and
assistant-authored expectations block release. Quoted passages prove source presence only, not that
the full page, all timing classifications or every clinical implication were correctly interpreted.

The normal upload reader still rejects these oversized/image-bearing files; the explicit
`read_for_review` path keeps every page within a separate five-million-character storage budget.
Blank/image-only pages require a declared visual review. That path does not change the normal
model-request context limit or claim OCR completeness. The separately stored artifacts remain
experimental; kit, enrollment, reminders and production stores are not involved.

Run the additional guard checks with `python -m pytest tests/test_offline_corpus.py -q`.

This is a bounded local experiment. The three reference programs and fake-client pipeline tests do not
measure live LLM accuracy on unseen protocols. Live generation is implemented but is not an acceptance
claim until permitted real protocols have independently reviewed expected scenarios. The old kit
benchmark's fuzzy comparator is not used as a CBS release authority.

Text extraction is independent of kit and currently has no image-table transcription or OCR. Paragraph
classification and quote presence cannot prove that a statement was interpreted correctly. Two readers
may share errors. Unsupported documents fail instead of pretending to be fully read. The stated context
limit is intentional until chunked reading/coverage is validated. Local time-zone/DST wall-clock rules
need explicitly supplied semantics/transitions or clarification; minute arithmetic uses absolute instants.

There is no automatic code repair, helper promotion, production reminders, patient migration or kit
adapter. Prototype release means **approved for synthetic testing**, not approved for real clinical use.
Broader corpus coverage, hardened production isolation, organization authorization and real-protocol
validation remain separate work. Source review remains necessary even when all mechanical checks pass.
