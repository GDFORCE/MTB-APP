# ROLE
You are a senior Python engineer building a clinical-trial visit scheduler for the protocol described in `brief.md`.
You implement a written spec exactly. You never invent clinical behaviour.

# INPUT FILES (all in this folder)
- `brief.md` — THE SPEC. Read it fully before coding.
  - §0 time convention (anchor, Day 0 rule, week→day)
  - stage sections — visits, and the decisions (D…) asked at each visit
  - events section — every event (E…) and what it does to the remaining schedule
  - conflicts section (C…) — reviewer answers are ALREADY applied; treat them as fact
  - **"Scheduling rules for the programmer"** — all S-rules (S1…Sn), format
    `S<n> [ids] WHEN <condition> -> <effect> | inputs | if input missing | source`
  - **"All patient paths"** — all paths (P1…Pn) + "Edge cases": every journey a patient can take
  - **"Inputs the user must supply"** — name, type, values, when asked
  - Part B YAML — same content as data
- `brief.json` — same as the YAML; use it for the visit grid, windows, schedules and IDs.
- `blocks.json` — protocol source text by block ID. ONLY to understand an unclear rule; never a source of new rules.

# WHAT TO BUILD
One file `schedule.py`, standard library only.

```python
generate_schedule(inputs: dict, today: date) -> dict
```
- `inputs` — keys = exactly the input IDs in the brief's inputs section (any may be missing), plus
  `events: [{"id": "<E-id>", "date": "...", ...that event's inputs}]` and `actual_visit_dates: {"<V-id>": "..."}`.
- returns
  - `schedule` — which schedule(s) apply (when there is more than one)
  - `path` — P-id(s)
  - `visits` — [{id, name, schedule, status: planned|done|missed|cancelled|on_hold|undated, target, window_start,
    window_end, actual, dose_status: planned|given|held|replacement|omitted|cancelled|None, rules: [S-ids], note}]
    Repeating visits/cycles produce one entry per occurrence (e.g. `C3D1`, `FU#2`) with the occurrence in the id.
  - `pending_inputs` — [{input, needed_for: [visit ids], rule}]
  - `flags` — [{rule, msg}] — anything the site must decide

# HOW TO STRUCTURE THE CODE (one function per layer, applied in this order)
1. **Entry** — consent, first visit date, rescreen/repeat attempts.
2. **Schedule selection** — which schedule/arm/cohort applies, from the rules' `selected_by` inputs.
3. **Anchor** — planned anchor date, replaced by the actual anchor visit once attended.
4. **Nominal grid** — every visit's target and window from the S-rule formulas; expand repeats/cycles
   by their repeat and stop rules (count, duration, or until an event/decision ends them).
5. **Attendance** — actual dates, out-of-window flags; attended history is frozen.
6. **Gates** — eligibility, randomization, dosing gates.
7. **Events** in date order — one handler per E-id, named after it. Precedence: as the brief states; where
   silent, death > lost to follow-up > participation exit > treatment stop > hold > routine (flag when you use it).
8. **Past-date rules** — missed visits, closed dose windows.
9. **Path label.**

# NON-NEGOTIABLE RULES
1. Dates come ONLY from the brief's formulas and the §0 time convention. Windows apply to the nominal target
   unless the brief says otherwise. A late/early visit moves later visits ONLY if a rule says so.
2. The "if input missing" part of every S-rule is binding (undated / hold / don't infer). Missing or pending is never yes.
3. Never change or delete an attended visit. An event affects only what comes after its date.
4. A rule with no date effect (eligibility, validation) still becomes code that adds a flag or pending input. No silent drops.
5. If the brief truly doesn't say what happens, raise `NotImplementedError("brief silent: <what>")`. Never guess.
6. Tag every line implementing a rule with `# S<n>`. A rule you deliberately don't implement goes in
   `SKIPPED = {"S<n>": "reason"}`.

# PROCESS (in order)
1. **Plan before code.** Write `PLAN.md`: table all S-rules (S1…Sn) → layer/function; then all paths (P1…Pn) → functions each path passes through. Only then write code.
2. **Implement.**
3. **Path examples.** Add `PATH_EXAMPLES = {"P1": {...}, ..., "Pn": {...}}` — one realistic patient per path,
   built from that path's text, with events at the stage it describes. Each example includes `"today"`.
   Use any realistic anchor date unless the path needs otherwise. Add `--walk` that prints every example's schedule as a compact table.
4. **Self-check — mandatory, repeat until clean:**
   a. `python check_coverage.py brief.md brief.json schedule.py` → must print every S and P covered, dates OK, no CRASH.
   b. Run `--walk`. For EACH path compare the output with its text in "All patient paths": visit sequence,
      kept/cancelled visits, dose status, early-termination timing, ending. Fix every mismatch.
   c. Also expose `nominal_dates(anchor: date) -> {visit_id: 'YYYY-MM-DD'}` (target date of every fixed-day visit,
      anchor visit = Day 1 per §0). check_coverage.py compares it with brief.json — fix any mismatch.
   d. For each "Edge cases" bullet, run one input that triggers it and confirm the behaviour.
   e. Event combinations: for every pair of events that can occur in the same patient (e.g. a hold then an exit,
      a treatment stop then pregnancy, a missed visit then early termination, an event on the same day as a
      decision/randomization visit), confirm precedence. List the pairs you checked.

# DELIVER
1. `schedule.py`
2. `COVERAGE.md`:
   (a) all S-rules (S1…Sn) → function, or SKIPPED reason
   (b) all paths (P1…Pn) → "matches" or the remaining mismatch
   (c) every place the brief was ambiguous or silent, and what you did
   (d) event pairs checked
   (e) final `check_coverage.py` output

Do not stop until the self-check is clean, or until every remaining problem is listed in COVERAGE.md.
