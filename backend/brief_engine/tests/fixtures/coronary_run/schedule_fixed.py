"""Schedule engine for the spec method (2026-12-10). This file is a TEMPLATE: specmethod/engine.py fills the four
placeholders and the result is one trial's self-contained schedule.py (template_runner's sandbox allows no imports
beyond the standard library, so the engine travels with every trial). Grown from .tmp/hand-runs/generic_schedule.py.

Dates: Day 1 (or Day 0 with SPEC day_zero) = the anchor visit (its actual date once attended, else SPEC anchor_input).
A fixed visit with `from` counts from that visit's actual date (else its target); otherwise from the anchor. Windows
are wb days before and wa days after. Screening: the screening date, window Day dfrom..dto. Month visits: anchor +
n calendar months. Entered visits: dated by staff. Event visits: added by an ending; with `waits_for` they show as
undated until that input is entered. Endings (date order) cancel later visits, keep `keep`, add visits; once
participation has ended, later endings change nothing. Holds put a visit (and visits counted from it) on hold.
Each S-rule's state comes from its WHEN clause: "always", "<input> is <value>", "<input> yes|no", "<input> entered".
HOOKS (written per protocol) run last; each names its rule and may change rows, add flags and mark its rule acting.

Fixes over generic_schedule.py: an undated visit is cancelled by an ending only when no visit listed after it is dated
on or before the ending (discharge before a death stays); endings after the end of participation add nothing.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

RULES = {'S1': {'ids': ['OR'], 'when': 'always', 'then': 'Day 0 = surgery_date (OR, actual once attended); visit days count from it'}, 'S2': {'ids': ['OR'], 'when': 'always', 'then': 'the surgery on OR Day is the only intervention; it moves no other visit'}, 'S3': {'ids': ['main'], 'when': 'always', 'then': 'one schedule for all patients'}, 'S4': {'ids': ['HOSP', 'PRE', 'DIS'], 'when': 'always', 'then': 'Baseline and hospitalization from PRE to DIS'}, 'S5': {'ids': ['FU', 'D30', 'FINAL'], 'when': 'always', 'then': 'Follow-up from D30 to FINAL'}, 'S6': {'ids': ['PRE', 'OR'], 'when': 'always', 'then': 'PRE has no stated day: staff enter its date (C3)'}, 'S7': {'ids': ['OR'], 'when': 'always', 'then': 'OR target = surgery_date (Day 0)'}, 'S8': {'ids': ['D1', 'OR', 'eligible'], 'when': 'always', 'then': 'D1 target = surgery_date + 1 day (C8)'}, 'S9': {'ids': ['D2', 'OR', 'do_tests'], 'when': 'always', 'then': 'D2 target = surgery_date + 2 days (C8)'}, 'S10': {'ids': ['DIS', 'OR'], 'when': 'always', 'then': 'DIS has no stated day: staff enter the discharge date (C4)'}, 'S11': {'ids': ['D30', 'OR'], 'when': 'always', 'then': 'D30 target = surgery_date + 30 days; no window stated (C2)'}, 'S12': {'ids': ['M6', 'OR'], 'when': 'always', 'then': 'M6 target = surgery_date + 6 calendar months (C7); no window stated (C2)'}, 'S13': {'ids': ['Y1', 'OR'], 'when': 'always', 'then': 'Y1 target = surgery_date + 12 calendar months (C7); no window stated (C2)'}, 'S14': {'ids': ['Y2', 'OR'], 'when': 'always', 'then': 'Y2 target = surgery_date + 24 calendar months; only until the common end date (E3)'}, 'S15': {'ids': ['Y3', 'OR'], 'when': 'always', 'then': 'Y3 target = surgery_date + 36 calendar months; only until the common end date (E3)'}, 'S16': {'ids': ['Y4', 'OR'], 'when': 'always', 'then': 'Y4 target = surgery_date + 48 calendar months; only until the common end date (E3)'}, 'S17': {'ids': ['Y5', 'OR'], 'when': 'always', 'then': 'Y5 target = surgery_date + 60 calendar months; only until the common end date (E3, C1, C9)'}, 'S18': {'ids': ['Y6', 'OR'], 'when': 'always', 'then': 'Y6 target = surgery_date + 72 calendar months; only until the common end date (E3, C1)'}, 'S19': {'ids': ['Y7', 'OR'], 'when': 'always', 'then': 'Y7 target = surgery_date + 84 calendar months; only until the common end date (E3, C1)'}, 'S20': {'ids': ['FINAL', 'OR'], 'when': 'always', 'then': 'FINAL is added on common_end_date when it is entered (E3)'}, 'S21': {'ids': ['OR', 'D1'], 'when': 'always', 'then': 'D1 target = surgery_date + 1 day (C8)'}, 'S22': {'ids': ['OR', 'D2'], 'when': 'always', 'then': 'D2 target = surgery_date + 2 days (C8)'}, 'S23': {'ids': ['OR', 'D30'], 'when': 'always', 'then': 'D30 target = surgery_date + 30 days; no window stated (C2)'}, 'S24': {'ids': ['OR', 'M6'], 'when': 'always', 'then': 'M6 target = surgery_date + 6 calendar months (C7); no window stated (C2)'}, 'S25': {'ids': ['OR', 'Y1'], 'when': 'always', 'then': 'Y1 target = surgery_date + 12 calendar months (C7); no window stated (C2)'}, 'S26': {'ids': ['OR', 'Y2'], 'when': 'always', 'then': 'Y2 target = surgery_date + 24 calendar months; only until the common end date (E3)'}, 'S27': {'ids': ['OR', 'Y3'], 'when': 'always', 'then': 'Y3 target = surgery_date + 36 calendar months; only until the common end date (E3)'}, 'S28': {'ids': ['OR', 'Y4'], 'when': 'always', 'then': 'Y4 target = surgery_date + 48 calendar months; only until the common end date (E3)'}, 'S29': {'ids': ['OR', 'Y5'], 'when': 'always', 'then': 'Y5 target = surgery_date + 60 calendar months; only until the common end date (E3, C1, C9)'}, 'S30': {'ids': ['OR', 'Y6'], 'when': 'always', 'then': 'Y6 target = surgery_date + 72 calendar months; only until the common end date (E3, C1)'}, 'S31': {'ids': ['OR', 'Y7'], 'when': 'always', 'then': 'Y7 target = surgery_date + 84 calendar months; only until the common end date (E3, C1)'}, 'S32': {'ids': ['A1', 'PRE'], 'when': 'always', 'then': 'assignment 1:1 (permuted blocks of 2, 4 or 6, stratified by centre): off-pump CABG, on-pump CABG; no date change'}, 'S33': {'ids': ['D1', 'PRE', 'OR'], 'when': 'eligible yes', 'then': 'randomized (off-pump or on-pump); surgery and all follow-up visits as planned'}, 'S34': {'ids': ['D1', 'PRE'], 'when': 'eligible no', 'then': 'not eligible: not randomized; every visit after the baseline is cancelled'}, 'S35': {'ids': ['D2', 'PRE', 'DIS', 'D30', 'Y1', 'FINAL'], 'when': 'do_tests yes', 'then': 'EuroQoL, MoCA, Trail Making Test and DSST at baseline, discharge, Day 30, Year 1 and final visit; all must be completed once started'}, 'S36': {'ids': ['D2', 'PRE'], 'when': 'do_tests no', 'then': 'no EuroQoL or neurocognitive tests; no date change'}, 'S37': {'ids': ['E1', 'default'], 'when': 'discontinued_date entered', 'then': 'follow-up visits after discontinued_date are cancelled (C6)'}, 'S38': {'ids': ['E2', 'default'], 'when': 'death_date entered', 'then': 'every visit after death_date is cancelled (C6)'}, 'S39': {'ids': ['E3', 'FINAL', 'Y2', 'Y3', 'Y4', 'Y5', 'Y6', 'Y7', 'default'], 'when': 'common_end_date entered', 'then': 'yearly calls after common_end_date are cancelled; the final follow-up visit is on common_end_date'}, 'S40': {'ids': ['C1'], 'when': 'always', 'then': 'resolved: Until the common end date, up to 7 years (Section 5.3)'}, 'S41': {'ids': ['C2'], 'when': 'always', 'then': 'resolved: No windows: each visit shows its target date only.'}, 'S42': {'ids': ['C3'], 'when': 'always', 'then': 'resolved: Staff enter the baseline visit date; it is before surgery.'}, 'S43': {'ids': ['C4'], 'when': 'always', 'then': 'resolved: Staff enter the discharge date.'}, 'S44': {'ids': ['C5'], 'when': 'always', 'then': 'resolved: Optional, decided before randomization'}, 'S45': {'ids': ['C6'], 'when': 'always', 'then': 'resolved: Cancel every later visit'}, 'S46': {'ids': ['C7'], 'when': 'always', 'then': 'resolved: Calendar months after the surgery date (6, 12, 24, ... months).'}, 'S47': {'ids': ['C8'], 'when': 'always', 'then': 'resolved: Surgery day is Day 0; Day 1 and Day 2 are the next two days.'}, 'S48': {'ids': ['C9'], 'when': 'always', 'then': 'resolved: Telephone call; the final visit is the clinic visit'}, 'S49': {'ids': ['C10'], 'when': 'always', 'then': 'resolved: Yes, as the table shows (Pre-op, 30 Day, Final Visit)'}, 'S50': {'ids': ['surgery_date'], 'when': 'surgery_date entered', 'then': 'Day 0 (OR Day (CABG surgery)).'}, 'S51': {'ids': ['arm'], 'when': 'arm entered', 'then': 'Surgical allocation given by the IVRS at randomization'}, 'S52': {'ids': ['actual_visit_dates'], 'when': 'actual_visit_dates entered', 'then': 'Actual visit dates.'}, 'S53': {'ids': ['missed_visits'], 'when': 'missed_visits entered', 'then': 'Visits whose window passed without a visit.'}}
SPEC = {'anchor': 'OR', 'anchor_input': 'surgery_date', 'screen_input': None, 'ends': [{'input': 'eligible', 'value': False, 'why': 'not eligible (not randomized)', 'after': 'PRE', 'after_all': True, 'keep': ['PRE']}, {'input': 'discontinued_date', 'value': None, 'why': 'follow-up discontinued', 'after': None, 'after_all': False, 'keep': []}, {'input': 'death_date', 'value': None, 'why': 'death', 'after': None, 'after_all': False, 'keep': []}, {'input': 'common_end_date', 'value': None, 'why': 'study common end date', 'after': None, 'after_all': False, 'keep': [], 'add': [{'visit': 'FINAL', 'offset': 0, 'from': None, 'wb': 0, 'wa': 0, 'note': 'final follow-up visit at the common end date'}]}], 'holds': [], 'example_base': {'surgery_date': '2026-03-02', 'actual_visit_dates': {'OR': '2026-03-02'}, 'missed_visits': {}, 'events': [], 'today': '2026-03-03'}, 'rule_examples': {}, 'day_zero': True, 'visits': [{'id': 'PRE', 'name': 'Pre-op baseline (eligibility, consent, randomization)', 'kind': 'entered', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': None, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'HOSP', 'timing': 'Baseline (preoperative) visit: eligibility confirmed, informed consent, baseline data, then randomization before surgery', 'rule': 'PRE has no stated day: staff enter its date (C3)', 'note': 'Eligibility, consent, baseline data, randomization (before surgery)', 'blocks': ['p18_b2', 'p19_b3']}, {'id': 'OR', 'name': 'OR Day (CABG surgery)', 'kind': 'fixed', 'day': 0, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': None, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'HOSP', 'timing': 'Day of CABG surgery (off-pump or on-pump as randomized)', 'rule': 'OR target = surgery_date (Day 0)', 'note': 'Surgery; details of surgical procedure recorded', 'blocks': ['p19_b3', 'p15_b5']}, {'id': 'D1', 'name': 'Post-op Day 1', 'kind': 'fixed', 'day': 1, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': None, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'HOSP', 'timing': 'postoperative day 1 (CK-MB)', 'rule': 'D1 target = surgery_date + 1 day (C8)', 'note': 'CK-MB', 'blocks': ['p18_b4', 'p19_b3']}, {'id': 'D2', 'name': 'Post-op Day 2', 'kind': 'fixed', 'day': 2, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': None, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'HOSP', 'timing': 'postoperative day 2 (CK-MB)', 'rule': 'D2 target = surgery_date + 2 days (C8)', 'note': 'CK-MB', 'blocks': ['p18_b4', 'p19_b3']}, {'id': 'DIS', 'name': 'Discharge', 'kind': 'entered', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': None, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'HOSP', 'timing': 'at discharge from the index hospitalization', 'rule': 'DIS has no stated day: staff enter the discharge date (C4)', 'note': 'Medical history, outcome events, creatinine (peak post-op), optional tests', 'blocks': ['p18_b7', 'p19_b3']}, {'id': 'D30', 'name': '30 Day follow-up (clinic)', 'kind': 'fixed', 'day': 30, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': None, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': 'Day 30 after surgery, clinic visit (may be by telephone if the patient cannot attend)', 'rule': 'D30 target = surgery_date + 30 days; no window stated (C2)', 'note': 'Clinic visit; telephone allowed if the patient lives out of town or cannot attend', 'blocks': ['p18_b6', 'p19_b3']}, {'id': 'M6', 'name': '6 Month telephone follow-up', 'kind': 'month', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': 6, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': '6 months after surgery, by telephone', 'rule': 'M6 target = surgery_date + 6 calendar months (C7); no window stated (C2)', 'note': 'Telephone', 'blocks': ['p18_b6', 'p19_b3']}, {'id': 'Y1', 'name': 'Year 1 follow-up (clinic)', 'kind': 'month', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': 12, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': '1 year after surgery, clinic visit (may be by telephone if the patient cannot attend)', 'rule': 'Y1 target = surgery_date + 12 calendar months (C7); no window stated (C2)', 'note': 'Clinic visit; creatinine', 'blocks': ['p18_b6', 'p19_b3']}, {'id': 'Y2', 'name': 'Year 2 telephone follow-up', 'kind': 'month', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': 24, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': '2 years after surgery, by telephone', 'rule': 'Y2 target = surgery_date + 24 calendar months; only until the common end date (E3)', 'note': 'Telephone', 'blocks': ['p18_b6', 'p19_b3', 'p19_b4']}, {'id': 'Y3', 'name': 'Year 3 telephone follow-up', 'kind': 'month', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': 36, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': '3 years after surgery, by telephone', 'rule': 'Y3 target = surgery_date + 36 calendar months; only until the common end date (E3)', 'note': 'Telephone', 'blocks': ['p18_b6', 'p19_b3', 'p19_b4']}, {'id': 'Y4', 'name': 'Year 4 telephone follow-up', 'kind': 'month', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': 48, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': '4 years after surgery, by telephone', 'rule': 'Y4 target = surgery_date + 48 calendar months; only until the common end date (E3)', 'note': 'Telephone', 'blocks': ['p19_b3', 'p19_b4']}, {'id': 'Y5', 'name': 'Year 5 telephone follow-up', 'kind': 'month', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': 60, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': '5 years after surgery; yearly telephone follow-up until the common end date (5 year / final visit, C9)', 'rule': 'Y5 target = surgery_date + 60 calendar months; only until the common end date (E3, C1, C9)', 'note': 'Telephone (see C9)', 'blocks': ['p18_b6', 'p19_b4']}, {'id': 'Y6', 'name': 'Year 6 telephone follow-up', 'kind': 'month', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': 72, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': '6 years after surgery, by telephone, only for patients still followed before the common end date', 'rule': 'Y6 target = surgery_date + 72 calendar months; only until the common end date (E3, C1)', 'note': 'Telephone; only if before the common end date', 'blocks': ['p19_b4']}, {'id': 'Y7', 'name': 'Year 7 telephone follow-up', 'kind': 'month', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': 84, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': '7 years after surgery, by telephone, only for the first patients recruited', 'rule': 'Y7 target = surgery_date + 84 calendar months; only until the common end date (E3, C1)', 'note': 'Telephone; only if before the common end date', 'blocks': ['p19_b4']}, {'id': 'FINAL', 'name': 'Final follow-up visit (clinic)', 'kind': 'event', 'day': None, 'week': None, 'wb': None, 'wa': None, 'dfrom': None, 'dto': None, 'months': None, 'months_to': None, 'from': None, 'only_if': None, 'dose': False, 'period': 'FU', 'timing': "at the study's common end date (clinic visit; telephone allowed if the patient cannot attend)", 'rule': 'FINAL is added on common_end_date when it is entered (E3)', 'note': 'Clinic visit: outcome events, creatinine, ECG, optional tests', 'blocks': ['p19_b3', 'p19_b4', 'p18_b6']}], 'decisions': [{'id': 'D1', 'at': 'PRE'}, {'id': 'D2', 'at': 'PRE'}], 'events': [{'id': 'E1', 'inputs': ['discontinued_date']}, {'id': 'E2', 'inputs': ['death_date']}, {'id': 'E3', 'inputs': ['common_end_date']}], 'inputs': [{'id': 'surgery_date', 'type': 'date', 'stage': 'initial'}, {'id': 'eligible', 'type': 'bool', 'stage': 'PRE'}, {'id': 'arm', 'type': 'choice', 'stage': 'PRE'}, {'id': 'do_tests', 'type': 'bool', 'stage': 'PRE'}, {'id': 'discontinued_date', 'type': 'date', 'stage': 'any'}, {'id': 'death_date', 'type': 'date', 'stage': 'any'}, {'id': 'common_end_date', 'type': 'date', 'stage': 'any'}, {'id': 'actual_visit_dates', 'type': 'map', 'stage': 'ongoing'}, {'id': 'missed_visits', 'type': 'map', 'stage': 'ongoing'}], 'paths': [{'id': 'P2', 'if': ['eligible', False], 'example': None}, {'id': 'P3', 'if': ['discontinued_date'], 'example': None}, {'id': 'P4', 'if': ['death_date'], 'example': None}, {'id': 'P5', 'if': ['common_end_date'], 'example': None}, {'id': 'P1', 'if': None, 'example': None}]}
BRIEF_DISAGREEMENTS = [{'item': 'C1', 'json_says': 'Yearly telephone calls are shown up to Year 7 and stop at the common end date once it is entered (Section 5.3).', 'text_says': 'Two different follow-up lengths are stated: 4 to 6 years in Section 3.2, 3 to 7 years (until the common end date) in Section 5.3.', 'page': 14, 'quote': 'The follow-up will be a minimum of 4 years and a maximum of 6 years, for an average of 5 years.', 'used': 'Yearly telephone calls are shown up to Year 7 and stop at the common end date once it is entered (Section 5.3).'}, {'item': 'C5', 'json_says': 'Optional, decided with the participant before randomization (input do_tests).', 'text_says': "The EuroQoL and neurocognitive tests are optional in Section 5.2 but 'administered to all patients' in Section 5.6.2.", 'page': 18, 'quote': 'however, they are not mandatory', 'used': 'Optional, decided with the participant before randomization (input do_tests).'}, {'item': 'C9', 'json_says': 'Year 5 is a telephone call like the other years; the final visit at the common end date is the clinic visit with creatinine.', 'text_says': "Section 5.2 names a 5 year clinic visit and '5 year/final' creatinine, but the table and Section 5.3 have yearly telephone calls after Year 1 and one final clinic visit at the common end date.", 'page': 18, 'quote': 'The 30 day, 1 year and final follow-up visits will be clinic visits.', 'used': 'Year 5 is a telephone call like the other years; the final visit at the common end date is the clinic visit with creatinine.'}, {'item': 'C10', 'json_says': 'ECG at Pre-op, 30 Day and Final Visit (the table)', 'text_says': "ECG visits (rule R9): the spec says 'ECG pre-op and at 30 days', the protocol says 'the schedule table also marks ECG at the Final Visit' (sweep p17-20).", 'page': 19, 'quote': 'ECG', 'used': 'ECG at Pre-op, 30 Day and Final Visit (the table)'}]

VIS = {v["id"]: v for v in SPEC["visits"]}
ORDER = [v["id"] for v in SPEC["visits"]]
DEC_AT = {d["id"]: d["at"] for d in SPEC["decisions"]}
INPUT_TYPE = {i["id"]: i["type"] for i in SPEC["inputs"]}


def _concerns(rule, visit):
    ids = RULES[rule]["ids"]
    return visit in ids or any(DEC_AT.get(i) == visit for i in ids)


RULES_AT = {v: [r for r in RULES if _concerns(r, v)] for v in VIS}
VISITLESS = [r for r in RULES if not any(_concerns(r, v) for v in VIS)]


def _num(s):
    return int(s[1:]) if s[1:].isdigit() else 10 ** 6


def _rule_for(iid, value=None):
    """The S-rule whose WHEN clause is about this input (and value)."""
    want = [f"{iid} entered"] if value is None else [f"{iid} is {value}", f"{iid} {'yes' if value is True else 'no' if value is False else value}"]
    for r, x in RULES.items():
        if x["when"].strip() in want:
            return r
    for r, x in RULES.items():
        if x["when"].strip().startswith(iid):
            return r
    return next(iter(RULES))


def _d(value):
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _iso(d):
    return d.isoformat() if d else None


def _b(value):
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "y", "1")
    return bool(value)


def _value(inputs, iid):
    """An input's value: the top-level entry, else the latest event that carries it."""
    v = inputs.get(iid)
    if v in (None, ""):
        for e in inputs.get("events") or []:
            if isinstance(e, dict) and e.get(iid) not in (None, ""):
                v = e.get(iid)
    if INPUT_TYPE.get(iid) == "bool":
        return _b(v)
    if INPUT_TYPE.get(iid) == "date":
        return _d(v)
    return v if v not in ("",) else None


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


