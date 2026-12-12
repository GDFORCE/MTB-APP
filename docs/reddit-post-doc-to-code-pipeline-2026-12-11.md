# Turning a 100-page rules document into a working, tested program with LLMs: our pipeline, and where it hurts

**TL;DR:** We turn long, messy specification PDFs (~100 pages) into an executable program that computes a timeline
for each case. It works, but a full run costs ~$15-20 and 1.5-3 hours of model time, and we can't *prove* the
generated program is right. Looking for ideas on architecture, verification, and cost.

---

## The problem (abstracted)

The input is a long specification document, written by humans for humans. It defines a **time-based workflow**:

- a set of **checkpoints** (dozens) that happen on certain days relative to an anchor date, each with a tolerance
  window ("day 57 ± 7");
- **repeating blocks** (cycles of 21 or 28 days, with extra checkpoints inside some cycles);
- **branches**: answers recorded at a checkpoint decide what happens next ("if result = fail, stop here");
- **events** that can happen at any time and change the rest of the timeline (cancel what's left, shift a block,
  pause up to N days, then resume or stop);
- **a lot of conditional detail**: 13 variants of the repeating block, each with its own hold/resume limits, counted
  from the actual date or the planned date, calendar months vs fixed days, and so on.

The text is inconsistent with itself in places: the summary says one thing and a detailed section another, tables
disagree with the prose, and some cases are simply not covered.

**The output we want:** a program with one entry point, `generate_schedule(case_record, today)`. For a given case
it returns every checkpoint with its status (planned / done / cancelled / on hold / not applicable), target date and
window, and which rules apply at that checkpoint. A case record holds the dates and answers entered so far.
Staff enter facts; the program recomputes the timeline from scratch each time. It runs sandboxed, standard library
only.

**It must be right.** A wrong date has real consequences. "Usually right" isn't good enough.

## The pipeline today

```
PDF -> parse -> skeleton -> [tables | page sweep] -> merge (3 calls) -> fix-up -> HUMAN QUESTIONS -> apply answers
    -> rules -> [paths | where-used] -> handoff (spec .md + index .json) -> test cases (2 independent readings)
    -> code writer -> check -> fix rounds (edits) -> program
```

1. **Parse.** A document parser keeps tables in their layout; every block gets an id (`p42_b7`) so every later fact
   can cite its exact page and paragraph.
2. **Skeleton.** One strong-model call over the whole document lists every checkpoint, period, branch point and event
   with stable ids. Everything after uses these ids.
3. **Tables + sweep, in parallel.** One call per schedule table turns the grid into rows. A cheap model reads the
   document 4 pages at a time (1-page overlap) and extracts every "if X then Y", window and time limit as small
   records with citations. This catches rules that live outside the tables.
4. **Merge, 3 sequential calls.** These build the structured spec (JSON): checkpoints, windows, branches, events,
   inputs, relations between checkpoints, and **conflicts** (places where the document contradicts itself or is
   silent). Each conflict carries a multiple-choice question and a default assumption.
5. **Fix-up.** Code checks the merged spec: extracted rules nobody used, dangling references, lost ids. Problems go
   back to the model, which returns **targeted edits** (path + value), not a rewrite. Code applies them and rejects
   any that break the spec.
