"""The Audit Trail screens: who did what, when, from where, and what changed.

Rows are written by ``server.write_audit`` into ``audit_logs`` and never changed or deleted by the app
(``tests/test_audit_trail.py`` checks the code for that). This module reads them:

- ``mine``      PI, CRC and other staff: only their own actions;
- ``hospital``  the admin of a hospital, and of a sponsor (2026-12-28, owner): everyone in their own organization, and
                nobody else, also not in the sponsor's own trials;
- ``network``   a CRO or SMO admin: their own people, plus what others did on their trials (for an SMO, only
                its hospitals), without sign-ins and never with a patient's name or answers;
- ``admin``     MTB admins: everyone, patients as numbers.

Which rows a person may see is decided inside the database query, before any limit. What a row says is worked out here
from its action, so older rows read the same way. Free text and clinical values are shown only to the person's own
care team (``_can_access_patient``), because older rows may carry a patient's name in their text.
"""

import asyncio
import io
import ipaddress
import os
import re
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

import blinding
import local_day
from visit_reasons import GIVEN

# ── Where a request comes from ───────────────────────────────────────────────
_client: ContextVar[Dict[str, str]] = ContextVar("audit_client", default={})


def client_info() -> Dict[str, str]:
    """{ip, device} of the request being served; empty outside a request."""
    return _client.get()


def _device(headers: Dict[str, str]) -> str:
    said = headers.get("x-mtb-device") or ""
    if said:
        return re.sub(r"[^\x20-\x7E]", "", said).strip()[:80]
    agent = headers.get("user-agent") or ""
    if "okhttp" in agent:
        return "Android app"
    if "CFNetwork" in agent:
        return "iPhone app"
    browser = next((name for key, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                           ("Safari/", "Safari")) if key in agent), "")
    system = next((name for key, name in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                          ("Mac OS", "Mac"), ("Linux", "Linux")) if key in agent), "")
    return f"{browser} on {system}" if browser and system else browser or system


def _place(headers: Dict[str, str]) -> str:
    """Roughly where, only when the hosting proxy says it; never looked up anywhere."""
    if not (os.getenv("RENDER") or os.getenv("TRUST_PROXY") == "1"):
        return ""
    return re.sub(r"[^A-Za-z .'-]", "", headers.get("cf-ipcity") or "").strip()[:60]


def _ip(headers: Dict[str, str], peer: str) -> str:
    # The forwarding headers are believed only behind the hosting proxy; anyone can send them otherwise.
    if os.getenv("RENDER") or os.getenv("TRUST_PROXY") == "1":
        peer = headers.get("cf-connecting-ip") or headers.get("true-client-ip") \
            or (headers.get("x-forwarded-for") or "").split(",")[0] or peer
    try:
        return str(ipaddress.ip_address(peer.strip()))
    except ValueError:
        return ""