def _off(day):
    if SPEC.get("day_zero"):
        return day
    return day - 1 if day > 0 else day


def nominal_dates(anchor) -> dict:
    a = _d(anchor)
    out = {}
    for v in SPEC["visits"]:
        if v.get("day") is not None and v.get("kind", "fixed") == "fixed":
            out[v["id"]] = _iso(a + timedelta(days=_off(v["day"])))
    return out


def _state(rule, inputs):
    when = RULES[rule]["when"].strip()
    if when.lower() == "always":
        return "always", "applies to every patient"
    m = re.fullmatch(r"(\w+) (is|yes|no|entered)\s*(.*)", when)
    if not m:
        return "not_met", when
    iid, op, val = m.group(1), m.group(2), m.group(3).strip()
    cur = _value(inputs, iid)
    if op == "entered":
        return ("met", f"{iid} {cur}") if cur not in (None, False) else ("not_met", f"{iid} not entered")
    if cur is None:
        return "waiting", f"needs {iid}"
    want = {"yes": True, "no": False}.get(op, val)
    return ("met", f"{iid} = {cur}") if (cur == want if op != "is" else str(cur) == val) else ("not_met", f"{iid} = {cur}")


class Row(dict):
    """One visit row; hooks change `target`, `window`, `status`, `note` and call ctx["mark"](row)."""


