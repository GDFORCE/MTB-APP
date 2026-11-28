# Prompt: protocol as code (a program per protocol instead of fixed schedule fields)

Received from the owner on 14 November 2026 and saved here unchanged, so later sessions can continue from it. Phase 1 (read and plan) is done: see [protocol-as-code-design-2026-11-14.md](protocol-as-code-design-2026-11-14.md). Phases 2 to 6 wait for the owner's approval of that design.

It changes the direction set by [kit-schedule-fidelity-prompt-2026-11-10.md](kit-schedule-fidelity-prompt-2026-11-10.md) (kept; its bench and results are the measure this work is scored against).

```text
GOAL
This software turns a clinical-trial protocol into a visit schedule for each patient. Today it does
this by fitting the protocol into a fixed set of schedule fields (the "kit model"). That keeps
failing: every new protocol has a rule the fields cannot hold, and adding fields one protocol at a
time has not converged.

I want a new approach, and I want you to build it into this codebase.

THE NEW APPROACH, IN PLAIN WORDS
Stop asking "which of our fields does this rule fit?". Ask "what program describes this protocol?".

For each protocol, the system writes a small program that IS the schedule. The program is plain
code, written for that one protocol. It is given a patient (her dates, and what has happened to
her) and it returns her dated events with their allowed windows. If the protocol needs logic that
does not exist yet, the system writes that piece of code itself, tests it, and keeps it for later
protocols. So a new protocol never fails because a field is missing. The vocabulary is open.

Open does not mean loose. Four things keep it accurate:
1. Every rule in the program points to the page and the exact words in the protocol it comes from.
2. The system never guesses. Where the protocol is unclear, contradicts itself, or says nothing,
   the system stops and asks a person a question. The answer is recorded and the program is rebuilt.
3. The program, the flowchart and the patient schedules are all generated from one list of rules.
   Nobody edits them by hand.
4. Nothing is released for real patients until a set of automatic checks pass and a named person
   signs.

A SMALL EXAMPLE, SO THE IDEA IS CONCRETE
Take a two-period crossover study: each patient gets drug A then drug B (or B then A), one dose per
period, at least 21 days apart, with blood samples for 48 hours after each dose.

The rule list holds entries like these:
  R1  page 39  "at least 21 days between two successive dosing's"                       STATED
  R2  page 42  "collected at 0.083 (5 min), 0.167 (10 min) ... 24 and 48 hours"        STATED
  R3  page 43  "within + 2 minutes from the scheduled sampling time"                   STATED
  D1  page 46 says the first vital sign is "within 10 minutes"; the table on page 64
      says "within 30 minutes".                                                       DOUBT -> ask
  J1  page 46  "At the discretion of the investigator, an ECG may be performed"       JUDGMENT

The generated program reads like the protocol:
  def period(patient, n, infusion_start):
      check_in(at=infusion_start - hours(12), rules=["R0"])
      for h in PK_HOURS:                                    # R2
          sample(at=infusion_start + hours(h), late_by=minutes(2), rules=["R2", "R3"])
      ...
  def study(patient):
      period(patient, 1, patient.dose1)
      require(patient.dose2 >= patient.dose1 + days(21), rule="R1")
      if patient.withdrawn_before(patient.dose2):
          stop_dosing_and_visits(); keep_safety_follow_up()
      else:
          period(patient, 2, patient.dose2)

D1 is not coded at all until a person answers it. J1 is never automated; it appears in the output
as "investigator decides". This example is only to show the shape. Do not copy its names or rules;
take every rule from the protocol in front of you.

PHASE 1: READ AND PLAN (no app code changes)
1. Read AGENTS.md, docs/kit-schema-element-inventory.md and
   docs/kit-schedule-fidelity-prompt-2026-11-10.md.
2. Read the whole current pipeline end to end, from the code and not only from the documents:
   how a protocol comes in, how it is read, how the kit model is filled, how the schedule engine
   turns it into dated visits, how the frontend shows it, what tests and benchmark protocols exist.
   Start from backend/app/kit and frontend/src/features/kit and follow every call.
3. Write docs/protocol-as-code-design-<date>.md with:
   - a map of the current pipeline: each stage, its input and output, the file it lives in;
   - which stages stay, which are replaced, which are wrapped;
   - the design below, adjusted to what the code really looks like, with every difference explained;
   - how existing saved protocols and schedules keep working during and after the change;
   - which protocols already in the repository you will use to test it, and why those;
   - the build order, in small steps that each leave the tests passing;
   - anything in this prompt that does not fit the codebase, and what you propose instead.
STOP after writing it. Show me the summary and wait for my approval. Do not change app code first.

THE DESIGN
Six parts. Names are suggestions; use the repository's conventions.

1. Rule list (the ledger). Everything the system learns from a protocol is one rule record:
   id, plain-words statement, page, exact quote, and a state:
   - STATED: the protocol says it clearly.
   - DOUBT: unclear, contradictory between two places, or missing. Holds both quotes if two
     places disagree, and the question to ask.
   - JUDGMENT: the protocol leaves it to the investigator. Never automated; shown as a human
     decision at run time.
   - CLARIFIED: a DOUBT that a person answered. Holds the answer, who gave it, when, and why.
   The ledger is the single source. Code, flowchart and schedules are all built from it.

2. Trusted core library. Small, written and reviewed by people, fully tested. It holds only what
   every schedule needs: time anchors (what dates are counted from), windows, events, periods,
   patient state, "something happened" inputs (missed visit, dose hold, withdrawal, pregnancy,
   progression), and the output format. Protocol programs may call the core and nothing else.

3. Protocol program. One generated program per protocol version. Each function or event names the
   rule ids it implements. Same input, same output, always.

4. Helper library. When a protocol needs logic the core lacks (treatment cycles, dose-escalation
   cohorts, re-randomization, visits that repeat until an event), the system writes a helper with
   its own tests. A helper starts as local to that protocol. It moves to the shared library only
   after it has passed on at least three protocols and a person has reviewed it. Search the shared
   library before writing a new helper.

5. Question loop. Every DOUBT becomes a question to a person: the quotes side by side, the page
   numbers, the possible readings, and what each reading changes in the schedule. The answer is
   saved in the ledger and the program is rebuilt. The model never picks an answer to a DOUBT,
   never fills a gap from general medical knowledge, and never copies an answer from another
   protocol.

6. Release gate. A protocol's schedule cannot be used for patients until every check below passes
   and a named person has signed it. Until then it is marked DRAFT everywhere it appears.

THE CHECKS (all automatic except the last)
a. Quote check: every quote is found word for word on its stated page of the source file.
b. Second reading: a separate reader that has not seen the first result extracts the rules again
   from the protocol. Every difference becomes a DOUBT. Differences are never merged silently.
c. Completeness: every row and every footnote of the schedule table, and every sentence in the
   design, dosing, dose-change, stopping, withdrawal and follow-up sections that says when or
   whether something happens, maps to a rule or is marked "not about scheduling" with a reason.
d. Placement: for each timed event, the anchor (start of infusion, end of infusion, dose day,
   randomization, and so on) is taken from the quote, not assumed. If the quote does not give
   the anchor, that is a DOUBT.
e. Structure: no DOUBT has a path leading out of it; no decision leads to both a settled outcome
   and an unresolved one; every step is reachable; every rule id used in code exists in the ledger.
f. Test patients: the system invents them for each protocol and saves them with their schedules:
   a standard patient, one for each "something happened" input the protocol mentions, and one
   that breaks each hard limit. Totals the protocol states (number of samples, minimum duration)
   are asserted against the output.
g. No open DOUBT.
h. Human sign-off on the ledger and the test patients.

KNOWN TRAPS (found when a first attempt at this approach was reviewed by a person; build a check
for each kind)
- The quote check passed on every quote and the result was still wrong in eight places. A quote
  that exists does not prove the rule was placed or read correctly. This is why b, c and d exist.
- An event was put after an infusion when the protocol counts it from the start of the infusion.
- Two sentences on one page gave different rules for the same case, and one was silently chosen.
  Overlapping statements must become a DOUBT.
- "Withdrawn" was treated as the end of everything. Safety follow-up continued after withdrawal.
  Stopping treatment, stopping visits and stopping safety follow-up are separate things.
- Two end dates were drawn as one chain when either could come first.
- A restriction was shown as absolute when the protocol listed exceptions and an investigator
  decision.
- The text and the schedule table disagreed on a window. Table versus text is a common DOUBT.
- A cannula, a sample or a visit was named loosely when the protocol has two of them.

GENERATED CODE MUST BE SAFE TO RUN
- Run protocol programs and helpers in a sandbox: no network, no file writes outside a scratch
  folder, no subprocesses, time and memory limits.
- Allow only the core, the shared helper library and a short list of standard modules. Check
  imports before running. Reject code that fails the check; do not repair it by loosening it.
- No randomness and no reading of the current date inside a program. Dates come in as input.
- Store each program with its protocol version, ledger version and a content hash. Never edit a
  generated program by hand; change the ledger and rebuild.

FITTING INTO THE EXISTING APP
- Keep the current kit model working. Where the frontend or other code needs kit-shaped data,
  produce it from the program's output through an adapter. Do not break saved protocols.
- All of this lives in the app's own storage, the way the rest of the app stores things. Do not
  build it on loose files or spreadsheets.
- A protocol amendment is a new ledger version. Show which rules changed and which test patients
  changed. Do not silently reschedule existing patients.
- Draw the flowchart from the ledger and program, never by hand, with page references on each box
  and DOUBT points shown as unresolved.
- The screen that asks questions shows the source page next to the question.

PHASES AFTER APPROVAL
2. Core library and rule ledger, with tests. No model involved yet.
3. The generation pipeline: read protocol, build ledger, second reading, questions, generate
   program, run checks a to g.
4. First acceptance test: run the pipeline on the simplest protocol in the repository's benchmark
   set. Ask me the questions it raises. Then show me the ledger, the flowchart and the test
   patients, and I will review them against the protocol myself. Fix the pipeline from what I
   find, not just the output.
5. Run it on the protocols the current system gets wrong, hardest last. Report, per protocol:
   rules found, DOUBTs raised, helpers written, checks passed or failed, and how the result
   differs from what the current kit model produces.
6. Adapter to the kit model, the question screen, the flowchart, the release gate.
After each phase: run the full test suite, write what was done and what failed in the design
document, and commit. If a phase cannot meet its goal, say so plainly and stop; do not weaken a
check to pass it.

RULES
- Never guess. "Not stated" and "sources disagree" are valid results and must stay visible.
- Never present a schedule as final while any check is failing or any DOUBT is open.
- Do not claim the system is 100% accurate. Report what the checks measured: quotes verified,
  agreement between the two readings, sentences mapped, test patients passed, doubts open.
- Every rule carries its page and quote. Every answer carries who gave it.
- Do not commit protocol files that are not already in the repository.
- No patient data in prompts, logs or test files. Test patients are invented.
- Ask me before: deleting or rewriting existing kit code, changing the database schema, adding a
  dependency, or anything that changes how saved protocols behave.
- Where you explain results, write for a reader who is not a programmer: plain words, short
  sentences, a term explained the first time it is used.

OUTPUT
- docs/protocol-as-code-design-<date>.md, kept up to date after each phase.
- The code, with tests, in small commits.
- A final report: what works, what does not, the measured results per protocol, and what a person
  still has to do for each protocol before it can be used.
```
