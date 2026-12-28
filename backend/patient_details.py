"""Who a patient is, who uses the app for them, and the consent they signed (2026-12-28, owner; nos. 256, 257, 258, 270).

* A patient under 18 on the day they join has a parent or guardian; an adult may have a helper. ``guardian`` {name, relation}
  on the patient (and on the waiting invitation's ``patient_data``) says that the account belongs to that person: the
  sign-in, codes, reminders and messages are theirs. The record keeps the patient's own name and birth date, and its
  phone and email are the guardian's. One account may hold two children of one study.
* ``consent`` {date, time, version, video, by, by_name, at}: the study consent signed on paper. A visit done before that day
  is refused. Patients from before have none: nothing is made up and nothing is stopped.
* ``checked`` {by, by_name, at}: who ticked "I checked the phone number ... with the patient" before the invitation went out.
* The patient's own PI and CRC correct name, birth date and phone with a typed reason. The new phone of somebody who has
  joined waits in ``asked_phone`` until they confirm it with a code; the old one works until then."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Callable, Iterable, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import local_day
import visit_reasons

ADULT = 18
FOR_A_CHILD = ("Mother", "Father", "Legal guardian")
NOT_TRUE_ALONE = "Ask your study team to invite your parent or guardian."


class GuardianIn(BaseModel):
    name: str = Field(max_length=120)
    relation: str = Field(max_length=60)


class ConsentIn(BaseModel):
    date: str = Field(max_length=10)
    time: str = Field(max_length=5)
    version: str = Field(max_length=40)
    video: bool = False      # a video recording is needed (vulnerable person)


def age_on(born: Any, day: date) -> Optional[int]:
    try:
        dob = born if isinstance(born, date) else date.fromisoformat(str(born)[:10])
    except ValueError:
        return None
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def _name(value: Any) -> str:
    return " ".join(str(value or "").split())


def same_name(a: Any, b: Any) -> bool:
    return bool(_name(a)) and _name(a).casefold() == _name(b).casefold()


def guardian_of(dob: Any, given: Any, day: Optional[date] = None) -> Optional[dict]:
    """The guardian to store, or a refusal: under 18 there must be one."""
    who = given if isinstance(given, dict) else given.dict() if given else {}
    who = {"name": _name(who.get("name")), "relation": _name(who.get("relation"))}
    if who["name"] and (not any(c.isalpha() for c in who["name"]) or not who["relation"]):
        raise HTTPException(400, "Enter the name of the parent or guardian and how they are related to the patient")
    age = age_on(dob, day or local_day.today()) if dob else None
    if age is not None and age < ADULT and not who["name"]:
        raise HTTPException(400, f"With this date of birth the patient is {age}. A parent or guardian must use the app for them.")
    return who if who["name"] else None


def refuse_minor_alone(dob: Any) -> None:
    """At the sign-up form: a child never gets an own sign-in."""
    age = age_on(dob, local_day.today()) if dob else None
    if age is not None and age < ADULT:
        raise HTTPException(400, f"You must be {ADULT} to join by yourself. {NOT_TRUE_ALONE}")


def same_person(row: dict, name: Any, guardian: Optional[dict]) -> bool:
    """Whether a record or invitation with this phone is about the same patient: a parent's phone may stand for two children."""
    return not (guardian or row.get("guardian")) or same_name(row.get("full_name"), name)


def for_whom(patient: dict) -> str:
    """The patient's name when somebody else uses the app for them, else ""."""
    return _name(patient.get("full_name")) if patient.get("guardian") else ""


def for_guardian(notice: dict, patient: dict) -> dict:
    """A patient's notice, read by a parent: it says which child it is about. Never on the lock screen."""
    name = for_whom(patient)
    if not name or notice.get("to") != "patient":
        return notice
    return {**notice, "body": f"For {name.split()[0]}: {notice.get('body') or ''}", "push_body": notice.get("push_body") or "Open the app for details."}


