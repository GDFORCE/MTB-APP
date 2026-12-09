# Part 10. Step 3 begins: the test cases — `app/protocol_v3/schedule/cases.py`

## What the schedule package holds — `app/protocol_v3/schedule/__init__.py`

{{code app/protocol_v3/schedule/__init__.py::doc}}

The idea of step 3: the AI writes **one program per protocol** that turns a participant's record into dates. The
program is accepted when it passes every test case. The cases are made by the program from the visit map, with no
AI. Nothing in this code is written for one protocol: each protocol gets its own program on upload.

## How the cases are made

{{code app/protocol_v3/schedule/cases.py::doc}}

**The two kinds of case:**
- **one per complete path:** a pretend participant on that route;
- **one per thing that can happen at any time** (an overlay option such as withdrawal), applied in the middle of the
  longest path it can reach.

Each case is a **record** (what staff would have recorded) and **what must come out**: the visits that must be on
the schedule (with dates where the map states them plainly), and the visits that must not.

**The most important rule here:** a date is expected **only when the map's wording needs no convention**. "14 days",
"6 months" and "Months 3, 6, 9" are plain. "Day 14" is plain only when the visit it counts from is itself named "Day 0"
or "Day 1" (then the day numbering is stated). Anything else is checked only for presence, never with a guessed date.

{{code app/protocol_v3/schedule/cases.py::imports}}

## Constants

{{code app/protocol_v3/schedule/cases.py::REFERENCE_DAY}}

The date every case's first visit is recorded on: Monday 4 January 2027. Day 4 exists in every month, so adding
months never needs a month-end rule in the cases.

{{code app/protocol_v3/schedule/cases.py::GAP_FOR_RECORDED}}

When a visit's date cannot be read from the map but other visits count from it, the case records it as done 7 days
after the latest date so far.

{{code app/protocol_v3/schedule/cases.py::NUMBER_WORDS}}

Number words that may appear in an offset ("one", "two", …).

{{code app/protocol_v3/schedule/cases.py::NOT_EXACT}}

Words that make an offset a range, a bound or an approximation: "up to", "within", "approximately", " to ",
"between", "every", "annual", "until", "following", "next" and so on. **An offset with any of them gives no expected
date.**

{{code app/protocol_v3/schedule/cases.py::UNIT}}

The units of time an offset can use: hour, day, week, month, year (singular or plural).

## Small readers

{{code app/protocol_v3/schedule/cases.py::_seq}}

A visit's time order.

{{code app/protocol_v3/schedule/cases.py::_value}}

The value of an F value when stated, otherwise empty text.

{{code app/protocol_v3/schedule/cases.py::_numbers}}

All numbers in a text, written as digits or as words.

{{code app/protocol_v3/schedule/cases.py::day_numbering}}

**What it does:** is the visit named "Day 0" or "Day 1" (in its name or an alias)? Then the protocol's day numbering
is stated by that name: "Day 14" counted from "Day 0" is 14 days later; counted from "Day 1" it is 13 days later. If
the name says neither, it returns `None` (unknown).

## `parse_offset`: reading an offset only when it is exact

{{code app/protocol_v3/schedule/cases.py::parse_offset}}

**What it does:** reads an offset as `{"unit", "values", "sign"}`, or returns `None` when it is not exact.

