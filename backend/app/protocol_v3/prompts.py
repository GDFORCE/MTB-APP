"""Prompt text for the four extraction stages. The protocol text and the schema come first in every
prompt (same prefix for all calls, so the provider can cache it); the stage task comes last."""

from __future__ import annotations

import json
from typing import Any

COMMON = """\
RULES FOR EVERY STAGE

You are building an MTB protocol schedule definition (schema v3 above) from the protocol text above:
everything the protocol says about when things happen to a participant, and why. It is not a
summary of the whole protocol.

- Use only what the protocol says. Never guess, round, or fill in a "usual" value. When the schema
  needs something the protocol does not give (a window, a count, how months are counted, which
  participants a study-level rule applies to, which of two rules wins), write a pending node
  {"kind": "pending", "issue": "<open item id>"} where the schema allows one, otherwise leave the
  optional field out, and add an open item that says exactly what is missing.
- Never drop something the protocol says about timing because the schema cannot hold it. Add an open
  item with reason "unsupported" that quotes it.
- Every collection is a JSON object keyed by id. Ids are short snake_case: a letter first, then
  letters, digits, "_", "." or "-" (day1, cycle, ct_scan, r_tox_hold, oi_survival_window).
- Refer only to ids that already exist in the document so far, that you define in this reply, or that
  a later stage will define (activities in stage 2; rules, doses and calculations in stage 3).
- Every element with a "source" field cites evidence ids. Add each piece of evidence to "evidence" as
  {"page": N, "quote": "...", "kind": "text" | "table_cell" | "footnote" | "figure"}, plus "section",
  "table", "row", "column" or "footnote" when useful. Copy the quote character for character from that
  page: the shortest passage that supports the element, at most 300 characters; join two pieces of the
  same page with "...". A program checks every quote against the page text. Do not write "document"
  or "verification"; the program adds them.
- Visit days, weeks, months and years are calendar spans: {"kind": "calendar", "amount": 14, "unit":
  "day", "calendar": "site"}. A month or year span also needs "missingDay" (what happens to the 31st
  in a 30-day month); if the protocol does not say, use a pending node. Hours, minutes and "exactly
  24 hours" are elapsed spans: {"kind": "elapsed", "amount": 2, "unit": "hour"}.
- Windows: early and late go together in "window". A one-sided limit ("no later than Day 14", "at
  least 7 days after") is a bound. A window the protocol does not state is windowStatus "unstated",
  never 0.
- How the program reads some fields:
  - candidate_time and candidate_value mean the occurrence or record being evaluated.
  - For an activity with a parent, select "same_index" means the parent occurrence it belongs to.
  - In a repeat, stages[].fromIndex is the occurrence whose gap uses the new step.
  - Track.entry on a repeating track is checked before every occurrence (a cycle starts only when it
    holds).
  - metric "consecutive" counts the latest unbroken run.
  - Anything a rule does not target keeps its schedule.
"""