def _mark(row):
    row["hooked"] = True


def generate_schedule(inputs: dict, today) -> dict:
    inputs = inputs or {}
    today_d = _d(today) or date.today()
    actual = dict(inputs.get("actual_visit_dates") or {})
    missed = dict(inputs.get("missed_visits") or {})
    flags, pending = [], []
    states = {r: _state(r, inputs) for r in RULES}
    anchor = SPEC["anchor"]
    start = _d(actual.get(anchor)) or _value(inputs, SPEC["anchor_input"])
    scr = _value(inputs, SPEC["screen_input"]) if SPEC.get("screen_input") else None
    if not start:
        pending.append({"input": SPEC["anchor_input"], "needed_for": [v for v in VIS if VIS[v].get("day") is not None], "rule": _rule_for(SPEC["anchor_input"])})

    targets, rows = {}, []
    for v in SPEC["visits"]:
        vid, kind = v["id"], v.get("kind", "fixed")
        t, win, status, note = None, (None, None), None, v.get("note") or ""
        if kind == "screen":
            t = _d(actual.get(vid)) or scr
            if start and t and v.get("dfrom") is not None and start + timedelta(days=v["dfrom"]) <= t <= start + timedelta(days=v["dto"]):
                win = (start + timedelta(days=v["dfrom"]), start + timedelta(days=v["dto"]))
        elif kind == "fixed":
            frm = v.get("from")
            if frm and frm != anchor and frm in VIS:
                base = _d(actual.get(frm)) or targets.get(frm)
                fday = VIS[frm].get("day") or 0
                t = base + timedelta(days=v["day"] - fday) if base else None
            else:
                t = start + timedelta(days=_off(v["day"])) if start else None
            if t:
                win = (t - timedelta(days=v.get("wb") or 0), t + timedelta(days=v.get("wa") or 0)) if (v.get("wb") or v.get("wa")) else (None, None)
            else:
                note = f"waiting for {SPEC['anchor_input']}"
        elif kind == "month":
            t = add_months(start, v["months"]) if start else None
            if t and v.get("months_to"):
                win = (t, add_months(start, v["months_to"]))
            elif t:
                win = (t - timedelta(days=v.get("wb") or 0), t + timedelta(days=v.get("wa") or 0)) if (v.get("wb") or v.get("wa")) else (None, None)
            else:
                note = f"waiting for {SPEC['anchor_input']}"
        elif kind == "entered":
            t = _d(actual.get(vid))
        else:                                              # event-driven: added by an ending below
            status = "not_applicable"
            if v.get("waits_for"):
                status, note = None, f"waiting for {v['waits_for']}"
        only = v.get("only_if")
        if only:
            cur = _value(inputs, only[0])
            if cur is not None and str(cur) not in [str(x) for x in only[1]]:
                status, note = "not_applicable", f"not needed ({only[0]} = {cur})"
        targets[vid] = t
        rows.append([vid, t, win, status, note])

    for h in SPEC.get("holds", []):
        if _value(inputs, h["input"]) in (h["value"],):
            if actual.get(h["visit"]):
                continue
            held = {h["visit"]}
            for v in SPEC["visits"]:
                base = v.get("from") or (SPEC["anchor"] if v.get("kind", "fixed") in ("fixed", "month") else None)
                if v.get("kind", "fixed") in ("fixed", "month") and base in held and v["id"] != base:
                    held.add(v["id"])
            for row in rows:
                if row[0] == h["visit"]:
                    row[3], row[4] = "on_hold", h["note"]
                elif row[0] in held and not actual.get(row[0]) and row[3] is None:
                    row[3], row[4] = "on_hold", h.get("dependents") or f"waiting: counted from {h['visit']}, which is on hold"
            flags.append({"rule": _rule_for(h["input"], h["value"]), "msg": h["note"]})

    # endings, earliest first; after the end of participation nothing more changes
    ends = []
    for e in SPEC.get("ends", []):
        cur = _value(inputs, e["input"])
        if cur is None or (e.get("value") is not None and str(cur) != str(e["value"])) or (cur is False and e.get("value") is None):
            continue
        when = cur if isinstance(cur, date) else (_d(actual.get(e["after"])) or targets.get(e["after"]) or scr or today_d) if e.get("after") else today_d
        ends.append((when, e))
    ends.sort(key=lambda x: x[0])
    ended = None
    end_rows = {}

    def dated(i):
        r = rows[i]
        return _d(actual.get(r[0])) or (r[1] if r[3] not in ("cancelled", "not_applicable") else None)

    for k, (when, e) in enumerate(ends):
        if ended is not None:
            flags.append({"rule": _rule_for(e["input"], e.get("value")), "msg": f"{e['why']} on {when}: after the end of participation, nothing changes"})
            continue
        if e.get("cancel") is not False:
            keep = set(e.get("keep", []))
            for i, row in enumerate(rows):
                vid, t = row[0], row[1]
                if actual.get(vid) or missed.get(vid) or vid in keep or row[3] == "cancelled":
                    continue
                if row[3] == "not_applicable" and VIS[vid].get("kind", "fixed") != "fixed":
                    continue
                if t is None and not e.get("after_all"):
                    later = [dated(j) for j in range(i + 1, len(rows))]
                    if any(d is not None and d <= when for d in later):
                        continue                          # an undated visit that comes before the ending stays
                if e.get("after_all") or t is None or t > when:
                    row[1], row[2], row[3], row[4] = None, (None, None), "cancelled", f"cancelled: {e['why']} ({when})"
        adds = list(e.get("add", []))
        for x in adds:
            base_d = _value(inputs, x["from"]) if x.get("from") else when
            off = x.get("offset")
            t = base_d + timedelta(days=off) if (off is not None and base_d) else None
            end_rows[x["visit"]] = (t, ((t - timedelta(days=x.get("wb", 0) or 0), t + timedelta(days=x.get("wa", 0) or 0)) if t and (x.get("wb") or x.get("wa")) else (None, None)), x.get("note") or "")
        rule = _rule_for(e["input"], e.get("value"))
        if e.get("ends", True):
            ended = {"date": when.isoformat(), "why": e["why"], "rules": [rule]}
            flags.append({"rule": rule, "msg": f"participation ended: {e['why']} on {when}"})
        else:
            flags.append({"rule": rule, "msg": f"{e['why']} on {when}"})

    out = []
    for vid, t, win, status, note in rows:
        if vid in end_rows:
            t, win, note = end_rows[vid]
            status = None
        a, m = _d(actual.get(vid)), _d(missed.get(vid))
        if a:
            status = "done"
        elif m:
            status = "missed"
        elif status is None:
            status = "planned" if t else "undated"
        if status in ("cancelled", "not_applicable"):
            t, win = None, (None, None)
        conds = [{"rule": r, "state": states[r][0], "note": states[r][1]} for r in RULES_AT[vid]]
        acting = [r for r in RULES_AT[vid] if states[r][0] in ("met", "always")]
        dose = VIS[vid].get("dose")
        ds = None if not dose else ("given" if a else "omitted" if m else "held" if status == "on_hold" else "cancelled" if status in ("cancelled", "not_applicable") else "planned")
        out.append(Row({"id": vid, "visit": vid, "n": 1, "name": VIS[vid]["name"], "status": status, "target": t, "window": win,
                        "actual": a, "dose_status": ds, "rules": acting, "note": note, "conditions": conds}))

    ctx = {"inputs": inputs, "today": today_d, "rows": out, "row": {r["id"]: r for r in out}, "flags": flags,
           "anchor_date": start, "value": lambda iid: _value(inputs, iid), "add_months": add_months, "timedelta": timedelta,
           "ended": ended, "mark": _mark}
    for h in HOOKS:
        h["fn"](ctx)
        rule = h.get("rule")
        for r in out:
            if rule and r.get("hooked") and rule not in r["rules"]:
                r["rules"].append(rule)
            r.pop("hooked", None)

    final = []
    for r in out:
        t, win = r["target"], r["window"] or (None, None)
        final.append({"id": r["id"], "visit": r["visit"], "n": r["n"], "name": r["name"], "status": r["status"],
                      "target": _iso(t), "window_start": _iso(win[0]), "window_end": _iso(win[1]), "actual": _iso(r["actual"]),
                      "dose_status": r["dose_status"], "rules": sorted(set(r["rules"]), key=_num), "note": r["note"],
                      "conditions": r["conditions"]})
    for r in VISITLESS:
        if states[r][0] in ("met", "always"):
            flags.append({"rule": r, "msg": RULES[r]["then"][:160]})

    path = "P1"
    for p in SPEC.get("paths", []):
        cond = p.get("if")
        cur = _value(inputs, cond[0]) if cond else None
        if cond and ((len(cond) > 1 and cur is not None and str(cur) == str(cond[1])) or (len(cond) == 1 and cur not in (None, False))):
            path = p["id"]
            break
    return {"schedule": "main", "path": path, "visits": final, "ended": ctx["ended"], "pending_inputs": pending, "flags": flags}