6. **Human questions.** A reviewer answers only the conflicts that change dates or which checkpoints happen
   (~34 on our largest document; we're cutting that). Another call turns the answers into targeted edits.
7. **Rules.** The spec is rendered into numbered plain-language rules, about 230 records in batches, 8 at a time:
   `S12 [ids] WHEN condition -> effect | inputs | if input missing | source pages`
   Each record carries a "must name" list (its ids, every branch value, every event case). Code rejects a batch whose
   output doesn't mention them all.
8. **Paths + where-used, in parallel.** Every distinct route through the workflow is written as a path (152 on our
   largest), plus, for every input, checkpoint and event: where it is asked or recorded, what dates it, and what it
   changes.
9. **Test cases, written before any code.** Two separate calls each write test cases from the source document only:
   a case record, a "today", and the expected status and date per checkpoint. The expected dates are written as
   arithmetic (`{from: "start_date", days: 56}`) and **computed by code**, never by the model. Each test carries a
   quote that is checked against its page. One set is shown to the code writer; the second is hidden.
10. **Code writer + check loop.** A strong model reads the rendered spec, the JSON index, the source pages and the
    visible tests (~270k tokens), then writes the program. The program then goes through a check:
    - AST check and a restricted-import sandbox with a time limit;
    - every rule must "take effect" for some example case;
    - every checkpoint must report the state of every rule about it;
    - every path has an example that runs;
    - the visible and hidden tests pass;
    - a **simulation** generates hundreds of synthetic cases (every answer at every branch, every event at every
      stage) and looks for crashes, missing checkpoints, dates out of order, targets outside their windows, and
      questions that would never be asked;
    - a walkthrough table per path, written for a human to read.

    Failures go back to the model for up to 6 rounds. Each fix round now returns **edits**
    (`{old, new, why}`, applied all-or-nothing) instead of the whole file. It also gets a one-line history of earlier
    rounds, and it always works on the best version so far.

**Engineering bits that helped:**
- **Prompt caching** with an explicit breakpoint after the shared prefix. The first call with a new prefix goes
  alone so the others hit the cache.
- **Checkpointing** of every stage, so a rerun never pays twice.
- **Run memory:** a list of the ids and names decided so far, appended to later calls.
- **One owner per rule:** a branch or event writes its own rules. Other records may say `covered: <ids>` only if
  code confirms that the owner's rules contain every id, number and content word they state.

## Numbers (largest document, ~100 pages)

| | |
|---|---|
| Model calls | ~90-100 |
| Cost | ~$15-20 per document before our latest fixes (target: $6-8) |
| Model time | ~1.5-3 h; the human answering questions is the longest single wait |
| Spec size handed to the code writer | ~270k tokens |
| Rules | 930 (many duplicates, since fixed) |
| Paths | 152 |
| Test cases | 13 visible + 5 hidden |
| Synthetic cases in simulation | 465 |

**What happened in practice:**
- The first two programs a model wrote with the full spec had **33-53% of rules actually taking effect**, and
  **none** reported at their checkpoints. Later instruction changes and the check loop fixed that class of failure.
- A run whose spec was finished by hand passed everything except one honest gap: the document gives no offset
  between the start date and the first block, so we refuse to invent one.

## Where it hurts

1. **Self-grading.** The code writer also writes the per-path example cases, so "152/152 paths" mostly means "it
   runs". Only the 18 independent tests check exact dates, across 152 paths.
2. **"Rule takes effect" is weak.** It means the program reports the rule as met for some case, not that the rule
   changed the right thing. A generic engine can satisfy it without implementing each rule faithfully.
3. **Writing a whole program per document.** Most of the logic is the same in every document: anchors, windows,
   cycles, cancel-after-event, hold/resume. Yet the model rewrites it from scratch every time: 40-90k tokens of
   untested code.
4. **Long input.** 270k tokens of spec. Details in the middle get blurred ("except variant 4: 14 days, not 3 weeks").
5. **Errors upstream flow downstream.** If merge or the rules step misreads something, the program faithfully
   implements the wrong thing. Only the tests that come straight from the source document catch that.
6. **Over-asking humans.** About 40% of the questions were answered somewhere in the document; we now tell the
   model to search first and to prefer the majority reading when a rule is stated several ways.
7. **Sequential long outputs.** Three merge calls each write ~20k tokens one after another (~13 min). Output speed,
   not input, is the clock.

## What we're considering

- **A shared engine + per-document data + small custom hooks** instead of a whole generated program. The model
  produces a declarative definition (checkpoints, offsets, windows, cycles, event effects) plus a few functions for
  truly unique logic. A tested engine does the rest.
- **One independent test per path:** a separate call writes the case and the expected dates as arithmetic, and code
  computes and checks them. That would turn "it runs" into "the dates are right on every path".
- **A stricter "takes effect":** for each rule, the case where it is met must get a different timeline from the same
  case where it is not.
- **Disagreement between the two independent readings** goes to a human instead of passing silently.

## Questions for you

1. Generated code per document vs. declarative config + shared engine: has anyone shipped either for something
   similar (insurance rules, legal deadlines, compliance workflows, payroll)? What broke?
2. How do you verify LLM-generated code against a natural-language spec without the model grading itself?
   Differential testing between two independent implementations? Property-based tests? Something else?
3. For a ~270k-token spec, would you hand the code writer everything (as we do), or split it: one small module per
   section with a shared interface, then integration tests?
4. Extraction from long documents: is "skeleton -> chunked sweep -> merge" a good shape? Would you merge differently
   to avoid three sequential 20k-token outputs?
5. Deduplicating extracted rules: we use ownership plus a coverage check (ids, numbers, content words). Better
   ideas, e.g. embeddings with a human check, or canonical forms?
6. Any tricks for cutting output tokens in long structured outputs, beyond returning edits instead of full rewrites?
7. Anything in the pipeline above that looks like a mistake to you?

Happy to share more detail on any step.