SHAPES = """\
SHAPES THAT COME UP OFTEN (ids are examples)

Day 14 visit, -2/+5 days:
{"label":"Day 14","kind":"visit","schedule":{"kind":"once","timing":{"target":{"kind":"study_day","from":{"kind":"anchor","anchor":"day1"},"day":14},"window":{"early":{"kind":"calendar","amount":2,"unit":"day","calendar":"site"},"late":{"kind":"calendar","amount":5,"unit":"day","calendar":"site"},"inclusive":true},"windowStatus":"stated"}},"source":["e12"]}

Visits on Days 1, 8 and 15 from one anchor, with per-visit windows:
{"kind":"series","from":{"kind":"anchor","anchor":"day1"},"offsets":[{"studyDay":1},{"studyDay":8},{"studyDay":15}],"labels":["V2","V3","V4"],"windows":[null,{"early":{"kind":"calendar","amount":1,"unit":"day","calendar":"site"},"late":{"kind":"calendar","amount":1,"unit":"day","calendar":"site"},"inclusive":true},null],"windowStatus":"stated"}

21-day cycles from the actual start of the previous cycle, until progression, only when ANC >= 1.5:
{"label":"Cycle","kind":"cycle","parent":"treatment","entry":{"kind":"compare","left":{"kind":"fact_value","fact":"anc","select":"last"},"op":"gte","right":{"kind":"literal","value":1.5,"unit":"10^9/L"}},"repeat":{"basis":"previous_actual","step":{"kind":"calendar","amount":21,"unit":"day","calendar":"site"},"count":null,"until":{"kind":"event_presence","fact":"progression","expects":"present","from":{"kind":"anchor","anchor":"day1"},"through":{"kind":"candidate_time","basis":"target"}},"openEnded":true,"showAhead":3,"indexOrigin":1},"numbering":{"pattern":"C{n}","startAt":1},"source":["e5"]}

Cycle Day 8 dose (C{n}D8):
{"label":"Day 8 dose","kind":"administration","track":"cycle","schedule":{"kind":"once","timing":{"target":{"kind":"shift","from":{"kind":"track_time","track":"cycle","select":"current","edge":"start","basis":"actual"},"by":{"kind":"calendar","amount":7,"unit":"day","calendar":"site"}},"windowStatus":"unstated"}},"dose":{"dose":"drug_a_levels","component":"drug_a"},"source":["e6"]}

A procedure marked at visits 1, 3 and 5 of the visit series "visits":
{"label":"ECG","kind":"assessment","parent":"visits","occursIn":{"indices":[1,3,5]},"schedule":{"kind":"once","timing":{"target":{"kind":"occurrence_time","activity":"visits","select":"same_index","basis":"target","episode":"current"},"windowStatus":"exact"}},"source":["e7"]}

PK 1 and 4 hours after the end of infusion, +-10 minutes:
{"kind":"series","from":{"kind":"occurrence_time","activity":"infusion","select":"same_index","basis":"actual_end","episode":"current"},"offsets":[{"kind":"elapsed","amount":1,"unit":"hour"},{"kind":"elapsed","amount":4,"unit":"hour"}],"labels":["EOI+1h","EOI+4h"],"window":{"early":{"kind":"elapsed","amount":10,"unit":"minute"},"late":{"kind":"elapsed","amount":10,"unit":"minute"},"inclusive":true},"windowStatus":"stated"}

Safety follow-up 30 days after the last actual dose (activated by a rule):
{"label":"Safety follow-up","kind":"visit","schedule":{"kind":"triggered","timing":{"target":{"kind":"shift","from":{"kind":"occurrence_time","activity":"dose","select":"last","basis":"actual_start","episode":"current","where":{"kind":"candidate_status","status":"completed"}},"by":{"kind":"calendar","amount":30,"unit":"day","calendar":"site"}},"windowStatus":"unstated"}},"source":["e9"]}

Grade 3 or higher adverse event: hold dosing until grade 1 or lower:
{"label":"Hold for grade >= 3","trigger":{"kind":"fact_recorded","fact":"ae","basis":"occurred","qualifier":{"kind":"compare","left":{"kind":"fact_value","fact":"ae","select":"triggering","field":"grade"},"op":"gte","right":{"kind":"literal","value":3}}},"scope":"participant","actions":[{"kind":"pause","target":{"activity":"dose","occurrences":"all_future"},"resumeAt":null,"resumeWhen":{"kind":"compare","left":{"kind":"fact_value","fact":"ae","select":"triggering","field":"grade"},"op":"lte","right":{"kind":"literal","value":1}},"onResume":"shift"}],"once":"every_time","source":["e10"]}

Two consecutive missed visits: investigator decides:
{"label":"Two missed visits","trigger":{"kind":"activity_status","activity":"visits","status":"missed"},"condition":{"kind":"compare","left":{"kind":"metric","op":"consecutive","series":{"kind":"occurrences","activity":"visits","episode":"current","where":{"kind":"candidate_status","status":"missed"}},"orderBy":"occurrence_index"},"op":"gte","right":{"kind":"literal","value":2}},"scope":"participant","actions":[{"kind":"request_input","fact":"continue_decision","roles":["pi"]}],"once":"every_time","source":["e11"]}

Something unstated:
"windowStatus":"pending","issue":"oi_fu_window"  together with
"oi_fu_window":{"reason":"missing_protocol_detail","description":"No window is given for the 12-weekly survival contact.","affects":[{"collection":"activities","id":"survival_call"}],"source":["e9"],"blocking":false}
"""

