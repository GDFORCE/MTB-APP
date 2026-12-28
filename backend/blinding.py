"""Blinded trials (2026-12-28, owner; screen 253). Only for a trial marked as blinded; every other trial is untouched.

In a blinded trial nobody who treats the patients may know who is in which treatment group. So the group is not kept in the
patient's record at all: it stands apart in ``treatment_groups`` and is put back only for the moment the dates are worked out.
What comes out is then cleaned (``clean``): notes, reasons, rules, tests and open questions could all name the group. Reports,
notices, the History and files never read the group because it is not in the record they read.

- The administrator or a PI of the organization that added the trial marks it and says which questions are the group.
- The administrator or a PI of each organization names who of their own people is unblinded. Only these people enter and see
  the group, by patient number, for the patients they may count anyway (``trial_access.patients_seen``).
- "Open in an emergency": the patient's own PI or CRC types why and sees the group once. It is written down, and the PI and
  the sponsor hear that it was opened, never what it is.

What the schedule itself shows cannot be hidden (visits only one group has): ``cannot_hide`` says so to whoever marks it."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import brief_records
import brief_service as bs
import local_day
import notify_service
import trial_access
import visit_reasons

#: The group of a trial whose protocol has no question for it (every group has the same visits). It never reaches the schedule.
PLAIN = "treatment_group"
LOOKS_LIKE_A_GROUP = re.compile(r"arm|group|cohort|treatment|randomi[sz]|regimen", re.I)
#: The app's own words in a row's reason; everything else was written by the schedule program and may name the group.
OWN_WORDS = ("participation ended ",)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── The questions that are the group ─────────────────────────────────────────
def _same(choices: Any) -> frozenset:
    return frozenset(str(c).casefold() for c in choices or [])


def questions_of(marked: dict, brief: dict) -> List[str]:
    """The group's questions in this version of the schedule: the ones ticked, and any with exactly the same answers (a new
    version may call the same question something else, and it must not appear for everybody)."""
    picked, answers = set(marked.get("questions") or []), {frozenset(a) for a in marked.get("answers") or [] if a}
    return [i["id"] for i in brief.get("inputs") or [] if i["id"] in picked or _same(i.get("choices")) in answers]


def candidates(brief: dict) -> List[dict]:
    """The questions somebody may tick: choices and yes/no questions; ``likely`` ones first."""
    chosen_by = {s.get("selected_by") for s in brief.get("schedules") or []}
    arms = _same(a for x in brief.get("arms") or [] for a in x.get("arms") or [])
    out = []
    for i, spec in bs.specs(brief)["inputs"].items():
        if spec.get("event") or spec["type"] not in ("choice", "yes_no"):
            continue
        choices = [str(c) for c in spec.get("choices") or []]
        out.append({"id": i, "name": spec["name"], "choices": choices or ["yes", "no"],
                    "likely": i in chosen_by or bool(LOOKS_LIKE_A_GROUP.search(i)) or bool(arms & _same(choices))})
    return sorted(out, key=lambda q: not q["likely"])


def group_names(brief: dict, questions: List[str]) -> List[str]:
    """What the groups are called: the answers of the ticked questions and the protocol's own arms."""
    named = [str(c) for i in brief.get("inputs") or [] if i["id"] in questions for c in i.get("choices") or []]
    named += [str(a) for x in brief.get("arms") or [] for a in x.get("arms") or []]
    return [n for n in dict.fromkeys(named) if n.casefold() not in ("yes", "no")]


def _names_a_group(names: List[str]) -> Callable[[Any], bool]:
    words = [re.escape(n) for n in names if len(n) > 1] + ["placebo"]
    found = re.compile(r"(?<!\w)(" + "|".join(sorted(words, key=len, reverse=True)) + r")(?!\w)", re.I)
    return lambda text: bool(found.search(str(text or "").replace("_", " ")))