async def name_guardians(db: Any, rows: Iterable[dict], reader: dict) -> None:
    """In a chat the PI and CRC read "Lakshmi Reddy (for Kavya Reddy)"; other patients only the person's own name."""
    people = {r["id"]: r for r in rows if r.get("role") == "patient"}
    if not people or reader.get("role") not in ("pi", "crc"):
        return
    found: dict = {}
    async for p in db.patients.find({"user_id": {"$in": list(people)}, "guardian": {"$ne": None},
                                     "$or": [{"pi_id": reader["id"]}, {"crc_id": reader["id"]}]}, {"_id": 0, "user_id": 1, "full_name": 1}):
        found.setdefault(p["user_id"], []).append(_name(p.get("full_name")))
    for uid, names in found.items():
        people[uid]["full_name"] = f"{people[uid].get('full_name') or 'Guardian'} (for {' and '.join(dict.fromkeys(names))})"


# ── The signed consent ───────────────────────────────────────────────────────

def day_words(day: str) -> str:
    return visit_reasons.words(day)


def consent_to_keep(given: Any, user: dict) -> dict:
    c = given if isinstance(given, dict) else given.dict()
    try:
        day = date.fromisoformat(str(c.get("date") or ""))
    except ValueError:
        raise HTTPException(422, "Enter the day the consent was signed")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(c.get("time") or "")):
        raise HTTPException(422, "Enter the time the consent was signed, like 10:40")
    if not _name(c.get("version")):
        raise HTTPException(422, "Enter the version of the consent form")
    here = local_day.now()
    if (day.isoformat(), c["time"]) > (local_day.today().isoformat(), here.strftime("%H:%M")):
        raise HTTPException(422, "The signed consent cannot be in the future")
    return {"date": day.isoformat(), "time": c["time"], "version": _name(c["version"]), "video": bool(c.get("video")),
            "by": user.get("id"), "by_name": user.get("full_name") or "", "at": datetime.now(timezone.utc)}


def refuse_before_consent(consent: Optional[dict], day: Any) -> None:
    if consent and str(day or "")[:10] and str(day)[:10] < consent["date"]:
        raise HTTPException(422, f"A visit cannot be before the signed consent ({day_words(consent['date'])}). Check the day of the visit.")


def done_days(record: Optional[dict]) -> set:
    return {(v, int(o.get("n") or 1), str(o.get("date") or "")[:10]) for v, rows in ((record or {}).get("visits") or {}).items()
            for o in rows if o.get("status") != "missed" and o.get("date")}


def refuse_new_visits_before(consent: Optional[dict], old: Optional[dict], new: dict) -> None:
    """Only what this save adds: a visit recorded before the consent was entered does not stop the rest."""
    for _, _, day in sorted(done_days(new) - done_days(old), key=lambda x: x[2]):
        refuse_before_consent(consent, day)


# ── Correcting a patient's details ───────────────────────────────────────────

class DetailsIn(BaseModel):
    full_name: str = Field(max_length=120)
    dob: Optional[str] = Field(default=None, max_length=10)
    phone: Optional[str] = Field(default="", max_length=30)
    guardian: Optional[GuardianIn] = None
    reason: str = Field(max_length=visit_reasons.MAX_LENGTH)


class ConsentChangeIn(ConsentIn):
    reason: Optional[str] = Field(default="", max_length=visit_reasons.MAX_LENGTH)
    anyway: bool = False


def _why(text: Optional[str]) -> str:
    said = str(text or "").strip()
    if sum(c.isalpha() for c in said) < visit_reasons.MIN_LETTERS:
        raise HTTPException(422, "Please write why. A few words are enough.")
    return said


async def asked_for(db: Any, user: dict, phone: str) -> bool:
    """The study team entered this number for the signed-in patient: the code sent to it is proof enough."""
    return user.get("role") == "patient" and bool(await db.patients.find_one({"user_id": user["id"], "asked_phone.phone": phone}, {"_id": 1}))