class ClientInfoMiddleware:
    """Remembers the caller's phone and address for the audit rows this request writes."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        device_id = headers.get("x-mtb-device-id") or ""
        token = _client.set({"ip": _ip(headers, (scope.get("client") or ("",))[0] or ""), "device": _device(headers),
                             "device_id": device_id if re.fullmatch(r"[A-Za-z0-9-]{16,64}", device_id) else "", "place": _place(headers)})
        day = local_day.begin(headers.get(local_day.HEADER))
        try:
            await self.app(scope, receive, send)
        finally:
            local_day.end(day)
            _client.reset(token)


# ── What a row says ──────────────────────────────────────────────────────────
AREAS = {
    "patients": r"^(patient|visit|visit_instance|medication|dose)\.",
    "trials": r"^(trial|schedule|protocol|report|file|remote_audit|org\.trial_)",
    "account": r"^(auth|login|account|contact|support|notifications)\.",
}
AREAS["team"] = "^(?!" + "|".join(p[1:] for p in AREAS.values()) + ")"
FAILED = ("failure", "denied")
# These name the patient only as their target.
PATIENT_TARGET = ("patient.enroll", "patient.entry", "patient.group", "patient.group_opened", "patient.brief_record", "patient.uctsm_reconcile", "patient.view")

TITLES = {
    "auth.login": "Signed in", "auth.login_failed": "Wrong password entered", "auth.session_revoked": "Signed out",
    "auth.refresh_reuse_detected": "Session closed for safety", "account.password_change": "Password changed",
    "account.password_locked": "Too many wrong passwords",
    "account.password_forgot": "Asked for a new password code", "account.password_reset": "Password reset with a code",
    "account.password_reset_link_complete": "Password set from a link", "account.guide_read": "Guide read", "account.profile_update": "Profile updated",
    "account.terms_accept": "Terms accepted", "contact.change": "Phone or email changed", "contact.verify": "Phone or email verified",
    "support.request": "Support request sent", "support.reply": "Replied to support",
    "notifications.read_all": "Notifications marked as read",
    "patient.enroll": "Patient added", "patient.staff_change": "Patient given to a colleague", "patient.invite": "Patient invited", "patient.brief_record": "Patient record updated",
    "patient.entry": "Patient record updated", "patient.group": "Treatment group entered", "patient.group_opened": "Treatment group opened in an emergency",
    "patient.study_status": "Study status changed", "patient.uctsm_reconcile": "Patient schedule rebuilt", "patient.view": "Patient record opened", "patient.contact_change": "Phone or email changed by the patient", "patient.details": "Patient's details corrected", "patient.consent": "Signed consent",
    "visit.patch": "Trial visit updated", "visit_instance.patch": "Visit updated",
    "visit_instance.add_unscheduled": "Unscheduled visit added", "visit_instance.delete_unscheduled": "Unscheduled visit removed",
    "visit_instance.task_complete": "Visit task completed", "visit_instance.task_reopen": "Visit task reopened",
    "visit_instance.comment_add": "Visit comment added", "medication.create": "Medicine prescribed", "dose.log": "Dose recorded",
    "trial.create": "Trial added", "trial.update": "Trial details changed", "trial.site_add": "Site added to trial",
    "trial.site_pi_change": "PI of a site changed", "trial.site_remove": "Site removed from trial",
    "trial.site_import": "Sites imported", "trial.site_file_read": "Site file read", "trial.extract_details": "Protocol details read",
    "trial.extract_protocol": "Protocol read", "trial.extract_schedule": "Visit schedule read",
    "trial.consume_protocol_extraction": "Protocol schedule used", "trial.uctsm_link": "Schedule linked",
    "trial.uctsm_schedule_build": "Schedule built", "trial.share": "Trial shared", "trial.unshare": "Trial sharing stopped",
    "trial.brief_analyze": "Protocol analysis started", "trial.brief_answers": "Protocol questions answered",
    "trial.brief_template": "Schedule asked for again", "trial.brief_draft_discard": "Unsaved trial discarded",
    "trial.brief_save": "Protocol schedule saved", "trial.schedule_approve": "Schedule approved and saved", "trial.schedule_confirm": "New schedule confirmed", "trial.blinding": "Blinded trial changed", "trial.unblinded_people": "Unblinded people changed", "trial.visit_words": "Visit name for patients changed", "schedule.share": "Schedule shared", "schedule.approve": "Schedule approved",
    "schedule.flag": "Schedule flagged", "protocol.identity_quarantined": "Protocol held for checking",
    "protocol.identity_review": "Protocol check reviewed", "report.generate": "Report created",
    "report.download": "Report downloaded", "schedule.download": "Visit schedule downloaded",
    "trial.whole_prepare": "Whole trial asked for as one file", "trial.whole_download": "Whole trial downloaded",
    "visit.deviation": "Deviation decided", "visit.deviation_reason": "Reason of a deviation written", "trial.site_number": "Number of a hospital changed", "file.upload": "File uploaded", "file.delete": "File deleted",
    "organization.create": "Organization added", "organization.delete": "Organization removed", "organization.owner_backfill": "Organization admin set",
    "org.member_invite": "Member invited", "org.member_remove": "Member deactivated", "org.member_make_admin": "Member made admin", "org.access_keep": "Access kept", "org.member_remove_admin": "Admin rights removed",
    "org.member_assign_site": "Workplace changed", "team.member_update": "Member details changed",
    "team.member_remove": "Member removed", "org.site_add": "Hospital added", "org.site_edit": "Hospital corrected", "org.time_zone": "Time zone of a hospital changed", "org.site_remove": "Hospital removed",
    "org.ownership_transfer_start": "Ownership transfer started", "org.ownership_transfer_accept": "Ownership accepted",
    "org.ownership_transfer_decline": "Ownership declined", "org.ownership_transfer_cancel": "Ownership transfer cancelled",
    "org.delegation_request": "Asked to add trials",
    "org.trial_edit": "Trial details changed", "org.trial_archive": "Trial archived", "org.trial_unarchive": "Trial brought back",
    "org.trial_access_request": "Asked for a trial", "org.trial_access_share": "Trial shared with an organization",
    "org.trial_access_grant": "Trial access allowed", "org.trial_access_reject": "Trial access declined",
    "org.trial_access_revoke": "Trial access removed", "invitation.create": "Invitation sent",
    "invitation.resend": "Invitation sent again", "invitation.cancel": "Invitation cancelled",
    "invitation.accept": "Invitation accepted", "conversation.add_members": "Chat members added", "conversation.patient_group": "Group chat with patients made",
    "conversation.message_patients": "Message sent to many patients", "conversation.join_link": "Joined a group by its link",
    "conversation.leave": "Left a group chat", "conversation.remove_member": "Removed someone from a group chat",
    "conversation.report": "Chat reported", "authorization.grant": "Permission given", "authorization.revoke": "Permission removed",
    "authorization.denied": "Action not allowed", "emergency.request": "Emergency access asked",
    "emergency.approve": "Emergency access approved", "emergency.deny": "Emergency access refused",
    "emergency.end": "Emergency access ended", "emergency.cancel": "Emergency access request cancelled", "emergency.read": "Patient details read in an emergency",
    "admin.user_create": "User added", "admin.admin_create": "MTB admin added",
    "admin.password_check_failed": "Wrong password for an admin change", "admin.user_status": "User status changed", "admin.user_unlock": "User unlocked",
    "admin.user_force_logout": "User signed out by admin", "admin.user_reset_password": "Password reset sent",
    "admin.users_export": "User list downloaded", "admin.audit_export": "Audit trail downloaded",
    "admin.org_create": "Organization added", "admin.org_update": "Organization changed", "admin.org_merge": "Organizations merged",
    "admin.org_name_approve": "Organization name approved", "admin.org_name_reject": "Organization name refused",
    "admin.ticket_note": "Support reply sent", "admin.ticket_update": "Support request updated",
    "admin.terms_update": "Terms edited", "admin.terms_publish": "Terms published",
    "admin.broadcast_send": "Message sent", "admin.broadcast_schedule": "Message scheduled",
    "admin.broadcast_cancel": "Scheduled message cancelled", "admin.broadcast_respond": "Replied to a message",
    "admin.broadcast_resolve": "Message closed", "admin.alert_retry": "Tried again after an alert",
    "admin.alert_notify_user": "Person told about an alert", "admin.alert_escalate": "Alert made urgent",
    "admin.alert_again": "Tried again from System alerts", "admin.alert_resolve": "Alert solved", "admin.notification_retry": "Notice sent again",
    "admin.master_data_approve": "New word for the lists approved", "admin.master_data_reject": "New word for the lists refused",
    "admin.report_generate": "Report created", "admin.report_download": "Report downloaded",
    "admin.invitation_create": "Invitation sent", "admin.invitation_resend": "Invitation sent again",
    "admin.invitation_cancel": "Invitation cancelled", "admin.delegation_create": "Permission to add trials given",
    "admin.delegation_update": "Permission to add trials changed", "admin.delegation_suspend": "Permission to add trials paused",
    "admin.delegation_revoke": "Permission to add trials ended", "account.update": "Account changed",
    "login.success": "Signed in", "system.backup": "Backup made", "trial.brief_protocol": "Protocol details checked",
    "trial.brief_choice": "Saved schedule or new reading chosen",
    "trial.team_add": "Person put on a trial", "trial.team_remove": "Person taken off a trial",
    "trial.team_ask": "Asked to invite a new person", "trial.team_ask_cancel": "Request for a new person taken back",
    "trial.team_ask_decline": "Request for a new person declined",
}
FIELDS = {
    "full_name": "Name", "dob": "Date of birth", "scheduled_date": "Visit date", "actual_visit_at": "Visit done on",
    "missed_reason": "Reason missed", "cancelled_reason": "Reason cancelled", "protocol_id": "Protocol number",
    "study_title": "Title", "sponsor_name": "Sponsor", "sponsor_shown": "Sponsor", "recruitment_status": "Recruitment", "name": "Name", "completed": "Completed",
}
NOT_SHOWN = {"id", "seq", "task_kind", "updated_at", "updated_by", "updated_by_name", "rescheduled_from", "window_start",
             "window_end", "operational_status", "reason"}
PUBLIC_VISIT = {"status", "scheduled_date", "actual_visit_at", "visit_type", "completed", "name"}
ROLE_WORDS = {"pi": "PI", "crc": "CRC", "smo": "SMO", "cro": "CRO", "site": "Site", "sponsor": "Sponsor", "admin": "MTB admin",
              "patient": "Patient"}                       # the same words as roleText in the app
# Free text of these actions is written by the app about trials and staff, never about a patient.
SAFE_DETAIL = re.compile(r"^(trial|schedule|org|organization|team|auth|account|report\.generate|admin\.(org|terms|user_status))")
# An email address or a phone number written in a text.
CONTACT = re.compile(r"[^\s@,;()]+@[^\s@,;()]+\.\w+|\+?\d[\d ()-]{8,}\d")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_AT = re.compile(r"\d{4}-\d{2}-\d{2}T[\d:.]+(Z|[+-]\d{2}:?\d{2})?")
EXPORT_PAGE = 5000                                        # rows read at a time for the download
# What a row's note says instead of the words written for programmers ("0 visit instance(s) materialized from ...").
NOTES = {
    "patient.enroll": "The patient was added to the study.", "patient.invite": "The patient was invited to the study.",
    "patient.brief_record": "The patient's record was saved.", "patient.uctsm_reconcile": "The patient's visits were worked out again.",
    "visit.patch": "The visit was changed.", "visit_instance.patch": "The visit was changed.",
    "visit_instance.comment_add": "A comment was added to a visit.",
    "visit_instance.task_complete": "A task of a visit was completed.", "visit_instance.task_reopen": "A task of a visit was opened again.",
}
#: Notes stored in the words of the program, said for a reader (2026-12-29). What is stored never changes.
PLAIN = [(re.compile(pattern), words) for pattern, words in (
    (r"^(Signed in successfully|Revoked refresh-token family: .*)$", ""),       # the title says it all
    (r"^Refresh-token reuse detected; .*$", "An old sign-in was used again, so it was ended"),
    (r"^Granted org-admin to (\S+) in .+$", r"\1 is an administrator now"),
    (r"^Removed org-admin from (\S+) in .+$", r"\1 is no longer an administrator"),
    (r"^Archived trial (.+) for .+$", r"\1 was archived"),
    (r"^Unarchived trial (.+) for .+$", r"\1 is active again"),
    (r"^Answered (\d+) protocol-brief question\(s\)$", r"Questions answered: \1"),
    (r"^Started protocol-brief analysis of (.+)$", r"Reading of \1 started"),
    (r"^Uploaded (.+) \(\d+ bytes, scope \w+\)$", r"Uploaded \1"),
    (r"^(Invited .+ as )pi\b", r"\1PI"), (r"^(Invited .+ as )crc\b", r"\1coordinator"),
    (r"^(Invited .+ as )(site|smo)$", r"\1office staff"),
)]


def plain(detail: str) -> str:
    for pattern, words in PLAIN:
        detail = pattern.sub(words, detail)
    if detail.startswith("Generated ") and " report (" in detail:
        kind, _, rest = detail[len("Generated "):].partition(" ")
        detail = f"{kind.replace('-', ' ').capitalize()}, {rest.replace(' report (', ', ').rstrip(')')}"
    return detail


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def title_of(action: str) -> str:
    if action in TITLES:
        return TITLES[action]
    group, _, verb = action.partition(".")
    words = f"{'' if group in ('admin', 'org') else group} {verb}".replace("_", " ").replace(".", " ").strip()
    return words[:1].upper() + words[1:] if words else "Action"


def dates_in_words(text: str) -> str:
    """"Screen failure on 2026-12-25" as "Screen failure on 25 Dec 2026"; a number that is no date stays."""
    def word(m: re.Match) -> str:
        try:
            at = datetime.strptime(m.group(0), "%Y-%m-%d")
        except ValueError:
            return m.group(0)
        return f"{at.day} {at:%b %Y}"
    return re.sub(r"(?<![\d-])\d{4}-\d{2}-\d{2}(?![\dT-])", word, text)


def _in_words(value: Optional[str]) -> Optional[str]:
    """A day inside a text in words. A value that is only a day or a time stays: the reader's own clock words it."""
    return value if value is None or _DAY.fullmatch(value) or _AT.fullmatch(value) else dates_in_words(value)