def cannot_hide(brief: dict, questions: List[str]) -> List[str]:
    """What the schedule itself gives away, in words for whoever marks the trial."""
    names = _names_a_group(group_names(brief, questions))
    answers = {_same(i.get("choices")) for i in brief.get("inputs") or [] if i["id"] in questions and i.get("choices")}
    decided = [d for d in brief.get("decisions") or [] if _same(d.get("values")) in answers]
    chosen = [s for s in brief.get("schedules") or [] if s.get("selected_by") in {*questions, *(d["id"] for d in decided)}]
    out = []
    if chosen:
        out.append(f"Each group has its own visits ({', '.join(str(s.get('name') or s['id']) for s in chosen)}). Which visits a patient has shows the group.")
    elif any(d.get("changes_dates") for d in decided):
        out.append("The group changes the visits or their dates. Somebody who knows the protocol can see the group from them.")
    named = [str(v.get("name")) for v in brief.get("visits") or [] if names(v.get("name"))]
    if named:
        out.append(f"The name of a visit names a group: {', '.join(named[:5])}.")
    return out


# ── The record with and without the group ────────────────────────────────────
def full(record: Optional[dict], kept: Optional[dict]) -> dict:
    """The record as the schedule needs it. Only for working out dates: never store it, never send it."""
    record = record or {}
    return {**record, "inputs": {**(record.get("inputs") or {}), **kept["inputs"]}} if kept and kept["inputs"] else record


def without(record: Optional[dict], questions: List[str]) -> dict:
    record = dict(record or {})
    if questions:
        def cut(inputs: Any) -> dict:
            return {k: v for k, v in (inputs or {}).items() if k not in questions}
        record["inputs"] = cut(record.get("inputs"))
        if record.get("again"):
            record["again"] = [{**a, "inputs": cut(a.get("inputs"))} for a in record["again"]]
    return record


async def marked(db: Any, trial_id: Optional[str]) -> Optional[dict]:
    """How this trial is blinded, or None."""
    return await db.trial_blinding.find_one({"_id": trial_id, "ended_at": None}, {"_id": 0}) if trial_id else None


async def was_blinded(db: Any, trial_id: str, at: datetime) -> bool:
    """Blinded at that moment and not any more: the group known then is not in the records of those days."""
    row = await db.trial_blinding.find_one({"_id": trial_id, "ended_at": {"$gt": at}, "at": {"$lte": at}}, {"_id": 1})
    return row is not None


async def of_patient(db: Any, patient: dict, brief: dict, until: Optional[datetime] = None) -> Optional[dict]:
    """None for a trial that is not blinded, else {questions, inputs}: the group's questions and this patient's answers
    (``until``: only when they were entered before that moment)."""
    how = await marked(db, patient.get("trial_id"))
    if how is None:
        return None
    questions = questions_of(how, brief)
    kept = await db.treatment_groups.find_one({"_id": patient.get("id")}, {"_id": 0, "inputs": 1, "at": 1}) or {}
    if until and kept.get("at") and kept["at"].replace(tzinfo=kept["at"].tzinfo or timezone.utc) >= until:
        kept = {}
    return {"questions": questions, "inputs": {k: v for k, v in (kept.get("inputs") or {}).items() if k in questions}}


def clean(brief: dict, result: dict, questions: List[str]) -> dict:
    """A worked-out schedule without what gives the group away. It is the same for everybody, also for an unblinded person:
    they see the group on its own page only."""
    names = _names_a_group(group_names(brief, questions))
    called = {v["id"]: v.get("name") or v["id"] for v in brief.get("visits") or []}
    tests: Dict[str, List[tuple]] = {}
    for a in brief.get("activities") or []:
        label, only = bs._label_of(a), bs.condition_words(a)
        for vid in a.get("visits") or []:
            tests.setdefault(vid, []).append((label, only, names(label) or names(only)))
    visits = []
    for v in result.get("visits") or []:
        if v.get("status") == "not_applicable":          # another group's visit
            continue
        note = str(v.get("because") or "")
        said = [part for part in note.split("; ") if part.startswith(OWN_WORDS)]
        if note.startswith("⚠"):
            said.insert(0, "⚠ Check this date against the protocol")
        here = tests.get(v["visit"])
        row = {**v, "because": "; ".join(said), "rules": [],
               "conditions": [{**c, "state": "not_shown", "note": ""} for c in v.get("conditions") or [] if not names(c.get("text"))],
               "activities": [label for label, _, one in here if not one] if here else [x for x in v.get("activities") or [] if not names(x)],
               "tests": [f"{label}, {only}" if only else label for label, only, _ in here] if here else [x for x in v.get("tests") or [] if not names(x)]}
        if row.get("waiting"):
            row["waiting"] = "an entry"
        if names(row.get("name")):
            row["name"] = called.get(v["visit"], v["visit"])
        visits.append(row)
    out = {**result, "visits": visits, "notes": [], "path": None, "schedule": None, "askedAt": {}, "notAsked": list(questions),
           "pending": [p for p in result.get("pending") or [] if p["input"] not in questions]}
    if out.get("ended") and not out.get("left"):
        out["ended"] = {"date": out["ended"].get("date"), "why": ""}
    if out.get("again"):
        own = {bs.specs(brief)["inputs"][q]["name"] for q in questions}
        out["again"] = [{**a, "answers": [x for x in a.get("answers") or [] if x["name"] not in own]} for a in out["again"]]
    return out