STAGES: dict[str, dict[str, Any]] = {
    "frame": {
        "keys": ["protocol", "calendars", "conventions", "tracks", "anchors", "facts", "evidence", "openItems"],
        "task": """\
STAGE 1 OF 4: THE FRAME

Return one JSON object with exactly these keys: protocol, calendars, conventions, tracks, anchors,
facts, evidence, openItems.

- protocol: title, identifier, versionLabel, amendment, date, registryIds, design (allocation,
  blinding, masterProtocol; allocationCalculation only if stage 3 will define that calculation),
  source. Leave out primaryDocument; the program adds it.
- calendars: usually one, "site".
  - timezone: "site_local", unless the protocol uses participant local time or names a zone.
  - nonWorkingWeekdays: only as stated (else []).
  - holidaySource: "none" when the protocol never mentions working days or holidays; "pending" when it
    mentions them without saying which.
  - nonexistentTime and ambiguousTime: "review" unless stated.
- conventions:
  - dayNumbering: for each anchor the protocol counts days or weeks from, whether it is Day 0 or
    Day 1, whether there is a Day 0 before Day 1, and Week 0 or Week 1.
  - defaultCalendar.
- tracks: the participant's whole path.
  - Being on study: kind study, id on_study.
  - Screening: kind episode; maxOccurrences when re-screening is limited; numbering when new IDs are
    given.
  - Arms, cohorts and groups: entry is a condition on the assignment fact. Siblings a participant
    can only be in one of (arms; infected versus control cohorts) get concurrency "exclusive".
  - Periods and phases in order: order, next with conditions, duration (nominal, min, max),
    start/end timing.
  - Cycles: kind cycle; parent is the treatment phase; repeat with step and count or until; basis
    previous_actual when each cycle counts from the actual start of the previous one; entry for
    criteria checked before every cycle; numbering.
  - Courses for re-treatment, and components for each drug of a combination.
  - Substudies and independent streams: concurrency parallel.
  - Crossover sequences: kind sequence, with sequences and sequenceFact.
  - Follow-up.
- anchors: dates the schedule counts from (consent, randomization, surgery, transplant, ...).
  - Use fact_time for recorded events and assignments.
  - Add the allowed range as bounds ("randomization within 28 days after consent").
  - Anchors set by a visit or dose (Day 1 = first dose) are added in stage 2, not here.
- facts: everything recorded that the schedule depends on.
  - Assignments: arm, cohort, sequence, dose level.
  - Events with fields: adverse event (grade, seriousness, causality, term), SAE, progression,
    relapse, response, pregnancy (subject "partner" for a partner's pregnancy), hospitalization,
    surgery, withdrawal, treatment discontinuation, death, lost to follow-up.
  - Measured values: valueType quantity with unit; a field uln when limits are multiples of ULN.
  - Decisions: valueType decision with choices; captureRoles is who records it, approvalRoles is who
    must approve.
  - Consent and participant answers.
  - Site, cohort and study facts: arm open, cohort escalation decision, study closed.
  - capture staff needs captureRoles.
""",
    },
    "activities": {
        "keys": ["activities", "anchors", "facts", "evidence", "openItems"],
        "task": """\
STAGE 2 OF 4: ACTIVITIES AND THEIR TIMING

Return one JSON object with exactly these keys: activities, anchors, facts, evidence, openItems.
Use anchors and facts only for new ids.

Read the schedule of activities tables, their footnotes, and the text on visits, procedures, timing
and windows.

- Visits:
  - Group visits that count from the same anchor into one activity with a series schedule. Offsets
    use the protocol's own numbering ({"studyDay": 15}) or spans. Labels are the visit names in the
    same order. Give windows per visit.
  - A visit that repeats ("every 8 weeks until progression") uses a repeat schedule.
  - Visits inside cycles belong to the cycle track and count from track_time of the current cycle.
- Procedures and assessments done at a visit: one activity each.
  - kind: procedure, assessment, sample or administration.
  - parent: the visit activity.
  - occursIn: the 1-based visit occurrences where the table marks it, or a selection such as
    {"everyNth": 4, "startingAt": 4} or {"from": 1, "to": 6}.
  - schedule: once at occurrence_time(parent, "same_index", "target") with windowStatus "exact",
    unless it has its own timing (pre-dose, within 72 hours before dosing, 2 hours after the end of
    infusion).
- Intraday timepoints (PK, ECG after dose): a series from occurrence_time of the dose activity (basis
  actual_start or actual_end, as stated), with elapsed offsets and the stated window.
- Conditional activities:
  - when: the condition.
  - requirement: optional or if_indicated, with decidedBy.
  - subject: partner or offspring when it is not the participant's own data.
- Activities that exist only after something happens use schedule triggered, timed from trigger_time
  or the stated reference. Stage 3 writes the rules that start them. Examples: end-of-treatment visit,
  safety follow-up after the last dose, survival contacts, weekly CBC after neutropenia, unscheduled
  visits, and obligations such as "report SAEs within 24 hours of awareness".
- Also record when stated:
  - modality and alternatives (phone, home, local lab), and prep (fasting);
  - validity of earlier results ("labs within 72 hours may be used");
  - order (V3 after V2, minGap), combine, and attempts for contacts;
  - dose (dose ladder id and component) for administrations.
- Add anchors that come from activity occurrences here (Day 1 = first actual dose: occurrence_time
  with select "first" and basis "actual_start").
""",
    },
    "rules": {
        "keys": ["rules", "doses", "precedence", "calculations", "activities", "facts", "evidence", "openItems"],
        "task": """\
STAGE 3 OF 4: RULES, DOSES AND DECISIONS

Return one JSON object with exactly these keys: rules, doses, precedence, calculations, activities,
facts, evidence, openItems. Use activities and facts only for new ids.

- rules: everything of the form "if this happens":
  - toxicity holds, delays and dose reductions, with their limits;
  - missed visits and doses;
  - re-screening, rescue, re-treatment and switching;
  - progression, treatment discontinuation and withdrawal (end_participation, with keep for what
    still happens);
  - pregnancy, and AE/SAE follow-up and reporting;
  - investigator, sponsor and committee decisions;
  - study-level events (scope cohort, arm, site or study, with appliesTo);
  - protocol version changes.
- A rule is a trigger, a condition and actions.
  - trigger: fact_recorded, activity_status, time_reached, condition_became_true, track_event or
    first_of.
  - Target exactly what changes: occurrences (current, next, nextN, all_future, indices), and
    components for one drug of a combination. Everything not targeted keeps its schedule, so do not
    add rules to say so.
  - Branches of one event are separate rules, told apart by their conditions.
  - once: every_time, per_episode or per_participant. maxApplications for limits ("at most two dose
    reductions"). authorization when someone must approve (roles, decisionFact).
  - pause.onResume says what happens to the held time: shift, skip, restart_occurrence,
    continue_remaining, next_occurrence or unchanged; pending if not stated.
- doses: the dose levels table for each drug: levels in the protocol's order, start level,
  belowLowest, intraParticipantEscalation.
- precedence: only when the protocol says which rule wins. Use mode pending, with an open item, when
  two parts of the protocol contradict each other.
- calculations: kind external for allocation done by a randomization system, or model-based dose
  finding (CRM, BOIN); the schedule reads the recorded result. Do not write calc_v1 programs; a
  timing rule the schema cannot hold is an open item with reason unsupported.
- Triggered activities that a rule starts but that do not exist yet: add them under activities.
""",
    },
    "coverage": {
        "keys": ["coverage", "openItems", "evidence"],
        "task": """\
STAGE 4 OF 4: COVERAGE CHECK

Return one JSON object with exactly these keys: coverage, openItems, evidence.

- coverage: a list with one entry for every topic in the schema's Topic list. state is one of:
  - captured: the document holds it; cite source.
  - verified_absent: you checked and the protocol has none; say where you looked in note.
  - conflict: cite both passages.
  - unreadable, or unreviewed.
- Re-read the protocol for anything about timing or the schedule that the document does not hold
  yet. Add an open item for each, quoting it: reason unsupported or missing_protocol_detail, blocking
  true when dates depend on it. Do not repeat open items the document already has.
""",
    },
}