def _same(a: Any, b: Any) -> bool:
    """The same value, also when a day was saved once as a day and once as midnight of it."""
    plain = lambda v: re.sub(r"T00:00(:00(\.0+)?)?(Z|\+00:?00)?$", "", str(v))  # noqa: E731
    return a is not None and b is not None and plain(a) == plain(b)


def area_of(action: str) -> str:
    return next((name for name in ("patients", "trials", "account") if re.match(AREAS[name], action)), "team")


def patient_id_of(row: dict) -> Optional[str]:
    return row.get("patient_id") or (row.get("target_id") if row.get("action") in PATIENT_TARGET else None)


def patient_number(patient: Optional[dict], pid: Optional[str] = None) -> str:
    """The one number a patient has on every page: the study's own, else one made from the record."""
    made_up = f"SUBJ-{(pid or (patient or {}).get('id') or '')[-3:].upper()}"
    return str((patient or {}).get("subject_id") or "").strip() or made_up


def patient_label(patient: Optional[dict], pid: str) -> str:
    return f"Patient {patient_number(patient, pid)}"


def _shown(value: Any) -> Optional[str]:
    """A plain value as text; None when it is a list, an id or a structure, which would not read as words."""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str) and not UUID.search(value):
        return value[:300]
    return None


def _text(value: Any) -> Optional[str]:
    return value if value is None or isinstance(value, str) else _shown(value)