def shown_brief(brief: dict, questions: List[str]) -> dict:
    """The brief for the pages about one patient: the group's questions are not asked there."""
    return {**brief, "inputs": [i for i in brief.get("inputs") or [] if i["id"] not in questions]} if questions else brief


async def names_of(db: Any, trial_ids: List[str]) -> Dict[str, set]:
    """{trial: the names of its group's questions}, for rows written before the trial was blinded."""
    rows = await db.trial_blinding.find({"_id": {"$in": list(trial_ids)}, "ended_at": None}, {"names": 1}).to_list(None) if trial_ids else []
    return {r["_id"]: set(r.get("names") or []) for r in rows}


# ── Who may know it ──────────────────────────────────────────────────────────
async def is_unblinded(db: Any, user: dict, trial_id: str) -> bool:
    """Asked every time: somebody who left the organization that named them no longer knows it."""
    row = await db.unblinded_people.find_one({"_id": f"{trial_id}:{user['id']}"}, {"_id": 0, "organization": 1})
    return bool(row) and row.get("organization") == trial_access.org_name(user)


async def _unblinded(db: Any, trial_id: str) -> List[dict]:
    rows = {r["user_id"]: r for r in await db.unblinded_people.find({"trial_id": trial_id}, {"_id": 0}).to_list(None)}
    people = await db.users.find({"id": {"$in": list(rows)}, "status": {"$nin": list(trial_access.INACTIVE)}},
                                 {"_id": 0, "id": 1, "full_name": 1, "role": 1, "organization": 1}).to_list(None) if rows else []
    return [p for p in people if (p.get("organization") or "").strip() == rows[p["id"]].get("organization")]


async def joined(db: Any, patient: dict) -> None:
    """A patient joined a blinded trial: a group answered before the trial was marked is set aside, and the unblinded people who
    see this patient's number hear that the group is still to enter."""
    how = await marked(db, patient.get("trial_id"))
    if not how or not patient.get("brief"):
        return
    doc = await db.trial_briefs.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "brief": 1})
    if doc and await _set_apart(db, patient, questions_of(how, doc["brief"])):
        return
    for person in await _unblinded(db, patient["trial_id"]):
        mine = await trial_access.patients_seen(db, person, [patient["trial_id"]])
        if not await db.patients.find_one({"$and": [mine, {"id": patient["id"]}]}, {"_id": 0, "id": 1}):
            continue
        await notify_service.deliver(
            db, person["id"], code="S30", title="Enter the treatment group", body=f"Patient {patient.get('subject_id') or ''} joined a blinded trial. Only you can enter the group.",
            route="/(app)/clinical/blinding", params={"id": patient["trial_id"]}, key=f"S30:{patient['id']}")