# ---------------------------------------------------------------- per-protocol hooks (written by the coder agent)
def not_randomized(ctx):
    # A patient who fails eligibility is never randomized: the study visits after the baseline never apply.
    if ctx["value"]("eligible") is not False:
        return
    for row in ctx["rows"]:
        if row["id"] != "PRE" and row["status"] in ("cancelled", "planned", "undated"):
            row["status"] = "not_applicable"
            row["target"] = None
            row["window"] = (None, None)
            row["note"] = "not eligible: not randomized"
            ctx["mark"](row)

HOOKS = [{"rule": "S34", "quote": "Patients must meet all inclusion (Section 4.1) and exclusion criteria (Section 4.2) to be eligible for the study",
          "page": 18, "fn": not_randomized}]

# ---------------------------------------------------------------- examples for the app's check
BASE = SPEC["example_base"]


def _ex(**kw):
    ex = {**BASE, **kw}
    ex["actual_visit_dates"] = dict(kw.get("actual_visit_dates") or BASE.get("actual_visit_dates") or {})
    return ex


def _answer(iid, val, day):
    ex = {iid: val}
    for e in SPEC["events"]:
        if iid in e.get("inputs", []):
            ex["events"] = [{"id": e["id"], "date": day, iid: val}]
    return ex


PATH_EXAMPLES = {}
for _p in SPEC.get("paths", []):
    _c = _p.get("if")
    _kw = dict(_p.get("example") or {})
    if _c:
        _val = _c[1] if len(_c) > 1 else BASE["today"]
        _kw.update(_answer(_c[0], _val if INPUT_TYPE.get(_c[0]) != "bool" else _b(_val), BASE["today"]))
    PATH_EXAMPLES[_p["id"]] = _ex(**_kw)