def changes_of(row: dict, clinical: bool) -> List[dict]:
    """[{what, from, to}]: ``from`` is None when the row does not hold the old value (rows before 2026-12-22)."""
    if isinstance(row.get("diff"), list):
        return [{"what": c.get("what"), "from": _in_words(_text(c.get("from"))), "to": _in_words(_text(c.get("to")))} for c in row["diff"]
                if (clinical or not c.get("private")) and not _same(c.get("from"), c.get("to"))]
    after, before = row.get("changes"), row.get("before")
    if not isinstance(after, dict):
        return []
    out = []
    for key, value in after.items():
        if key in NOT_SHOWN or (area_of(row.get("action") or "") == "patients" and not clinical and key not in PUBLIC_VISIT):
            continue
        old = _shown(before.get(key)) if isinstance(before, dict) else None
        new = _shown(value)
        if isinstance(before, dict) and before.get(key) == value or _same(old, new):
            continue
        out.append({"what": FIELDS.get(key) or key.replace("_", " ").capitalize(), "from": _in_words(old) if new is not None else None,
                    "to": _in_words(new)})
    return out


def _reason(row: dict) -> str:
    changes = row.get("changes") if isinstance(row.get("changes"), dict) else {}
    return str(row.get("reason") or changes.get("reason") or changes.get("missed_reason") or changes.get("cancelled_reason") or "")


# ── Reading ──────────────────────────────────────────────────────────────────
Area = Literal["patients", "trials", "team", "account"]
GROUPS = {"mine": ["day", "patient"], "hospital": ["day", "person"], "network": ["day", "organization", "person"],
          "admin": ["day", "organization", "person"]}
MTB = "-mtb"                                              # the group of what MTB's own admins did
NONE = "-"                                                # the group of rows without an organization or a person
_PID = {"$ifNull": ["$patient_id", {"$cond": [{"$in": ["$action", list(PATIENT_TARGET)]}, "$target_id", None]}]}