ORDER = ["frame", "activities", "rules", "coverage"]


def prefix(markdown: str, schema_json: dict[str, Any]) -> str:
    return (
        "PROTOCOL TEXT\n=============\nRead from the PDF. '<!-- Page N -->' starts physical page N of the PDF. "
        "'PDF text (exact)' is the page's own text. Tables, text read from pictures and text read from page images "
        "were read by LlamaParse and can contain reading errors: where they differ from the PDF text, the PDF text "
        "is right. Quote from the PDF text when it holds the passage.\n\n"
        + markdown
        + "\n\n=============\nSCHEMA (JSON Schema 2020-12, MTB protocol schedule definition v3)\n=============\n"
        + json.dumps(schema_json, ensure_ascii=False, separators=(",", ":"))
        + "\n\n" + COMMON + "\n" + SHAPES
    )


def compact_document(document: dict[str, Any]) -> dict[str, Any]:
    """The document so far, with evidence shortened to page numbers to save space."""
    out = {key: value for key, value in document.items() if key not in ("evidence", "documents")}
    out["evidence"] = {key: {"page": value.get("page")} for key, value in (document.get("evidence") or {}).items()}
    return out


def stage_prompt(stage: str, markdown: str, schema_json: dict[str, Any], document: dict[str, Any],
                 still_to_define: list[str], previous: Any = None, problems: list[str] | None = None) -> str:
    spec = STAGES[stage]
    parts = [prefix(markdown, schema_json), "\n", spec["task"]]
    parts.append("\nDOCUMENT SO FAR\n" + json.dumps(compact_document(document), ensure_ascii=False, separators=(",", ":")))
    if still_to_define:
        parts.append("\nIDS ALREADY USED BUT NOT DEFINED YET (define them if this stage owns them):\n" + "\n".join(still_to_define))
    if previous is not None:
        parts.append("\nYOUR PREVIOUS REPLY FOR THIS STAGE\n" + json.dumps(previous, ensure_ascii=False, separators=(",", ":")))
        parts.append("\nPROBLEMS FOUND IN IT\n" + "\n".join(f"- {p}" for p in problems or []))
        parts.append("\nReturn the whole corrected reply for this stage (all keys, all items), fixing every problem."
                     " Keep items that had no problem unchanged.")
    parts.append(f"\nREPLY FORMAT\nOne JSON object with exactly these keys: {', '.join(spec['keys'])}.")
    return "\n".join(parts)