RULE_EXAMPLES = {}
for _r, _x in RULES.items():
    _m = re.fullmatch(r"(\w+) (is|yes|no|entered)\s*(.*)", _x["when"].strip())
    if _m and _m.group(1) in INPUT_TYPE:
        _iid, _op, _val = _m.group(1), _m.group(2), _m.group(3).strip()
        _v = {"yes": True, "no": False}.get(_op, _val if _op == "is" else (BASE["today"] if INPUT_TYPE[_iid] == "date" else True))
        if INPUT_TYPE[_iid] == "bool" and _op == "entered":
            _v = True
        if INPUT_TYPE[_iid] == "map":
            _later = [v["id"] for v in SPEC["visits"] if v.get("kind", "fixed") == "fixed" and v["id"] != SPEC["anchor"]]
            RULE_EXAMPLES[_r] = _ex(**({"missed_visits": {_later[0]: BASE["today"]}} if _iid == "missed_visits" and _later else {}))
            continue
        RULE_EXAMPLES[_r] = _ex(**_answer(_iid, _v, BASE["today"]))
for _r, _ex_kw in (SPEC.get("rule_examples") or {}).items():
    RULE_EXAMPLES[_r] = _ex(**_ex_kw)
REPEATS: dict = {}


TEST_DISPUTES = [{"test": "S3", "visit": "FINAL", "quote": "Yearly telephone follow-ups should occur until the common end date, at which time the final follow-up visit should be conducted", "page": 19, "reason": "the final visit is only scheduled once the common end date is set"}]