def create_router(current_user: Callable, require_roles: Callable, db: Any, tools: Any) -> APIRouter:
    """``tools``: the server module, for its patient and invitation checks."""
    router = APIRouter(prefix="/api")
    treats = Depends(require_roles("pi", "crc"))

    async def invitation_of(user: dict, invitation_id: str) -> dict:
        inv = await db.invitations.find_one({"id": invitation_id, "role": "patient"}, {"_id": 0})
        data = (inv or {}).get("patient_data") or {}
        if not inv or user["id"] not in (data.get("pi_id"), data.get("crc_id"), inv.get("invited_by")) or not tools._can_manage_invitation(inv, user):
            raise HTTPException(404, "Invitation not found")
        if tools._invitation_status(inv) not in ("pending", "expired"):
            raise HTTPException(409, "This invitation was used or cancelled in the meantime. Open the list again.")
        return inv

    def new_values(body: DetailsIn, was: dict) -> dict:
        name = _name(body.full_name)
        if not any(c.isalpha() for c in name):
            raise HTTPException(400, "Enter the patient's full name")
        dob = tools.normalize_registration_profile("patient", {"dob": body.dob})["dob"] if body.dob else None
        if was.get("dob") and not dob:
            raise HTTPException(400, "Enter the date of birth")
        phone = tools.normalize_phone(body.phone) if (body.phone or "").strip() else ""
        if was.get("phone") and not phone:
            raise HTTPException(400, "Enter the phone number")
        return {"full_name": name, "dob": dob, "phone": phone or "",
                "guardian": guardian_of(dob, body.guardian or None) if body.guardian or dob else None}

    def differences(was: dict, now: dict) -> List[dict]:
        def words(g: Optional[dict]) -> str:
            return f"{g['name']} ({g['relation']})" if g else ""
        pairs = [("Name", was.get("full_name"), now["full_name"]), ("Date of birth", was.get("dob"), now["dob"]),
                 ("Parent or guardian", words(was.get("guardian")), words(now["guardian"]))]
        if not tools._same_phone(was.get("phone"), now["phone"]):
            pairs.append(("Phone number", was.get("phone"), now["phone"]))
        return [{"what": what, "from": str(a or ""), "to": str(b or ""), "private": True} for what, a, b in pairs if (a or "") != (b or "")]

    async def consents(patient: dict) -> List[dict]:
        rows = []
        if patient.get("user_id"):
            async for row in db.terms_acceptances.find({"user_id": patient["user_id"]}, {"_id": 0, "type": 1, "version": 1, "accepted_at": 1}).sort("accepted_at", 1):
                rows.append({"type": row.get("type"), "version": row.get("version") or "", "at": row.get("accepted_at")})
            user = await db.users.find_one({"id": patient["user_id"]}, {"_id": 0, "terms_version": 1, "terms_accepted_at": 1, "privacy_version": 1}) or {}
            if user.get("terms_accepted_at"):       # accepted while signing up
                for kind, version in (("ToS", user.get("terms_version")), ("Privacy", user.get("privacy_version"))):
                    if version and not any(r["type"] == kind for r in rows):
                        rows.append({"type": kind, "version": version, "at": user["terms_accepted_at"]})
        return rows

    def shown(row: dict, joined: bool) -> dict:
        return {"full_name": row.get("full_name") or "", "subject_id": row.get("subject_id") or "", "dob": str(row.get("dob") or "")[:10], "phone": row.get("phone") or "",
                "guardian": row.get("guardian"), "asked_phone": (row.get("asked_phone") or {}).get("phone") or "", "joined": joined,
                "consent": row.get("consent"), "checked": row.get("checked"), "consents": []}

    async def of_patient(patient: dict) -> dict:
        return {**shown(patient, bool(patient.get("user_id"))), "consents": await consents(patient)}

    def of_invitation(inv: dict) -> dict:
        return shown({**(inv.get("patient_data") or {}), "full_name": inv.get("full_name"), "phone": inv.get("phone")}, False)

    async def tell_the_patient(patient: dict) -> None:
        if patient.get("user_id"):
            await tools.notify_service.deliver(
                db, patient["user_id"], code="P17", title="Your details were changed",
                body=f"Your study team corrected {'the details of ' + for_whom(patient) if for_whom(patient) else 'your details'}. If something is wrong, write to them.",
                push_body="Your study team corrected your details.", route="/(app)/patient/dashboard", params={"patient": patient["id"]})

    @router.get("/patients/{patient_id}/details", dependencies=[treats])
    async def patient_details(patient_id: str, user=Depends(current_user)):
        return await of_patient(await tools._require_patient(user, patient_id))

    @router.put("/patients/{patient_id}/details", dependencies=[treats])
    async def correct_patient(patient_id: str, body: DetailsIn, user=Depends(current_user)):
        patient = await tools._require_patient(user, patient_id)
        new = new_values(body, patient)
        diff = differences(patient, new)
        if not diff:
            raise HTTPException(422, "Nothing was changed")
        said = _why(body.reason)
        new_phone = any(d["what"] == "Phone number" for d in diff)
        account = await db.users.find_one({"id": patient.get("user_id")}, {"_id": 0}) if patient.get("user_id") else None
        if new_phone:
            holder = await db.users.find_one({"phone": new["phone"], "id": {"$ne": patient.get("user_id")}}, {"_id": 0, "id": 1})
            if holder:
                raise HTTPException(409, "This phone number already belongs to another account")
        change = {k: new[k] for k in ("full_name", "dob", "guardian")}
        change["avatar_initials"] = patient.get("avatar_initials") if same_name(patient.get("full_name"), new["full_name"]) else tools.patient_initials(None, new["full_name"])
        if new_phone and account:
            change["asked_phone"] = {"phone": new["phone"], "by": user["id"], "at": datetime.now(timezone.utc)}
        elif new_phone:
            change["phone"] = new["phone"]
        if new["dob"]:
            change["age"] = age_on(new["dob"], local_day.today())
        await db.patients.update_one({"id": patient_id}, {"$set": change})
        if account:
            theirs = {}
            if new["guardian"]:
                if not same_name(account.get("full_name"), new["guardian"]["name"]) and not patient.get("guardian"):
                    theirs = {"full_name": new["guardian"]["name"]}            # the sign-in is the parent's from now on
            elif same_name(account.get("full_name"), patient.get("full_name")):
                theirs = {"full_name": new["full_name"], **({"profile.dob": new["dob"], "profile.age": change["age"]} if new["dob"] else {})}
            if theirs:
                theirs["avatar_initials"] = tools.patient_initials(None, theirs["full_name"])
                await db.users.update_one({"id": account["id"]}, {"$set": theirs})
        await tools.write_audit(user, "patient.details", "Corrected the patient's details", target_id=patient_id, patient_id=patient_id,
                                trial_id=patient.get("trial_id"), reason=said, diff=diff)
        fresh = await db.patients.find_one({"id": patient_id}, {"_id": 0})
        await tell_the_patient(fresh)
        return await of_patient(fresh)

    @router.put("/patients/{patient_id}/consent", dependencies=[treats])
    async def patient_consent(patient_id: str, body: ConsentChangeIn, user=Depends(current_user)):
        patient = await tools._require_patient(user, patient_id)
        kept = consent_to_keep(body, user)
        was = patient.get("consent")
        said = _why(body.reason) if was else ""
        earlier = sorted({d for _, _, d in done_days((patient.get("brief") or {}).get("record")) if d < kept["date"]} | {
            day async for row in db.visit_instances.find({"patient_id": patient_id, "status": "completed"}, {"_id": 0, "actual_visit_at": 1, "scheduled_date": 1})
            if (day := tools.iso(row.get("actual_visit_at") or row.get("scheduled_date") or "")[:10]) and day < kept["date"]})
        if earlier and not body.anyway:
            raise HTTPException(409, {"message": f"A visit is recorded on {day_words(earlier[0])}. That is before this consent. Check the day.", "earlier_visit": earlier[0]})
        await db.patients.update_one({"id": patient_id}, {"$set": {"consent": kept}})

        def line(c: Optional[dict]) -> str:
            return f"Version {c['version']}, {day_words(c['date'])}, {c['time']}{', video recording needed' if c.get('video') else ''}" if c else ""
        await tools.write_audit(user, "patient.consent", "Entered the signed consent" if not was else "Changed the signed consent", target_id=patient_id,
                                patient_id=patient_id, trial_id=patient.get("trial_id"), **({"reason": said} if said else {}),
                                diff=[{"what": "Signed consent", "from": line(was), "to": line(kept)}])
        return await of_patient({**patient, "consent": kept})

    @router.get("/invitations/{invitation_id}/details", dependencies=[treats])
    async def invitation_details(invitation_id: str, user=Depends(current_user)):
        return of_invitation(await invitation_of(user, invitation_id))

    @router.put("/invitations/{invitation_id}/details", dependencies=[treats])
    async def correct_invitation(invitation_id: str, body: DetailsIn, user=Depends(current_user)):
        """Before the patient has joined. A new phone gets a new code, so that whoever got the first one cannot use it."""
        inv = await invitation_of(user, invitation_id)
        data = inv.get("patient_data") or {}
        was = {**data, "full_name": inv.get("full_name"), "phone": inv.get("phone")}
        new = new_values(body, was)
        diff = differences(was, new)
        if not diff:
            raise HTTPException(422, "Nothing was changed")
        said = _why(body.reason)
        change = {"full_name": new["full_name"], "patient_data.full_name": new["full_name"], "patient_data.dob": new["dob"], "patient_data.guardian": new["guardian"]}
        if not same_name(was["full_name"], new["full_name"]):
            change["patient_data.avatar_initials"] = tools.patient_initials(None, new["full_name"])
        new_phone = any(d["what"] == "Phone number" for d in diff)
        if new_phone:
            await tools.refuse_taken_patient_contact(inv["trial_id"], new["phone"], None, new["full_name"], new["guardian"], leave_out=invitation_id)
            change.update({"phone": new["phone"], "patient_data.phone": new["phone"], "token": tools.new_invite_code()})
        done = await db.invitations.update_one({"id": invitation_id, "status": {"$in": ["pending", "expired"]}}, {"$set": change})
        if not done.matched_count:
            raise HTTPException(409, "This invitation was used or cancelled in the meantime. Open the list again.")
        await tools.write_audit(user, "patient.details", "Corrected the details of an invited patient", target_id=invitation_id,
                                trial_id=inv.get("trial_id"), reason=said, diff=diff)
        fresh = await db.invitations.find_one({"id": invitation_id}, {"_id": 0})
        sent = await tools._text_patient_invitation(fresh) == "sent" if new_phone and tools._invitation_status(fresh) == "pending" else False
        return {**of_invitation(fresh), "new_code": fresh["token"] if new_phone else None, "sms_sent": sent}

    @router.post("/me/new-phone/refuse", dependencies=[Depends(require_roles("patient"))])
    async def not_my_phone(user=Depends(current_user)):
        """"This is not my number": the old one stays, and the study team is told."""
        async for patient in db.patients.find({"user_id": user["id"], "asked_phone": {"$ne": None}}, {"_id": 0}):
            await db.patients.update_one({"id": patient["id"]}, {"$unset": {"asked_phone": ""}})
            for uid in tools.brief_notices.unique([patient.get("pi_id"), patient.get("crc_id")]):
                await tools.notify_service.deliver(
                    db, uid, code="S22", title="New phone number not confirmed",
                    body=f"{tools.brief_notices.staff_name(patient)} says the new phone number is not theirs. The old one stays.",
                    push_body=f"{tools.brief_notices.subject(patient)} did not confirm the new phone number.",
                    route="/(app)/clinical/brief-patient" if patient.get("brief") else None,
                    params={"id": patient["id"]} if patient.get("brief") else None, extra={"patient_id": patient["id"], "trial_id": patient.get("trial_id")})
        return {"ok": True}

    return router