async def _set_apart(db: Any, patient: dict, questions: List[str]) -> bool:
    """Moves the answers of ``questions`` out of the record, and every other answer kept apart back into it. True when a group is known."""
    record = (patient.get("brief") or {}).get("record") or {}
    kept = await db.treatment_groups.find_one({"_id": patient["id"]}) or {}
    everything = {**(record.get("inputs") or {}), **{k: v for k, v in (kept.get("inputs") or {}).items() if k != PLAIN}}
    apart = {k: v for k, v in everything.items() if k in questions and v}
    back = {**without(record, questions), "inputs": {k: v for k, v in everything.items() if k not in questions}}
    plain = {PLAIN: kept["inputs"][PLAIN]} if (kept.get("inputs") or {}).get(PLAIN) else {}
    if {**apart, **plain} != (kept.get("inputs") or {}):
        await db.treatment_groups.update_one({"_id": patient["id"]}, {"$set": {
            "trial_id": patient["trial_id"], "inputs": {**apart, **plain}, "at": kept.get("at") or _now()}}, upsert=True)
    if back != record:
        revision = int(patient.get("brief_revision") or 0)
        await db.patient_brief_revisions.update_one({"_id": f"{patient['id']}:{revision}"}, {"$setOnInsert": {     # without the group
            "patient_id": patient["id"], "revision": revision, "record": without(record, questions), "replaced_at": _now().isoformat(), "replaced_by": None}}, upsert=True)
        await db.patients.update_one({"id": patient["id"]}, {
            "$set": {"brief": {**patient["brief"], "record": back}, "brief_revision": revision + 1}})
    return bool(apart or plain)


class MarkIn(BaseModel):
    blinded: bool
    questions: List[str] = Field(default_factory=list, max_length=50)
    reason: Optional[str] = Field(None, max_length=1000)


class PeopleIn(BaseModel):
    people: List[str] = Field(max_length=200)


class GroupIn(BaseModel):
    answers: Dict[str, str]
    date: Optional[str] = None
    reason: Optional[str] = Field(None, max_length=1000)


class OpenIn(BaseModel):
    reason: str = Field("", max_length=1000)


def _typed(text: Optional[str]) -> str:
    said = str(text or "").strip()
    if sum(c.isalpha() for c in said) < visit_reasons.MIN_LETTERS:
        raise HTTPException(422, "Please write why. A few words are enough.")
    return said