**Line by line:**
- `if ... any(word in f" {t} " for word in NOT_EXACT)`: a range or an approximation: no.
- `units = ...; if len(units) != 1`: exactly one unit, or no.
- `sign = -1 if ... before|prior|preceding|earlier`: "2 weeks before" counts backwards.
- `numbered = ...`: is it the **numbered** form ("Day 14", "Month 3", the unit first) or the **count** form ("14
  days", "3 months", the number first)?
  - Numbered months and years: "Month 3" is 3 months after the anchor.
  - Numbered days: only with a stated day numbering (`day_numbering`), adjusted by it.
  - Numbered weeks ("Week 2"), and days without a stated numbering: `None`. Is Week 2 day 7, 8 or 14? The map does not
    say, so the cases do not guess.
- `if unit in ("month", "year") and any(v != int(v) ...)`: "29.5 months" is `None`: half a calendar month is not
  defined.

Examples (from the tests): "14 days" → 14 days; "Months 3, 6, 9" → 3, 6, 9 months; "Day 14" from "Day 0" → 14 days;
"Day 14" from "Day 1" → 13 days; "Week 2", "one to three weeks prior", "within 30 days", "29.5 months", "annual" → none.

{{code app/protocol_v3/schedule/cases.py::add}}

**What it does:** adds an amount to a date. Days and weeks: plain calendar days. Months and years: calendar months
that **keep the day of the month**. If that day does not exist (31 April) it returns `None` (that would need the
protocol's month-end rule). Hours return `None`, because the cases record dates, not times.

{{code app/protocol_v3/schedule/cases.py::_anchor}}

The id of the visit or event a visit is counted from (`timing.from`), without any "/activity" part.

## `dated_route`: one route with its dates

{{code app/protocol_v3/schedule/cases.py::dated_route}}

**What it does:** for the visits of one route, decides which to record, which dates to expect, and which to check
only for presence.

**Line by line (visits in time order):**
1. The first visit is **recorded** as done on `REFERENCE_DAY`.
2. A visit counted from a visit with a known date, with an exact offset (and no repeat): its date is **expected**.
   Several values ("Months 3, 6, 9") give several expected dates.
3. Otherwise, if other visits on the route are counted from it (`anchors_used`), it is **recorded** as done 7 days
   after the latest known date, so the visits counted from it can still be checked.
4. Otherwise it must be **present**, with no date checked ("its date is not stated plainly in the map").

It returns the recorded visits (the record), what must be present, and every known date.

Example (the test protocol): Screening recorded 4 Jan; the implant has no offset but others count from it, so it is
recorded 11 Jan; Month 1 is "1 month" from the implant, so it must be on 11 Feb; Month 6 on 11 Jul; the annual
follow-up repeats, so it is checked for presence only.

{{code app/protocol_v3/schedule/cases.py::_way}}

{{code app/protocol_v3/schedule/cases.py::_choices}}

`_way`: the decisions of a path. `_choices`: those decisions as the record's `choices` (`{"B01": {"option": "o1"}}`).

## `build_cases`: every case

{{code app/protocol_v3/schedule/cases.py::build_cases}}

**What it does:** makes the list of cases from the visit map.

**Line by line:**
- **Path cases:** for each path, `dated_route` gives the record and what must be present. Every visit not on the
  route must be **absent** (another route's visits, or visits only an overlay adds). The record's `choices` are the
  path's decisions.
- **Event cases:** for each overlay option (except "otherwise", which changes nothing):
  - `reach = ...; path = max(reach, ...)`: the longest path the overlay can reach;
  - `when = dated[len(dated) // 2] + timedelta(days=1)`: the event happens the day after the middle known date of
    that path;
  - the record gets the event in `choices` (with its date), and in `events` too if the branch is decided by an event;
  - if the option **ends** participation: every visit after the event date (or, for visits without a date, after
    the last dated visit before the event) must be **absent**;
  - visits it removes must be absent; visits it adds or keeps must be present;
  - only visits recorded on or before the event date stay in the record.

Example: withdrawal on 12 Feb, on the eligible path. Month 1 (11 Feb) must still be there; Month 6 and the annual
visits must be gone; the early-termination visit must be added.

## Which conditions the cases exercise

{{code app/protocol_v3/schedule/cases.py::coverage}}

**What it does:** shows which conditions of the map the cases test. A condition is exercised when it is on a visit
that must be present in some case, or on an option some case chooses. Conditions only on links or activities change
what is done at a visit, not its date, so they are listed apart. The report shows the conditions not exercised.