def _instant(value: Optional[str], what: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise HTTPException(400, f"{what} is not a date") from error
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


class Filter:
    """The filters every list here takes."""

    def __init__(self, person: Optional[str] = None, organization: Optional[str] = None, trial: Optional[str] = None,
                 patient: Optional[str] = None, role: Optional[str] = None, area: Optional[Area] = None,
                 start: Optional[str] = Query(None, alias="from"), end: Optional[str] = Query(None, alias="to"),
                 q: Optional[str] = Query(None, max_length=200)):
        self.values = dict(person=person, organization=organization, trial=trial, patient=patient, role=role, area=area,
                           start=start, end=end, q=q)


async def present_rows(db: Any, can_access_patient: Callable[..., Any], user: dict, kind: str, rows: List[dict]) -> List[dict]:
    """Stored rows as the Audit Trail shows them to ``user``: patients as numbers, answers for their care team only."""
    pids = {p for p in map(patient_id_of, rows) if p}
    actors = {r["user_id"] for r in rows if r.get("role") == "patient" and r.get("user_id")}
    patients = await db.patients.find({"$or": [{"id": {"$in": list(pids)}}, {"user_id": {"$in": list(actors)}}]},
                                      {"_id": 0}).to_list(None) if pids or actors else []
    by_id = {p["id"]: p for p in patients}

    def himself(r: dict) -> dict:
        """The patient who did this, as the row's own study knows them. A person in two studies has a number in each;
        when the row does not say which study, neither number is told (2026-12-27: it named the other study's)."""
        his = [p for p in patients if p.get("user_id") and p["user_id"] == r.get("user_id")]
        here = [p for p in his if p["id"] == patient_id_of(r)] or [p for p in his if r.get("trial_id") and p.get("trial_id") == r["trial_id"]]
        return here[0] if here else his[0] if len(his) == 1 else {"id": r.get("user_id")}
    trials = {t["id"]: t.get("protocol_id") or t.get("title") or t.get("study_title") or "" for t in await db.trials.find(
        {"id": {"$in": list({r["trial_id"] for r in rows if r.get("trial_id")})}},
        {"_id": 0, "id": 1, "protocol_id": 1, "title": 1, "study_title": 1}).to_list(None)}
    # A trial marked as blinded later: the answers to its group's questions were written down before that.
    hidden = await blinding.names_of(db, list(trials))
    unnamed = {r["user_id"] for r in rows if r.get("user_id") and not r.get("user_name")}
    names = {u["id"]: u.get("full_name") or "" for u in await db.users.find(
        {"id": {"$in": list(unnamed)}}, {"_id": 0, "id": 1, "full_name": 1}).to_list(None)} if unnamed else {}
    # An MTB admin's change to an account names it by its email: for a patient (or an account that is gone) it is hidden.
    changed = {r["target_id"] for r in rows if (r.get("action") or "").startswith("admin.user_") and r.get("target_id")}
    staff = set(await db.users.distinct("id", {"id": {"$in": list(changed)}, "role": {"$ne": "patient"}})) if changed else set()
    people = {p["user_id"]: p for p in await db.patients.find({"user_id": {"$in": list(changed - staff)}},
                                                              {"_id": 0}).to_list(None)} if changed - staff else {}
    opens: Dict[str, bool] = {}
    for pid in pids:
        opens[pid] = user["role"] in ("pi", "crc") and pid in by_id and bool(await can_access_patient(user, by_id[pid]))

    def one(r: dict) -> dict:
        action, pid = r.get("action") or "", patient_id_of(r)
        own = r.get("user_id") == user["id"]
        clinical = opens.get(pid, False) if pid else own and action != "patient.invite"
        who = r.get("user_name") or names.get(r.get("user_id"), "")
        if r.get("role") == "patient" and not own:
            him = himself(r)
            who = patient_label(him, him.get("id") or "")
        detail = str(r.get("detail") or "") if (clinical if pid or area_of(action) == "patients" else
                                                own or bool(SAFE_DETAIL.match(action))) else ""
        about = r.get("target_id") if r.get("target_id") in changed - staff else None
        if detail and not own and (about or r.get("role") == "patient"):
            him = people.get(about) if about else himself(r)
            label = patient_label(him, (him or {}).get("id") or about or r.get("user_id") or "")
            for name in filter(None, ((him or {}).get("full_name"), "" if about else r.get("user_name"))):
                detail = detail.replace(name, label)
            detail = CONTACT.sub(label, detail)
        if detail and action in NOTES:
            detail = "The patient accepted the invitation and joined the study." if action == "patient.enroll" and r.get("role") == "patient" \
                else NOTES[action]
        detail = plain(detail)
        # The phone and address are the person's own; other organizations never see them.
        near = own or kind in ("admin", "hospital") or (kind == "network" and (r.get("org") or "") == (user.get("organization") or "").strip())
        return {
            "id": r.get("id"), "at": r.get("created_at"), "area": area_of(action), "action": action,
            "title": (clinical and r.get("private_title")) or r.get("title") or (
                "Joined the study" if action == "patient.enroll" and r.get("role") == "patient" else title_of(action)),
            "failed": r.get("status") in FAILED, "mine": own,
            "who": who or "System", "who_id": r.get("user_id") or NONE, "role": r.get("role") or "", "org": r.get("org") or "",
            "patient": patient_label(by_id.get(pid), pid) if pid else "", "patient_id": pid or "",
            "trial": trials.get(r.get("trial_id"), ""), "trial_id": r.get("trial_id") or "",
            "changes": [{**c, "from": "Blinded" if c["from"] else c["from"], "to": "Blinded" if c["to"] else c["to"]}
                        if c["what"] in hidden.get(r.get("trial_id"), ()) else c for c in changes_of(r, clinical)], "reason": dates_in_words(_reason(r)) if clinical or not pid else GIVEN if _reason(r) else "",
            "detail": dates_in_words(UUID.sub("", detail).replace("  ", " ").strip()),
            "device": (r.get("device") or "") if near else "", "ip": (r.get("ip") or "") if near else "",
        }
    return [one(r) for r in rows]


async def old_rows(db: Any, user: dict, rows: List[dict]) -> List[dict]:
    """Rows for an MTB admin in the shape of the older address /admin/audit-logs, which the admin Home reads. They say no more than the Audit Trail does (2026-12-26: they used to give the
    stored rows, with patients' names, phone numbers and answers)."""
    async def none(*_: Any) -> bool:
        return False
    return [{"id": i["id"], "created_at": i["at"], "user_id": r.get("user_id"), "user_name": i["who"], "role": i["role"], "org": i["org"],
             "action": i["action"], "category": r.get("category"), "status": r.get("status"), "detail": i["detail"] or i["title"],
             "trial_id": i["trial_id"] or None, "patient_id": i["patient_id"] or None, "ip": i["ip"], "device": i["device"]}
            for i, r in zip(await present_rows(db, none, user, "admin", rows), rows)]


async def own_people(db: Any, name: str) -> dict:
    """Query: what the people of the organization ``name`` did there."""
    members = await db.users.distinct("id", {"organization": name, "role": {"$ne": "patient"}})
    # An organization that was renamed: its people's older rows carry the old name. A name that is another
    # organization's today is that organization's row, even when the person works here now.
    older = [o for o in await db.audit_logs.distinct("org", {"user_id": {"$in": members}}) if o != name]
    taken = set(await db.organizations.distinct("name", {"name": {"$in": older}})) if older else set()
    return {"role": {"$ne": "patient"}, "$or": [{"org": name}, {"user_id": {"$in": members},
                                                               "org": {"$in": [o for o in older if o not in taken]}}]}


def create_router(current_user: Callable[..., Any], *, db: Any, find_org: Callable[[Optional[str]], Any],
                  owned_trials: Callable[[Any, dict], Any], can_access_patient: Callable[[dict, dict], Any],
                  require_patient: Callable[[dict, str], Any], audit: Callable[..., Any]) -> APIRouter:
    router = APIRouter(prefix="/api/audit")

    async def scope_of(user: dict) -> tuple[str, dict]:
        """(kind, the database query of the rows this person may see)."""
        mine = {"user_id": user["id"]}
        if user["role"] == "admin":
            return "admin", {}
        name = (user.get("organization") or "").strip()
        org = await find_org(name) if user.get("org_admin") and name and user["role"] != "patient" else None
        if not org:
            return "mine", mine
        own = await own_people(db, name)
        kind = org.get("type")
        if kind not in ("cro", "smo"):
            return "hospital", own
        # An SMO too: only trials it owns. Until 2026-12-27 the hospital names it typed itself decided, also in trials
        # another organization had given it.
        trials = [t["id"] for t in await owned_trials(db, org)]
        # A hospital, so an SMO too, never reads that another one archived a trial (2026-12-28).
        others: Dict[str, Any] = {"role": {"$ne": "patient"}, "action": {
            "$not": re.compile(r"^(auth|login|account|contact|support|notifications|conversation|remote_audit|emergency)\.|^patient\.view$"
                               + (r"|^org\.trial_(un)?archive$" if kind == "smo" else ""))}}
        return "network", {"$or": [own, {**others, "trial_id": {"$in": list(set(trials))}}]}

    async def filters(*, person=None, organization=None, trial=None, patient=None, role=None, area=None, start=None,
                      end=None, q=None, user: dict) -> List[dict]:
        out: List[dict] = []
        if person:
            out.append({"user_id": None if person == NONE else person})
        if organization:
            out.append(of_organization(organization))
        if trial:
            out.append({"trial_id": trial})
        if patient:
            out.append(of_patient(patient))
        if role:
            out.append({"role": role})
        if area:
            out.append({"action": {"$regex": AREAS[area]}})
        at = {k: v for k, v in (("$gte", _instant(start, "from")), ("$lt", _instant(end, "to"))) if v}
        if at:
            out.append({"created_at": at})
        words = (q or "").strip()[:80]
        if words:
            has = {"$regex": re.escape(words), "$options": "i"}
            trials = await db.trials.distinct("id", {"$or": [{"protocol_id": has}, {"title": has}, {"study_title": has}]})
            number = {"$regex": re.escape(re.sub(r"(?i)^patient\s+", "", words)), "$options": "i"}
            found = await db.patients.find({"subject_id": number}, {"_id": 0, "id": 1, "user_id": 1, "trial_id": 1}).to_list(1000)
            patients = [p["id"] for p in found]
            # What a patient did carries only their account. Someone in two studies is found by a number only in the rows
            # of that study: no list may tell that the two numbers are one person.
            theirs = [p for p in found if p.get("user_id")]
            studies: Dict[str, int] = {}
            for p in await db.patients.find({"user_id": {"$in": [p["user_id"] for p in theirs]}}, {"_id": 0, "user_id": 1}).to_list(None) \
                    if theirs else []:
                studies[p["user_id"]] = studies.get(p["user_id"], 0) + 1
            low = words.casefold()
            # Never the stored text or a patient's own name: a match would confirm what the screen hides.
            named = [a for a in await db.audit_logs.distinct("action") if low in title_of(a).casefold()]
            changed = {"$or": [{f"diff.{key}": has} for key in ("what", "from", "to")]}
            readable = {"diff": {"$elemMatch": {"private": {"$ne": True}, "$or": [{key: has} for key in ("what", "from", "to")]}}}
            # The care team also reads which answer or event a row is about ("Patient marked as dropout"), so they find it.
            care = []
            if user["role"] in ("pi", "crc"):
                said = {"$or": [{"private_title": has}, changed]}
                about = [p for p in await db.audit_logs.distinct("patient_id", said) if p]
                own = await db.patients.find({"id": {"$in": about}, "$or": [{"pi_id": user["id"]}, {"crc_id": user["id"]}]}, {"_id": 0}).to_list(None)
                opens = [p["id"] for p in own if await can_access_patient(user, p)]
                care = [{"$and": [{"patient_id": {"$in": opens}}, said]}] if opens else []
            out.append({"$or": [{"user_name": has, "role": {"$ne": "patient"}}, {"title": has}, {"org": has},
                                {"action": {"$in": named}}, readable, *care,
                                {"role": "patient", "user_id": {"$in": [i for i, n in studies.items() if n == 1]}},
                                *({"role": "patient", "user_id": p["user_id"], "trial_id": p.get("trial_id")}
                                  for p in theirs if studies.get(p["user_id"], 0) > 1),
                                {"trial_id": {"$in": trials[:1000]}}, {"patient_id": {"$in": patients[:1000]}},
                                {"action": {"$in": list(PATIENT_TARGET)}, "target_id": {"$in": patients[:1000]}}]})
        return out

    def of_organization(name: str) -> dict:
        if name not in (NONE, MTB):
            return {"org": name}
        return {"org": {"$in": ["", None]}, "role": "admin" if name == MTB else {"$ne": "admin"}}

    def of_patient(pid: str) -> dict:
        if pid == NONE:
            return {"$expr": {"$eq": [{"$ifNull": [_PID, ""]}, ""]}}
        return {"$or": [{"patient_id": pid}, {"action": {"$in": list(PATIENT_TARGET)}, "target_id": pid}]}

    def both(scope: dict, more: List[dict]) -> dict:
        parts = [p for p in [scope, *more] if p]
        return {"$and": parts} if parts else {}

    async def present(user: dict, kind: str, rows: List[dict]) -> List[dict]:
        return await present_rows(db, can_access_patient, user, kind, rows)

    async def page(user: dict, kind: str, query: dict, before: Optional[str], limit: int) -> dict:
        if before:
            at, _, last = before.partition("|")
            moment = _instant(at, "before")
            query = both(query, [{"$or": [{"created_at": {"$lt": moment}}, {"created_at": moment, "id": {"$lt": last}}]}])
        rows = await db.audit_logs.find(query, {"_id": 0}).sort([("created_at", -1), ("id", -1)]).to_list(limit + 1)
        more, rows = len(rows) > limit, rows[:limit]
        return {"items": await present(user, kind, rows),
                "next": f"{rows[-1]['created_at'].isoformat()}|{rows[-1]['id']}" if more else None}

    async def allowed(user: dict, f: Filter) -> tuple[str, dict]:
        kind, scope = await scope_of(user)
        return kind, both(scope, await filters(**f.values, user=user))

    @router.get("/scope")
    async def scope(user=Depends(current_user)):
        """Which Audit Trail this person has, and accounts with many wrong passwords today."""
        kind, query = await scope_of(user)
        alerts = []
        if kind in ("admin", "hospital"):
            since = datetime.now(timezone.utc) - timedelta(hours=24)
            rows = await db.audit_logs.aggregate([
                {"$match": both(query, [{"action": "auth.login_failed", "created_at": {"$gte": since}}])},
                {"$sort": {"created_at": -1}},
                {"$group": {"_id": "$user_id", "count": {"$sum": 1}, "row": {"$first": "$$ROOT"}}},
                {"$match": {"count": {"$gte": 5}}}, {"$sort": {"count": -1}}, {"$limit": 5}]).to_list(5)
            shown = await present(user, kind, [r["row"] for r in rows])
            alerts = [{"count": r["count"], **{k: s[k] for k in ("who", "who_id", "role", "org")}} for r, s in zip(rows, shown)]
        return {"kind": kind, "groups": GROUPS[kind], "alerts": alerts}

    @router.get("/entries")
    async def entries(before: Optional[str] = None, limit: int = Query(40, ge=1, le=100), f: Filter = Depends(),
                      user=Depends(current_user)):
        kind, query = await allowed(user, f)
        return await page(user, kind, query, before, limit)

    @router.get("/groups")
    async def groups(by: Literal["patient", "person", "organization"], skip: int = Query(0, ge=0),
                     limit: int = Query(20, ge=1, le=50), f: Filter = Depends(), user=Depends(current_user)):
        """One entry per patient, person or organization, the most recent first; with its latest three actions
        (not for people, who open as a list)."""
        kind, query = await allowed(user, f)
        if by not in GROUPS[kind]:
            raise HTTPException(403, "This grouping is not available to you")
        without = {"$cond": [{"$eq": ["$role", "admin"]}, MTB, ""]}
        key = {"patient": _PID, "person": "$user_id",
               "organization": {"$cond": [{"$in": [{"$ifNull": ["$org", ""]}, ["", None]]}, without, "$org"]}}[by]
        stages: List[dict] = [{"$match": query}, {"$sort": {"created_at": -1}},
                              {"$group": {"_id": {"$ifNull": [key, ""]}, "count": {"$sum": 1}, "last": {"$max": "$created_at"},
                                          "failed": {"$sum": {"$cond": [{"$in": ["$status", list(FAILED)]}, 1, 0]}},
                                          "row": {"$first": "$$ROOT"}}}]
        # Actions that belong to no patient go last.
        stages += [{"$addFields": {"none": {"$cond": [{"$eq": ["$_id", ""]}, 1, 0]}}},
                   {"$sort": {**({"none": 1} if by == "patient" else {}), "last": -1, "_id": 1}},
                   {"$skip": skip}, {"$limit": limit + 1}]
        found = await db.audit_logs.aggregate(stages, allowDiskUse=True).to_list(limit + 1)
        more, found = len(found) > limit, found[:limit]
        heads = await present(user, kind, [g["row"] for g in found])

        async def latest(g: dict) -> List[dict]:
            if by == "person":
                return []
            if by == "organization":
                only = of_organization(g["_id"] or NONE)
            else:
                only = of_patient(g["_id"] or NONE)
            return (await page(user, kind, both(query, [only]), None, 3))["items"]
        lists = await asyncio.gather(*(latest(g) for g in found))
        label = {"patient": lambda h: h["patient"] or "Other actions", "person": lambda h: h["who"],
                 "organization": lambda h: h["org"] or ("MTB" if h["role"] == "admin" else "No organization")}[by]
        return {"items": [{"key": g["_id"] or NONE, "label": label(h), "role": h["role"], "org": h["org"], "trial": h["trial"],
                           "count": g["count"], "failed": g["failed"], "last": g["last"], "items": items}
                          for g, h, items in zip(found, heads, lists)], "next": skip + limit if more else None}

    @router.get("/options")
    async def options(user=Depends(current_user)):
        """What the Filters card offers: only what this person's own list holds."""
        kind, query = await scope_of(user)

        async def values(field: Any) -> List[dict]:
            return await db.audit_logs.aggregate([
                {"$match": query}, {"$group": {"_id": {"$ifNull": [field, ""]}, "last": {"$max": "$created_at"}, "row": {"$first": "$$ROOT"}}},
                {"$match": {"_id": {"$ne": ""}}}, {"$sort": {"last": -1}}, {"$limit": 300}], allowDiskUse=True).to_list(300)
        trials = await values("$trial_id")
        out: Dict[str, List[dict]] = {"trials": [{"id": s["trial_id"], "label": s["trial"]} for s in
                                                 await present(user, kind, [t["row"] for t in trials]) if s["trial"]]}
        if kind == "mine":
            out["patients"] = [{"id": s["patient_id"], "label": s["patient"]} for s in
                               await present(user, kind, [p["row"] for p in await values(_PID)])]
        else:
            out["people"] = [{"id": s["who_id"], "label": s["who"]} for s in
                             await present(user, kind, [p["row"] for p in await values("$user_id")])]
            out["roles"] = [{"id": r["_id"], "label": r["_id"]} for r in await values("$role")]
            if kind != "hospital":
                out["organizations"] = [{"id": o["_id"], "label": o["_id"]} for o in await values("$org")]
        return {k: sorted(v, key=lambda o: o["label"].casefold()) for k, v in out.items()}

    @router.get("/patients/{patient_id}")
    async def patient_history(patient_id: str, before: Optional[str] = None, limit: int = Query(40, ge=1, le=100),
                              user=Depends(current_user)):
        """Everyone's actions for one patient, for their care team."""
        if user["role"] not in ("pi", "crc"):
            raise HTTPException(403, "Only the patient's PI and CRC can open this history")
        patient = await require_patient(user, patient_id)
        return {"patient": patient_label(patient, patient_id), **await page(user, "mine", of_patient(patient_id), before, limit)}

    @router.get("/count")
    async def how_many(f: Filter = Depends(), user=Depends(current_user)):
        """How many rows the download holds: said before everything is downloaded."""
        _, query = await allowed(user, f)
        return {"count": await db.audit_logs.count_documents(query)}

    @router.get("/export")
    async def export(tz: str = "UTC", why: Optional[str] = None, f: Filter = Depends(), user=Depends(current_user)):
        """The same list as an Excel file, the newest first: every row there is, however many (owner, 2026-12-28). ``why``:
        the reason, from ``POST /downloads/why`` (downloads.py). A patient stands with the hospital's number in front."""
        kind, query = await allowed(user, f)
        if kind == "mine" and user["role"] not in ("pi", "crc"):
            raise HTTPException(403, "Only a PI, CRC or organization admin can download the audit trail")
        import downloads                                    # they send notices, which need the settings of .env
        import hospital_numbers
        reason = await downloads.answered(db, user, why)
        try:
            zone, zone_name = ZoneInfo(tz), tz
        except (KeyError, ValueError, OSError):
            zone, zone_name = timezone.utc, "UTC"
        book, last = Book(zone, zone_name), None
        numbers: Dict[str, str] = {}                        # patient id -> "01-1001"
        hospitals: dict = {}
        trials: set = set()
        while True:                                         # page by page, so a long list never fills the memory
            more = [{"$or": [{"created_at": {"$lt": last["created_at"]}}, {"created_at": last["created_at"], "id": {"$lt": last["id"]}}]}] \
                if last else []
            rows = await db.audit_logs.find(both(query, more), {"_id": 0}).sort([("created_at", -1), ("id", -1)]).to_list(EXPORT_PAGE)
            if rows:
                shown = await present(user, kind, rows)
                new = {r["patient_id"] for r in shown if r["patient_id"]} - set(numbers)
                people = await db.patients.find({"id": {"$in": list(new)}}, {"_id": 0}).to_list(None) if new else []
                at = await hospital_numbers.of_patients(db, people) if people else {}
                hospitals.update(at)
                numbers.update({p["id"]: hospital_numbers.written(at, p["id"], patient_number(p)) for p in people})
                trials |= {r["trial_id"] for r in shown if r["trial_id"]}
                for r in shown:
                    if r["patient_id"] in numbers:
                        r["patient"] = f"Patient {numbers[r['patient_id']]}"
                await asyncio.to_thread(book.add, shown)
            if len(rows) < EXPORT_PAGE:
                break
            last = rows[-1]
        content = await asyncio.to_thread(book.bytes)
        await hospital_numbers.used(db, hospitals)
        await downloads.keep(db, user, reason, file="Audit trail", form="Excel", patients=numbers.values(), trials=trials)
        await audit(user, "admin.audit_export", f"Downloaded {book.rows} audit rows")
        return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="audit-trail.xlsx"', "Cache-Control": "no-store"})

    return router


def _value_words(value: Any, zone: Any) -> str:
    """A stored value as the screen shows it (valueText in the app): days and times in words, on the reader's clock."""
    text = "" if value is None else str(value)
    if _DAY.fullmatch(text):
        return dates_in_words(text)
    if not _AT.fullmatch(text):
        return text
    if re.search(r"T00:00(:00(\.0+)?)?(Z|\+00:?00)?$", text):      # a plain day, stored as midnight UTC
        return dates_in_words(text[:10])
    at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return _when(at if at.tzinfo else at.replace(tzinfo=timezone.utc), zone)


def _when(at: datetime, zone: Any, seconds: bool = False) -> str:
    here = at.astimezone(zone)
    clock = f"{here.hour % 12 or 12}:{here:%M}{f':{here:%S}' if seconds else ''} {'am' if here.hour < 12 else 'pm'}"
    return f"{here.day} {here:%b %Y}, {clock}"


def row_words(i: dict, zone: Any) -> List[str]:
    """A shown row as text, in the order of ``Book.HEADS``, with the time first."""
    words = [(c["what"], _value_words(c["from"], zone), _value_words(c["to"], zone)) for c in i["changes"]]
    changed = "; ".join(f"{what}: {was} -> {now}" if was else f"{what}: {now}" if now else what
                        for what, was, now in words) or i.get("detail", "")        # the note, as on the screen
    return [_when(i["at"], zone, seconds=True), i["who"], ROLE_WORDS.get(i["role"], i["role"]), i["org"], i["title"],
            "Failed" if i["failed"] else "Done", i["trial"], i["patient"], changed, i["reason"], i["device"], i["ip"]]


class Book:
    """The Excel file of the download, written row by row: it holds every row there is (owner, 2026-12-28), so nothing is
    kept in memory. A sheet of Excel ends at 1,048,576 rows; a longer list goes on in the next sheet."""
    HEADS = ("Who", "Role", "Organization", "Action", "Result", "Trial", "Patient", "What changed", "Reason", "Phone or browser", "IP address")
    WIDTHS = (26, 24, 10, 26, 32, 9, 18, 20, 48, 28, 28, 18)
    PER_SHEET = 1_000_000
    _bad = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

    def __init__(self, zone: Any, zone_name: str):
        from openpyxl import Workbook
        self.zone, self.zone_name = zone, zone_name
        self.book, self.sheet, self.rows = Workbook(write_only=True), None, 0

    def _row(self, values: Any, bold: bool = False) -> None:
        from openpyxl.cell import WriteOnlyCell
        from openpyxl.styles import Font
        cells = []
        for value in values:
            cell = WriteOnlyCell(self.sheet, self._bad.sub("", str(value))[:32000])
            cell.data_type = "s"                          # text that starts with "=" stays text
            if bold:
                cell.font = Font(bold=True)
            cells.append(cell)
        self.sheet.append(cells)

    def _next_sheet(self) -> None:
        number = len(self.book.worksheets) + 1
        self.sheet = self.book.create_sheet("Audit trail" if number == 1 else f"Audit trail {number}")
        for column, width in zip("ABCDEFGHIJKL", self.WIDTHS):
            self.sheet.column_dimensions[column].width = width
        self.sheet.freeze_panes = "A2"
        self._row([f"When ({self.zone_name})", *self.HEADS], bold=True)

    def add(self, items: List[dict]) -> None:
        for i in items:
            if self.sheet is None or self.rows and self.rows % self.PER_SHEET == 0:
                self._next_sheet()
            self.rows += 1
            self._row(row_words(i, self.zone))

    def bytes(self) -> bytes:
        if self.sheet is None:
            self._next_sheet()
        out = io.BytesIO()
        self.book.save(out)
        return out.getvalue()


def workbook(items: List[dict], zone: Any, zone_name: str) -> bytes:
    book = Book(zone, zone_name)
    book.add(items)
    return book.bytes()


async def ensure_indexes(db: Any) -> None:
    for field in ("user_id", "org", "trial_id", "patient_id", "target_id", "action"):
        await db.audit_logs.create_index([(field, 1), ("created_at", -1)])
    await db.audit_logs.create_index([("created_at", -1), ("id", -1)])