def create_router(current_user: Callable, require_roles: Callable, db: Any, tools: Any) -> APIRouter:
    """``tools``: the server module, for its access checks and the audit trail."""
    router = APIRouter(prefix="/api")
    staff = Depends(require_roles("pi", "crc", "site", "smo", "sponsor", "cro"))
    treats = Depends(require_roles("pi", "crc"))

    async def brief_of(trial_id: str) -> dict:
        doc = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0, "brief": 1})
        if not doc:
            raise HTTPException(409, "This trial has no visit schedule from its protocol, so it cannot be marked as blinded.")
        return doc["brief"]

    def leads(user: dict) -> bool:
        return bool(user.get("org_admin")) or user["role"] == "pi"

    async def may_mark(user: dict, trial: dict) -> bool:
        return leads(user) and await tools._can_work_on_trial(user, trial) and await trial_access.may_change_protocol(db, user, trial)

    async def may_name(user: dict, trial: dict) -> bool:
        return leads(user) and await tools._can_work_on_trial(user, trial)

    async def colleagues(user: dict, trial: dict) -> List[dict]:
        found = await db.users.find({"organization": trial_access.org_name(user), "role": {"$in": ["pi", "crc", "site", "smo", "sponsor", "cro"]},
                                     "status": {"$nin": list(trial_access.INACTIVE)}}, {"_id": 0, "password_hash": 0}).to_list(None) if trial_access.org_name(user) else [user]
        return [u for u in found if await tools._can_access_trial(u, trial)]

    @router.get("/trials/{trial_id}/blinding")
    async def read(trial_id: str, user=staff):
        trial = await tools._trial_for(user, trial_id, work=False)
        how, can_mark, can_name = await marked(db, trial_id), await may_mark(user, trial), await may_name(user, trial)
        knows = bool(how) and await is_unblinded(db, user, trial_id)
        out = {"blinded": bool(how), "canMark": can_mark, "canName": bool(how) and can_name, "unblinded": knows}
        doc = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0, "brief": 1})
        out["possible"] = bool(doc)
        if doc and can_mark:
            questions = questions_of(how, doc["brief"]) if how else []
            out["questions"] = [{**q, "picked": q["id"] in questions if how else q["likely"],
                                 "shows": cannot_hide(doc["brief"], [q["id"]])} for q in candidates(doc["brief"])]
            out["since"] = {"at": how["at"], "by": how.get("by_name") or ""} if how else None
        if how and can_name:
            named = {p["id"] for p in await _unblinded(db, trial_id)}
            out["people"] = [{"id": u["id"], "name": u.get("full_name") or "", "role": u["role"], "unblinded": u["id"] in named}
                             for u in await colleagues(user, trial)]
        return out

    @router.put("/trials/{trial_id}/blinding")
    async def mark(trial_id: str, body: MarkIn, user=staff):
        trial = await tools._trial_for(user, trial_id)
        if not await may_mark(user, trial):
            raise HTTPException(403, "Only the administrator or a PI of the organization that added this trial can change this")
        how = await marked(db, trial_id)
        if not body.blinded:
            if not how:
                return {"blinded": False}
            why = _typed(body.reason)
            await db.trial_blinding.update_one({"_id": trial_id}, {"$set": {"ended_at": _now(), "ended_by": user["id"], "ended_why": why}})
            questions: List[str] = []
            await tools.write_audit(user, "trial.blinding", "The blinding of this trial was ended: everybody who treats a patient can see the treatment group now",
                                    target_id=trial_id, trial_id=trial_id, reason=why)
        else:
            brief = await brief_of(trial_id)
            offered = {q["id"]: q for q in candidates(brief)}
            if set(body.questions) - set(offered):
                raise HTTPException(422, "One of these questions is not in the schedule any more. Open the page again.")
            questions = [q for q in offered if q in body.questions]
            doc = {"questions": questions, "answers": [sorted(_same(offered[q]["choices"])) for q in questions if _same(offered[q]["choices"]) != {"yes", "no"}],
                   "names": [offered[q]["name"] for q in questions], "ended_at": None}
            if how and how.get("questions") == questions:
                return {"blinded": True}
            if not how:
                doc |= {"at": _now(), "by": user["id"], "by_name": user.get("full_name") or ""}
            await db.trial_blinding.update_one({"_id": trial_id}, {"$set": doc}, upsert=True)
            await tools.write_audit(user, "trial.blinding", "The trial was marked as blinded" if not how else "Changed which questions are the treatment group",
                                    target_id=trial_id, trial_id=trial_id)
        for patient in await db.patients.find({"trial_id": trial_id, "brief": {"$exists": True}},
                                              {"_id": 0, "id": 1, "trial_id": 1, "brief": 1, "brief_revision": 1}).to_list(None):
            if patient.get("brief"):
                await _set_apart(db, patient, questions)
        if body.blinded:                                 # notices sent while the trial was still open may name the group
            told = _names_a_group(group_names(brief, questions))
            old = await db.notifications.find({"trial_id": trial_id, "withdrawn": {"$ne": True}}, {"_id": 0, "id": 1, "title": 1, "body": 1}).to_list(None)
            await db.notifications.update_many({"id": {"$in": [n["id"] for n in old if told(f"{n.get('title')} {n.get('body')}")]}},
                                               {"$set": {"withdrawn": True, "read": True, "push_pending": False}})
        return {"blinded": body.blinded}

    @router.put("/trials/{trial_id}/blinding/people")
    async def name_people(trial_id: str, body: PeopleIn, user=staff):
        trial = await tools._trial_for(user, trial_id)
        if not await may_name(user, trial):
            raise HTTPException(403, "Only the administrator or a PI says who is unblinded")
        if not await marked(db, trial_id):
            raise HTTPException(409, "This trial is not blinded")
        mine = {u["id"]: u for u in await colleagues(user, trial)}
        if set(body.people) - set(mine):
            raise HTTPException(422, "One of these people is not in your organization or cannot open this trial. Open the page again.")
        was = {p["id"] for p in await _unblinded(db, trial_id)} & set(mine)
        now = set(body.people)
        for uid in was - now:
            await db.unblinded_people.delete_one({"_id": f"{trial_id}:{uid}"})
        for uid in now - was:
            await db.unblinded_people.update_one({"_id": f"{trial_id}:{uid}"}, {"$set": {
                "trial_id": trial_id, "user_id": uid, "organization": (mine[uid].get("organization") or "").strip(), "added_by": user["id"], "at": _now()}}, upsert=True)
            if uid != user["id"]:
                await notify_service.deliver(db, uid, code="S30", title="You are unblinded", body=f"You enter and see the treatment groups of {trial_access.label(trial)}. Do not tell the others.",
                                             route="/(app)/clinical/blinding", params={"id": trial_id}, key=f"S30:{trial_id}:{uid}:{_now().timestamp():.0f}")
        if was != now:
            def called(ids: set) -> str:
                return ", ".join(sorted(mine[i].get("full_name") or "" for i in ids)) or "Nobody"
            await tools.write_audit(user, "trial.unblinded_people", "Changed who is unblinded", target_id=trial_id, trial_id=trial_id,
                                    diff=[{"what": "Unblinded", "from": called(was), "to": called(now)}])
        return {"people": sorted(now)}

    # ── The groups themselves: unblinded people only ──
    async def knows_it(user: dict, trial_id: str) -> tuple:
        how = await marked(db, trial_id)
        if not how or not await is_unblinded(db, user, trial_id):
            raise HTTPException(403, "Only an unblinded person can see the treatment groups")
        brief = await brief_of(trial_id)
        questions = questions_of(how, brief)
        sp = bs.specs(brief)["inputs"]
        asked = [{"id": q, "name": sp[q]["name"], "choices": [str(c) for c in sp[q].get("choices") or []] or ["yes", "no"]} for q in questions]
        return asked or [{"id": PLAIN, "name": "Treatment group", "choices": group_names(brief, [])}], questions

    @router.get("/trials/{trial_id}/groups")
    async def groups(trial_id: str, user=staff):
        await tools._trial_for(user, trial_id, work=False)
        asked, _ = await knows_it(user, trial_id)
        rows = await db.patients.find({"$and": [await trial_access.patients_seen(db, user, [trial_id]), {"trial_id": trial_id}]},
                                      {"_id": 0, "id": 1, "subject_id": 1}).to_list(None)
        kept = {g["_id"]: g for g in await db.treatment_groups.find({"_id": {"$in": [p["id"] for p in rows]}}).to_list(None)}
        out = []
        for p in rows:
            g = kept.get(p["id"]) or {}
            given = {q["id"]: (g.get("inputs") or {}).get(q["id"]) or [] for q in asked}
            out.append({"id": p["id"], "subject": p.get("subject_id") or "", "answers": {k: str(v[-1]["value"]) for k, v in given.items() if v},
                        "date": max((str(v[-1].get("date") or "") for v in given.values() if v), default=None),
                        "by": g.get("by_name") or "", "changes": [{k: c.get(k) for k in ("at", "name", "reason", "from")} for c in g.get("changes") or []]})
        return {"questions": asked, "patients": sorted(out, key=lambda r: (len(r["answers"]) == len(asked), r["subject"]))}

    @router.put("/patients/{patient_id}/group")
    async def enter(patient_id: str, body: GroupIn, user=staff):
        patient = await db.patients.find_one({"id": patient_id}, {"_id": 0})
        if not patient:
            raise HTTPException(404, "Patient not found")
        trial_id = patient["trial_id"]
        await tools._trial_for(user, trial_id)
        asked, _ = await knows_it(user, trial_id)
        if not await db.patients.find_one({"$and": [await trial_access.patients_seen(db, user, [trial_id]), {"id": patient_id}]}, {"_id": 0, "id": 1}):
            raise HTTPException(403, "This patient is treated at another hospital")
        today = local_day.today().isoformat()
        try:
            day = brief_records.day(body.date or today, "The day of the treatment group")
        except brief_records.RecordError as error:
            raise HTTPException(422, str(error)) from error
        if day > today:
            raise HTTPException(422, "This day is still to come")
        given: Dict[str, str] = {}
        for q in asked:
            value = str(body.answers.get(q["id"]) or "").strip()
            if not value or len(value) > 200 or (q["choices"] and value not in q["choices"]):
                raise HTTPException(422, f"Choose the answer for {q['name'].lower()}")
            given[q["id"]] = value
        was = await db.treatment_groups.find_one({"_id": patient_id}) or {}
        before = {q["id"]: ((was.get("inputs") or {}).get(q["id"]) or [{}])[-1] for q in asked}
        if all(before[k].get("value") == v and before[k].get("date") == day for k, v in given.items()):
            return {"ok": True}
        known = any(b.get("value") for b in before.values())
        change = {"changes": [*(was.get("changes") or []), {"at": _now(), "name": user.get("full_name") or "", "reason": _typed(body.reason),
                                                            "from": ", ".join(str(b["value"]) for b in before.values() if b.get("value"))}]} if known else {}
        await db.treatment_groups.update_one({"_id": patient_id}, {"$set": {
            "trial_id": trial_id, "inputs": {**(was.get("inputs") or {}), **{k: [{"value": v, "date": day}] for k, v in given.items()}},
            "by": user["id"], "by_name": user.get("full_name") or "", "at": _now(), **change}}, upsert=True)
        # Neither the group nor the reason: the patient's PI and CRC read this row.
        await tools.write_audit(user, "patient.group", "Treatment group changed by an unblinded person" if known else "Treatment group entered by an unblinded person",
                                target_id=patient_id, patient_id=patient_id, trial_id=trial_id)
        return {"ok": True}

    @router.post("/patients/{patient_id}/group/open", dependencies=[treats])
    async def open_it(patient_id: str, body: OpenIn, user=Depends(current_user)):
        patient = await tools._require_patient(user, patient_id)
        trial_id = patient["trial_id"]
        how = await marked(db, trial_id)
        if not how:
            raise HTTPException(409, "This trial is not blinded")
        kept = (await db.treatment_groups.find_one({"_id": patient_id}, {"_id": 0, "inputs": 1}) or {}).get("inputs") or {}
        names = {i: spec["name"] for i, spec in bs.specs(await brief_of(trial_id))["inputs"].items()} | {PLAIN: "Treatment group"}
        answers = [{"name": names.get(k, "Treatment group"), "value": str(v[-1]["value"]), "date": v[-1].get("date")} for k, v in kept.items() if v]
        if not answers:
            people = [p["full_name"] for p in await _unblinded(db, trial_id) if (p.get("organization") or "") == trial_access.org_name(user) or p["role"] in ("sponsor", "cro")]
            raise HTTPException(409, "The treatment group of this patient was not entered in the app yet. Ask " + (" or ".join(people[:3]) if people else "the sponsor") + ".")
        why = _typed(body.reason)
        at = _now()
        await db.blinding_opened.insert_one({"patient_id": patient_id, "trial_id": trial_id, "by": user["id"], "name": user.get("full_name") or "", "reason": why, "at": at})
        await tools.write_audit(user, "patient.group_opened", "Opened the treatment group in an emergency", target_id=patient_id, patient_id=patient_id, trial_id=trial_id, reason=why)
        trial = await db.trials.find_one({"id": trial_id}, {"_id": 0}) or {}
        told = {patient.get("pi_id")}
        for name in {await trial_access.added_by(db, trial), "" if trial.get("sponsor_unconfirmed") else str(trial.get("sponsor_name") or "")} - {""}:
            told |= {a["id"] for a in await trial_access.org_admins(db, name)}
        number = patient.get("subject_id") or ""
        for uid in told - {None, user["id"]}:
            treating = uid == patient.get("pi_id")
            await notify_service.deliver(
                db, uid, code="S29", urgent=True, title="Treatment group opened", body=f"{user.get('full_name') or 'Somebody'} opened the treatment group of patient {number} in {trial_access.label(trial)} in an emergency. This notice does not say which group.",
                route="/(app)/clinical/brief-patient" if treating else "/(app)/clinical/trial-summary", params={"id": patient_id if treating else trial_id}, key=f"S29:{patient_id}:{at.timestamp():.0f}:{user['id']}")
        return {"answers": answers}

    return router


async def for_page(db: Any, patient: dict) -> Optional[dict]:
    """What the patient's page says to the PI and CRC of a blinded trial: whether the group is entered, and who opened it."""
    kept = await db.treatment_groups.find_one({"_id": patient["id"]}, {"_id": 0, "inputs": 1}) or {}
    opened = await db.blinding_opened.find({"patient_id": patient["id"]}, {"_id": 0, "name": 1, "at": 1}).to_list(None)
    return {"entered": any((kept.get("inputs") or {}).values()), "opened": sorted(({"name": o["name"], "at": o["at"]} for o in opened), key=lambda o: str(o["at"]))}
