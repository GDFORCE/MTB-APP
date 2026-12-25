"""My Trial Board — Dawn Rounds clinical-trials backend.

Production-grade FastAPI app with:
- JWT auth (access + refresh)
- Role-based access (sponsor / pi / crc / patient)
- Trials, visits, patients, notifications CRUD
- Real-time chat over WebSocket (1-to-1 + group, typing, read receipts)
- MongoDB persistence
"""
from fastapi import FastAPI, APIRouter, BackgroundTasks, Depends, HTTPException, status, WebSocket, WebSocketDisconnect, Query, UploadFile, File, Form, Request
from fastapi.security import OAuth2PasswordBearer
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection
from starlette.responses import Response
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ReturnDocument, UpdateOne
from pymongo.errors import DuplicateKeyError
import os, re, json, logging, uuid, asyncio, hashlib, secrets, time, unicodedata
from pathlib import Path
from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, ValidationError, validate_email
from typing import Annotated, Any, List, Optional, Dict, Literal, Tuple
from datetime import datetime, date, timezone, timedelta
from passlib.context import CryptContext
import jwt

import audit_trail
import local_day
import master_data
import otp_service
from chat_realtime import ChatRealtime
import protocol_extraction as pe
import protocol_identity_runtime as identity_runtime
from schedule_schema import apply_temporal_amount, classify_visit_activities, TemporalAmount
import storage as file_storage
import google_places
from app.db.base import build_session_factory
from app.services.operational_bridge import OperationalBridgeService
from app.api.legacy_guard import refuse_if_migrated
from app.services.operational_projection import bridge_visit_documents

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# ── Config ───────────────────────────────────────────────────────────────────
ON_RENDER = os.environ.get('RENDER') == 'true'
MONGO_URL = os.environ['MONGO_URL']
DB_NAME = os.environ['DB_NAME']
JWT_SECRET = os.environ.get('JWT_SECRET', 'dawn-rounds-dev-secret-change-me')
JWT_REFRESH_SECRET = os.environ.get('JWT_REFRESH_SECRET', 'dawn-rounds-dev-refresh-secret')
ALGO = 'HS256'
ACCESS_MIN = 15
REFRESH_DAYS = 30

DEMO_ACCOUNT_EMAILS = frozenset(
    f'{role}@mtb.app' for role in ('admin', 'sponsor', 'cro', 'smo', 'site', 'pi', 'crc', 'patient')
)


# Demo accounts have shared, documented passwords, so they are refused on Render
# unless the owner turns them on there with ALLOW_DEMO_LOGIN_ON_RENDER=true.
ALLOW_DEMO_LOGIN_ON_RENDER = os.environ.get('ALLOW_DEMO_LOGIN_ON_RENDER', '').strip().lower() == 'true'


def _demo_account_on_render(user: dict) -> bool:
    if ALLOW_DEMO_LOGIN_ON_RENDER:
        return False
    return ON_RENDER and (user.get('email') or '').strip().lower() in DEMO_ACCOUNT_EMAILS


client = AsyncIOMotorClient(MONGO_URL, tz_aware=True)
db = client[DB_NAME]
pwd_ctx = CryptContext(schemes=['bcrypt'], deprecated='auto')

# Requests that change something else than the trial itself: they stay possible while it is archived.
STILL_WHEN_ARCHIVED = re.compile(r'/archive$|/access-requests|/shares|/organizations$|/active$|-preview$|/preview$|^/api/admin/')
ARCHIVED = 'This trial is archived: it can be read but not changed. The administrator of its organization can bring it back.'


async def _archived_trial_is_read_only(connection: HTTPConnection):
    """An archived trial takes no change of itself, its sites, its schedule or its patients (2026-12-25; before, only a
    flag was set and a PI could still invite patients and save records). Trials named in the request's body are checked
    where they are read (``_open_trial``)."""
    if connection.scope.get('type') != 'http' or connection.scope.get('method') in ('GET', 'HEAD', 'OPTIONS'):
        return
    held = connection.path_params
    if not held or STILL_WHEN_ARCHIVED.search(connection.url.path):
        return
    trial_id = held.get('trial_id')
    if not trial_id and held.get('patient_id'):
        trial_id = ((await db.patients.find_one({'id': held['patient_id']}, {'_id': 0, 'trial_id': 1})) or {}).get('trial_id')
    if not trial_id and held.get('instance_id'):
        trial_id = ((await db.visit_instances.find_one({'id': held['instance_id']}, {'_id': 0, 'trial_id': 1})) or {}).get('trial_id')
    if trial_id:
        await _open_trial(trial_id)


async def _open_trial(trial_id: str) -> None:
    if await db.trials.find_one({'id': trial_id, 'archived': True}, {'_id': 1}):
        raise HTTPException(409, ARCHIVED)


app = FastAPI(title="My Trial Board", dependencies=[Depends(_archived_trial_is_read_only)])
api = APIRouter(prefix='/api')
oauth2 = OAuth2PasswordBearer(tokenUrl='/api/auth/login', auto_error=False)

def now(): return datetime.now(timezone.utc)
def iso(d): return d.isoformat() if isinstance(d, datetime) else d


def normalize_email(value: Optional[str]) -> Optional[str]:
    clean = str(value or '').strip().lower()
    return clean or None


def _without_brackets(value):
    if isinstance(value, str) and ('<' in value or '>' in value):
        raise ValueError('An email address cannot contain < or >')
    return value


# The library alone reads "Asha <asha@site.in>" as asha@site.in.
PlainEmail = Annotated[EmailStr, BeforeValidator(_without_brackets)]


def _real_email(value: str) -> str:
    """A newly typed email, checked as the app does (`frontend/src/lib/email.ts`).
    The library alone lets an emoji, a curly quote or a very long name through."""
    try:
        email = validate_email(value)[1].lower()
    except ValueError:
        email = ''
    if len(email.rsplit('.', 1)[-1]) < 2 or len(email.split('@')[0]) > 64 or any(
            unicodedata.category(ch)[0] not in 'LMN' and ch not in "@.!#$%&'*+/=?^_`{|}~-" for ch in value.strip()):
        raise HTTPException(400, 'Please enter a valid email address.')
    return email


# Calling codes are 1-4 digits and several are shared, so we only need the set of
# valid prefixes to split a submitted number — not the country it belongs to.
CALLING_CODES = frozenset({
    '1', '7', '20', '27', '30', '31', '32', '33', '34', '36', '39', '40', '41', '43', '44',
    '45', '46', '47', '48', '49', '51', '52', '53', '54', '55', '56', '57', '58', '60', '61',
    '62', '63', '64', '65', '66', '81', '82', '84', '86', '90', '91', '92', '93', '94', '95',
    '98', '211', '212', '213', '216', '218', '220', '221', '222', '223', '224', '225', '226',
    '227', '228', '229', '230', '231', '232', '233', '234', '235', '236', '237', '238', '239',
    '240', '241', '242', '243', '244', '245', '246', '248', '249', '250', '251', '252', '253',
    '254', '255', '256', '257', '258', '260', '261', '262', '263', '264', '265', '266', '267',
    '268', '269', '290', '291', '297', '298', '299', '350', '351', '352', '353', '354', '355',
    '356', '357', '358', '359', '370', '371', '372', '373', '374', '375', '376', '377', '378',
    '379', '380', '381', '382', '383', '385', '386', '387', '389', '420', '421', '423', '500',
    '501', '502', '503', '504', '505', '506', '507', '508', '509', '590', '591', '592', '593',
    '594', '595', '596', '597', '598', '599', '670', '672', '673', '674', '675', '676', '677',
    '678', '679', '680', '681', '682', '683', '685', '686', '687', '688', '689', '690', '691',
    '692', '850', '852', '853', '855', '856', '880', '886', '960', '961', '962', '963', '964',
    '965', '966', '967', '968', '970', '971', '972', '973', '974', '975', '976', '977', '992',
    '993', '994', '995', '996', '998',
    '1242', '1246', '1264', '1268', '1284', '1340', '1345', '1441', '1473', '1649', '1664',
    '1670', '1671', '1684', '1721', '1758', '1767', '1784', '1787', '1809', '1868', '1869',
    '1876',
})


def _split_calling_code(digits: str) -> Optional[tuple]:
    """Longest-first match of `digits` against the known calling codes."""
    for size in (4, 3, 2, 1):
        code = digits[:size]
        if code in CALLING_CODES and len(digits) > size:
            return code, digits[size:]
    return None


def normalize_phone(value: Optional[str]) -> Optional[str]:
    """Canonicalize a registration phone to E.164, defaulting to India.

    Numbers arrive from the client already in `+<code><national>` form. A bare
    number with no `+` keeps the historical Indian interpretation so existing
    clients and stored values stay valid.
    """
    if value is None or not str(value).strip():
        return None
    raw = str(value).strip()
    digits = re.sub(r'\D', '', raw)

    if raw.startswith('+') or digits.startswith('00'):
        if digits.startswith('00'):
            digits = digits[2:]
        parts = _split_calling_code(digits)
        if not parts:
            raise HTTPException(400, 'Enter a valid mobile number with its country code')
        code, national = parts
        national = national.lstrip('0') or national
        if code == '91':
            return _normalize_indian_national(national)
        # NANP (+1 and its +1XXX territories) is always 10 digits after the code.
        if code.startswith('1'):
            valid = len(code) - 1 + len(national) == 10
        else:
            # E.164 caps a full number at 15 digits; 4 is the shortest subscriber part.
            valid = 4 <= len(national) and len(code) + len(national) <= 15
        if not valid:
            raise HTTPException(400, 'Enter a valid mobile number for the selected country')
        return f'+{code}{national}'

    if digits.startswith('0') and len(digits) == 11:
        digits = digits[1:]
    return _normalize_indian_national(digits)


def _normalize_indian_national(digits: str) -> str:
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    if not re.fullmatch(r'[6-9]\d{9}', digits):
        raise HTTPException(400, 'Enter a valid 10-digit Indian mobile number')
    return f'+91{digits}'


def normalize_registration_profile(role: str, profile: Optional[Dict]) -> Dict:
    """Validate role-specific dates and replace client-supplied age with truth."""
    normalized = {
        str(key): value.strip() if isinstance(value, str) else value
        for key, value in (profile or {}).items()
    }
    raw_dob = normalized.get('dob')
    if role == 'patient' and not raw_dob:
        raise HTTPException(400, 'Date of birth is required for patient registration')
    if raw_dob:
        try:
            dob = date.fromisoformat(str(raw_dob))
        except (TypeError, ValueError):
            raise HTTPException(400, 'Date of birth must be a real date in YYYY-MM-DD format')
        today = local_day.today()
        if dob > today:
            raise HTTPException(400, 'Date of birth cannot be in the future')
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        if age < 0 or age > 120:
            raise HTTPException(400, 'Date of birth must produce an age between 0 and 120')
        normalized['dob'] = dob.isoformat()
        normalized['age'] = age
    else:
        normalized.pop('age', None)
    return normalized

# ── Models ───────────────────────────────────────────────────────────────────
Role = Literal['sponsor', 'cro', 'smo', 'site', 'pi', 'crc', 'patient', 'admin']

class RegisterIn(BaseModel):
    email: PlainEmail
    password: str
    full_name: str
    role: Role
    phone: Optional[str] = None
    organization: Optional[str] = None
    security_question: Optional[str] = None
    security_answer: Optional[str] = None

# Longer ones make the password library fail; a new password is held to 72 bytes (`_require_strong_password`).
PasswordText = Annotated[str, Field(max_length=1024)]


def _text_fits(value, limit: int = 500) -> bool:
    """No text in a sign-up form is longer than an address can be."""
    if isinstance(value, dict):
        return len(value) <= 60 and all(_text_fits(v, limit) for v in value.values())
    if isinstance(value, list):
        return len(value) <= 50 and all(_text_fits(v, limit) for v in value)
    return not isinstance(value, str) or len(value) <= limit


class RegisterStartIn(BaseModel):
    full_name: str
    role: Role
    # Password is optional: in the design flow, OTP is verified BEFORE the password
    # is set. When omitted here, the account is created later via /register/complete.
    password: Optional[PasswordText] = None
    email: Optional[PlainEmail] = None
    phone: Optional[str] = None
    organization: Optional[str] = None
    security_question: Optional[str] = None
    security_answer: Optional[str] = None
    # The design collects three security questions (step 3). Each item: {question, answer}.
    security_questions: Optional[List[Dict]] = None
    profile: Optional[Dict] = None   # extra role-specific fields (designation, dob, gender…)

    invite_token: Optional[str] = None
    # The version of the terms the person accepted on the form.
    terms_version: Optional[str] = Field(default=None, max_length=20)

class RegisterAvailabilityIn(BaseModel):
    email: Optional[PlainEmail] = None
    phone: Optional[str] = None

class RegisterVerifyIn(BaseModel):
    registration_id: str
    email_otp: Optional[str] = None
    phone_otp: Optional[str] = None

class RegisterCompleteIn(BaseModel):
    registration_id: str
    password: PasswordText

class RegisterSecurityQuestionsIn(BaseModel):
    registration_id: str
    security_questions: List[Dict]

class RegisterAskIn(BaseModel):
    registration_id: str

class RegisterResendIn(BaseModel):
    registration_id: str
    channel: Literal['email', 'phone']

class LoginIn(BaseModel):
    # Keep the historical field name for API compatibility, but accept either
    # a registered email address or a mobile number as the login identifier.
    email: str = Field(min_length=1, max_length=254)
    password: PasswordText


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=32, max_length=512)


class LogoutIn(BaseModel):
    refresh_token: Optional[str] = Field(default=None, min_length=32, max_length=512)

class ForgotIn(BaseModel):
    email: Optional[PlainEmail] = None
    phone: Optional[str] = None


class ForgotVerifyIn(BaseModel):
    recovery_id: str = Field(min_length=1)
    otp: str = Field(min_length=6, max_length=6)


class LoginSupportStartIn(BaseModel):
    email: PlainEmail
    subject: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=10, max_length=2000)


class LoginSupportVerifyIn(BaseModel):
    request_id: str = Field(min_length=1, max_length=100)
    otp: str = Field(min_length=6, max_length=6)


class ResetIn(BaseModel):
    email: Optional[PlainEmail] = None
    phone: Optional[str] = None
    recovery_id: Optional[str] = None
    otp: str
    new_password: PasswordText

class PasswordResetLinkIn(BaseModel):
    token: str = Field(min_length=20)
    new_password: str = Field(min_length=8, max_length=1024)

class ProfileUpdateIn(BaseModel):
    full_name: Optional[str] = None
    email: Optional[PlainEmail] = None
    phone: Optional[str] = None
    dob: Optional[str] = None
    gender: Optional[str] = None
    language: Optional[str] = None
    avatar_file_id: Optional[str] = None   # uploaded avatar (file id from POST /api/files); '' clears it

class ChangePasswordIn(BaseModel):
    current_password: PasswordText
    new_password: PasswordText
    sign_out_others: bool = False
    refresh_token: Optional[str] = None   # the caller's own session, which stays signed in

class ChangeContactStartIn(BaseModel):
    field: Literal['email', 'phone']
    value: str
    # Asked for a new email or phone; not to confirm the one the account already has.
    current_password: Optional[PasswordText] = None

class ChangeContactVerifyIn(BaseModel):
    code: str

class TicketIn(BaseModel):
    category: str
    subject: str
    description: Optional[str] = ''

class TicketMessageIn(BaseModel):
    text: str

class EmergencyContactIn(BaseModel):
    name: str = Field(min_length=1)
    phone: str = Field(min_length=6)
    email: Optional[PlainEmail] = None
    instructions: Optional[str] = ''

class TrialIn(BaseModel):
    title: str
    protocol_id: str
    phase: str
    condition: str
    description: Optional[str] = ''
    sponsor_name: Optional[str] = ''
    drug: Optional[str] = ''
    duration: Optional[str] = ''
    target_enrollment: Optional[int] = None
    recruitment_status: Optional[str] = 'recruiting'
    ctri_number: Optional[str] = ''
    indications: List[str] = Field(default_factory=list)
    risks: List[str] = Field(default_factory=list)
    side_effects: List[str] = Field(default_factory=list)
    emergency_contact: Optional[EmergencyContactIn] = None
    total_visits: Optional[int] = Field(default=None, ge=0)
    status: Optional[Literal['active', 'completed', 'terminated']] = 'active'
    allow_duplicate: bool = False     # the person was told the organization already has this protocol ID

class TrialPatchIn(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1)
    phase: Optional[str] = None
    condition: Optional[str] = None
    description: Optional[str] = None
    drug: Optional[str] = None
    duration: Optional[str] = None
    target_enrollment: Optional[int] = Field(default=None, ge=0)
    recruitment_status: Optional[str] = None
    ctri_number: Optional[str] = None
    indications: Optional[List[str]] = None
    risks: Optional[List[str]] = None
    side_effects: Optional[List[str]] = None
    emergency_contact: Optional[EmergencyContactIn] = None
    total_visits: Optional[int] = Field(default=None, ge=0)
    status: Optional[Literal['active', 'completed', 'terminated']] = None

class SponsorTrialSiteIn(BaseModel):
    """A sponsor-owned site assignment for one trial.

    The site record is persistent and may be reused across trials. Professional
    contact details are intentionally limited to the PI/site team; patient PII
    is never accepted or returned by this contract.
    """
    name: str = Field(min_length=1)
    address: Optional[str] = ''
    city: Optional[str] = ''
    state: Optional[str] = ''
    hospital_type: Optional[Literal['Private', 'Government']] = 'Private'
    department: Optional[str] = ''
    pi_name: str = Field(min_length=1)
    pi_email: PlainEmail
    pi_phone: Optional[str] = ''
    target_enrollment: Optional[int] = Field(default=None, ge=0)
    access_type: Literal['full', 'restricted', 'view_only'] = 'full'

class VisitIn(BaseModel):
    trial_id: str
    visit_number: int
    name: str
    day_offset: Optional[int] = None
    day_end: Optional[int] = None
    # Set only when day_offset is a 30-day/365-day approximation of a
    # protocol Month/Year label. Lets per-patient scheduling redo the math
    # with the patient's real baseline date instead of the approximation.
    calendar_offset_value: Optional[float] = None
    calendar_offset_unit: Optional[Literal['month', 'year']] = None
    window_days: Optional[int] = Field(default=None, ge=0)
    # Keep protocol timing semantics instead of flattening every visit to a
    # symmetric, whole-day baseline offset.
    hour_offset: Optional[float] = None
    hour_offset_basis: Optional[Literal['absolute', 'within_day']] = None
    hour_end: Optional[float] = None
    window_before: Optional[int] = Field(default=None, ge=0)
    window_after: Optional[int] = Field(default=None, ge=0)
    arm_label: Optional[str] = ''
    arm: Optional[str] = None
    source_day_label: Optional[str] = ''
    anchor_study_day: Optional[Literal[0, 1]] = None
    includes_day_zero: Optional[bool] = None
    relative_to: Optional[str] = None
    relative_offset_days: Optional[int] = None
    period: Optional[str] = None
    # Which independent Schedule of Assessments (substudy) this visit belongs
    # to, for a protocol that prints more than one (see extract-schedule's
    # schedule_variants). Blank/None for every ordinary, single-schedule
    # trial — matches everyone, exactly like a blank arm_label.
    substudy_label: Optional[str] = None
    activities: List[str] = []
    procedures: List[Dict] = Field(default_factory=list)
    operational_constraints: List[str] = Field(default_factory=list)
    visit_type: Optional[str] = ''
    location: Optional[str] = ''
    checklist: List[str] = []   # "before you come in" patient-prep steps
    clinical_tasks: List[str] = []
    admin_tasks: List[str] = []
    comments: Optional[str] = ''
    extraction_warning: bool = False
    review_status: Literal['pending', 'ok'] = 'ok'
    extracted_from_protocol: bool = False
    field_evidence: List[Dict] = Field(default_factory=list)

class VisitUpdate(BaseModel):
    """Partial edit of an existing visit TEMPLATE (Task 4.1 edit mode). Only the
    fields present are applied; trial_id is immutable here. `visit_number` is
    editable so the editor can keep template order unique after a row is
    deleted/reordered (Finding 1); a change re-points the seq of eligible
    future instances."""
    name: Optional[str] = None
    visit_number: Optional[int] = None
    day_offset: Optional[int] = None
    day_end: Optional[int] = None
    calendar_offset_value: Optional[float] = None
    calendar_offset_unit: Optional[Literal['month', 'year']] = None
    window_days: Optional[int] = Field(default=None, ge=0)
    hour_offset: Optional[float] = None
    hour_offset_basis: Optional[Literal['absolute', 'within_day']] = None
    hour_end: Optional[float] = None
    window_before: Optional[int] = Field(default=None, ge=0)
    window_after: Optional[int] = Field(default=None, ge=0)
    arm_label: Optional[str] = None
    arm: Optional[str] = None
    source_day_label: Optional[str] = None
    anchor_study_day: Optional[Literal[0, 1]] = None
    includes_day_zero: Optional[bool] = None
    relative_to: Optional[str] = None
    relative_offset_days: Optional[int] = None
    period: Optional[str] = None
    substudy_label: Optional[str] = None
    activities: Optional[List[str]] = None
    procedures: Optional[List[Dict]] = None
    operational_constraints: Optional[List[str]] = None
    visit_type: Optional[str] = None
    location: Optional[str] = None
    checklist: Optional[List[str]] = None
    clinical_tasks: Optional[List[str]] = None
    admin_tasks: Optional[List[str]] = None
    comments: Optional[str] = None
    extraction_warning: Optional[bool] = None
    review_status: Optional[Literal['pending', 'ok']] = None
    extracted_from_protocol: Optional[bool] = None
    field_evidence: Optional[List[Dict]] = None

class PatientIn(BaseModel):
    full_name: str
    email: Optional[PlainEmail] = None
    phone: Optional[str] = ''
    trial_id: str
    pi_id: Optional[str] = None
    crc_id: Optional[str] = None
    enrolled_date: Optional[str] = None
    subject_id: Optional[str] = None
    dob: Optional[str] = None
    gender: Optional[str] = None
    language: Optional[str] = None
    avatar_initials: Optional[str] = None
    baseline_date: Optional[str] = None   # anchors visit-instance scheduling
    population_label: Optional[str] = None
    anchor_dates: dict[str, str] = Field(default_factory=dict)
    # PT-01: per anchor code, whether the entered date is PLANNED or ACTUAL.
    # Omitted codes keep the previous meaning (actual).
    anchor_date_sources: dict[str, Literal['PLANNED', 'ACTUAL']] = Field(default_factory=dict)
    schedule_definition_id: Optional[str] = None
    schedule_version_id: Optional[str] = None
    # Which substudy (independent Schedule of Assessments) this patient is
    # enrolled under, for a trial with more than one — see
    # GET /trials/{trial_id}/substudies. None for every ordinary trial;
    # materialize_visit_instances then materializes every template, exactly
    # as it always has.
    substudy_label: Optional[str] = None
    # Which arm/treatment-sequence (see GET /trials/{trial_id}/arms) this
    # patient is enrolled under, for a trial whose visit templates are
    # arm-tagged. None for every ordinary, single-arm/shared trial;
    # materialize_visit_instances then materializes every arm-untagged
    # template, exactly as it always has.
    arm_label: Optional[str] = None
    # Which cohort this patient is enrolled under, when the approved canonical
    # schedule defines cohorts. None for a trial that does not.
    cohort_label: Optional[str] = None
    # Every other protocol grouping the approved schedule defines - PART,
    # SEQUENCE, SUBSTUDY, POPULATION or a term the protocol invented - keyed by
    # dimension name (doc 8 s35). Only the dimensions THIS protocol defines are
    # ever sent, because a form that asks every trial for a cohort teaches sites
    # to type something into a field that does not apply to their study.
    dimension_values: Optional[dict[str, list[str]]] = None


class UctsmTrialLinkIn(BaseModel):
    canonical_trial_id: str
    schedule_definition_id: str
    external_schedule_definition_id: Optional[str] = None


class PatientInvitationIn(PatientIn):
    # Staff-created patient invitations are phone-first. Direct legacy patient
    # enrollment keeps its existing contract, while this flow requires phone.
    phone: str = Field(min_length=1)
    # The patient's record on the trial's protocol brief ({record}) and the brief version the
    # screen enrolled on; their dates come from the brief's checked template (brief_routes.py).
    brief: Optional[Dict[str, Any]] = None
    brief_version: Optional[int] = None

def patient_initials(value: Optional[str], full_name: str) -> str:
    """Normalize staff-entered initials, falling back to the first two name parts."""
    supplied = ''.join(
        character for character in str(value or '').upper()
        if character.isalpha()
    )[:4]
    if supplied:
        return supplied
    return ''.join(
        word[0].upper() for word in str(full_name or '').split()[:2]
        if word
    ) or 'P'

class SchedulePreviewIn(BaseModel):
    baseline_date: str
    population_label: Optional[str] = None
    arm_label: Optional[str] = ''
    substudy_label: Optional[str] = ''
    cohort_label: Optional[str] = None
    dimension_values: dict[str, list[str]] = Field(default_factory=dict)
    anchor_dates: dict[str, date] = Field(default_factory=dict)
    anchor_date_sources: dict[str, Literal['PLANNED', 'ACTUAL']] = Field(default_factory=dict)
    schedule_definition_id: Optional[uuid.UUID] = None
    schedule_version_id: Optional[uuid.UUID] = None

class MessageIn(BaseModel):
    conversation_id: str
    content: str

class ChatAttachmentIn(BaseModel):
    file_id: str
    name: str
    size: int
    content_type: Optional[str] = None
    duration: Optional[int] = None   # seconds, voice notes only

class ChatMessageIn(BaseModel):
    content: str = Field(default='', max_length=5000)
    type: Literal['text', 'image', 'document', 'voice'] = 'text'
    attachment: Optional[ChatAttachmentIn] = None
    client_id: Optional[str] = Field(default=None, max_length=80, pattern=r'^[A-Za-z0-9_-]+$')

class ConversationIn(BaseModel):
    participant_ids: List[str] = Field(max_length=100)
    title: Optional[str] = None
    is_group: bool = False
    description: Optional[str] = None
    trial_id: Optional[str] = None
    # The staff member has read that patients in one group see each other's names and messages.
    patients_ok: bool = False

class MessagePatientsIn(BaseModel):
    """One text to many patients, each in their own private chat: all patients of a trial, or the ones picked."""
    trial_id: Optional[str] = None
    patient_user_ids: Optional[List[str]] = Field(default=None, min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=5000)
    client_id: str = Field(max_length=80, pattern=r'^[A-Za-z0-9_-]+$')

class ConversationSettingsIn(BaseModel):
    auto_delete_days: Optional[int] = Field(default=None, ge=0, le=365)
    title: Optional[str] = Field(default=None, min_length=1, max_length=80)
    description: Optional[str] = Field(default=None, max_length=280)

class ConversationMembersIn(BaseModel):
    user_ids: List[str] = Field(min_length=1)
    patients_ok: bool = False

class ConversationReportIn(BaseModel):
    reason: Optional[str] = None

class TeamMemberPatchIn(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    designation: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=32)
    role: Optional[str] = None

# ── Helpers ──────────────────────────────────────────────────────────────────
def make_token(sub: str, role: str, kind: str = 'access', session: Optional[str] = None):
    """``session``: the refresh-token family this token was handed out with; signing out ends both."""
    secret = JWT_SECRET if kind == 'access' else JWT_REFRESH_SECRET
    delta = timedelta(minutes=ACCESS_MIN) if kind == 'access' else timedelta(days=REFRESH_DAYS)
    return jwt.encode({'sub': sub, 'role': role, 'kind': kind, **({'sid': session} if session else {}),
                       'iat': now(), 'exp': now() + delta}, secret, ALGO)


def _refresh_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


async def issue_refresh_token(
    user_id: str,
    role: str,
    *,
    family_id: Optional[str] = None,
) -> tuple[str, dict]:
    """Issue a one-time opaque refresh token and persist only its SHA-256 hash."""
    raw = secrets.token_urlsafe(48)
    issued_at = now()
    doc = {
        'id': str(uuid.uuid4()),
        'token_hash': _refresh_token_hash(raw),
        'family_id': family_id or str(uuid.uuid4()),
        'user_id': user_id,
        'role': role,
        'status': 'active',
        'created_at': issued_at,
        'expires_at': issued_at + timedelta(days=REFRESH_DAYS),
    }
    await db.refresh_tokens.insert_one(doc)
    return raw, doc


async def revoke_refresh_family(token_doc: dict, reason: str, *, reuse=False):
    revoked_at = now()
    await db.refresh_tokens.update_many(
        {'family_id': token_doc['family_id'], 'status': {'$ne': 'revoked'}},
        {'$set': {'status': 'revoked', 'revoked_at': revoked_at,
                  'revoke_reason': reason}},
    )
    # The access tokens of this session stop working now, not when they expire (ACCESS_MIN).
    await db.users.update_one({'id': token_doc.get('user_id')}, {'$push': {
        'ended_sessions': {'$each': [token_doc['family_id']], '$slice': -50}}})
    user = await db.users.find_one({'id': token_doc.get('user_id')}, {'_id': 0})
    action = 'auth.refresh_reuse_detected' if reuse else 'auth.session_revoked'
    await write_audit(
        user, action,
        ('Refresh-token reuse detected; revoked the entire session family'
         if reuse else f'Revoked refresh-token family: {reason}'),
        status='failure' if reuse else 'success',
        family_id=token_doc.get('family_id'),
    )

# Kept on the server: a user is never sent out with these.
USER_SECRETS = ('hashed_password', 'security_answer_hash', 'security_questions', 'reset_otp',
                'reset_otp_hash', 'reset_recovery_id', 'ended_sessions')
PUBLIC_USER = {'_id': 0, **{key: 0 for key in USER_SECRETS}}


# Tells the app that this 403 is about the whole account, so it signs the person out and says why.
ACCOUNT_CLOSED = {'X-Account-Closed': '1'}
# People who left or were stopped: they cannot sign in and are not offered as colleagues.
NOT_WORKING = ['Suspended', 'Deactivated', 'Removed', 'Inactive', 'suspended', 'deactivated', 'removed', 'inactive']


def _account_closed(user: Optional[dict]) -> bool:
    """Stopped, removed, or working for an organization the platform admin suspended."""
    return (user or {}).get('status') in NOT_WORKING or bool((user or {}).get('org_suspended'))


def _closed_message(user: dict) -> str:
    if user.get('org_suspended'):
        return "Your organization's access is suspended. Contact support."
    if _can_be_invited_back(user):
        return 'You were removed from your organization. Ask its administrator to invite you again.'
    return 'Your account has been suspended. Contact support.'


def _can_be_invited_back(user: Optional[dict]) -> bool:
    """Removed from their organization, not stopped by the platform admin."""
    if (user or {}).get('status') not in NOT_WORKING or user.get('suspended_by_admin'):
        return False
    return user['status'].lower() != 'suspended' or bool(user.get('removed_from_team_at'))


async def _end_sessions(user_id: str, reason: str) -> None:
    """Sign the account out everywhere."""
    at = now()
    await db.users.update_one({'id': user_id}, {'$set': {'force_logout_at': at, 'is_online': False}})
    await db.refresh_tokens.update_many(
        {'user_id': user_id, 'status': 'active'},
        {'$set': {'status': 'revoked', 'revoked_at': at, 'revoke_reason': reason}})
    await db.push_tokens.delete_many({'user_id': user_id})


async def _close_membership(user_id: str, actor: dict, status: str = 'Deactivated') -> None:
    """End a person's access to their organization. The account and its history stay on record.

    Staff invitations they sent are cancelled too; invitations to patients stay, they belong to the trial.
    """
    at = now()
    await db.users.update_one({'id': user_id}, {'$set': {
        'status': status, 'org_admin': False, 'deactivated_at': at, 'deactivated_by': actor['id']}})
    await _end_sessions(user_id, 'removed from the organization')
    await db.invitations.update_many(
        {'invited_by': user_id, 'status': 'pending', 'role': {'$ne': 'patient'}},
        {'$set': {'status': 'cancelled', 'cancelled_at': at}})


async def current_user(token: Optional[str] = Depends(oauth2)):
    if not token:
        raise HTTPException(401, 'Not authenticated')
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[ALGO])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, 'Token expired')
    except jwt.PyJWTError:
        raise HTTPException(401, 'Invalid token')
    user = await db.users.find_one({'id': payload['sub']},
                                   {key: 0 for key in PUBLIC_USER if key != 'ended_sessions'})
    if not user:
        raise HTTPException(401, 'User not found')
    if payload.get('sid') and payload['sid'] in (user.pop('ended_sessions', None) or []):
        raise HTTPException(401, 'Session is no longer active')
    user.pop('ended_sessions', None)
    if _demo_account_on_render(user):
        raise HTTPException(401, 'Session is no longer active')
    # Suspended or removed accounts are dead sessions (Task 6.1).
    if _account_closed(user):
        raise HTTPException(403, _closed_message(user), headers=ACCOUNT_CLOSED)
    # Admin force-logout: any token issued BEFORE force_logout_at is invalid.
    # Tokens without an iat claim (pre-6.1) are treated as old → fail-closed.
    flo = user.get('force_logout_at')
    if flo:
        iat = payload.get('iat')
        issued = datetime.fromtimestamp(iat, tz=timezone.utc) if iat else None
        if issued is None or issued < flo:
            raise HTTPException(401, 'Session terminated — please sign in again')
    local_day.fallback(user.get('timezone'))
    return user


async def optional_current_user(token: Optional[str] = Depends(oauth2)):
    """Return the signed-in user when supplied, while allowing public lookups."""
    if not token:
        return None
    return await current_user(token)

def require_roles(*allowed):
    async def dep(user=Depends(current_user)):
        if user['role'] not in allowed:
            raise HTTPException(403, 'Insufficient role')
        return user
    return dep

def serialize(d):
    if not d: return d
    d.pop('_id', None)
    for key in USER_SECRETS:
        d.pop(key, None)
    return d

async def _read_upload_capped(file, max_bytes: int, too_large: str = 'File is too large') -> bytes:
    """Read an UploadFile in 1 MB chunks, aborting with 413 the moment the total
    exceeds max_bytes — so an oversized (or maliciously unbounded) request body
    never fully materializes in memory. Returns the bytes when within the cap."""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(413, too_large)
        chunks.append(chunk)
    return b''.join(chunks)

# ── Audit trail ──────────────────────────────────────────────────────────────
async def write_audit(user, action, detail, status='success', **ctx):
    """Write a standard audit row for any mutation.

    `user` is the acting user document (or None for anonymous/public actions,
    e.g. a public invitation accept). `action` is dotted `category.verb`
    (e.g. 'visit.patch'); the category is derived from it unless overridden
    via ctx. Extra keyword context (target_id, changes, …) is stored verbatim.
    `before` holds the old values of `changes`; `diff`/`title` say it in words (audit_trail.py);
    `once='day'` keeps one row per person, action and target a day (opening a record).
    Returns the audit row id.
    """
    user = user or {}
    came_from = audit_trail.client_info()
    once = ctx.pop('once', None)
    doc = {
        'id': str(uuid.uuid4()),
        'user_id': user.get('id'),
        'user_name': user.get('full_name', ''),
        'role': user.get('role', ''),
        'org': user.get('organization', ''),
        'action': action,
        'category': ctx.pop('category', action.split('.', 1)[0]),
        'detail': detail,
        'ip': ctx.pop('ip', '') or came_from.get('ip', ''),
        'device': ctx.pop('device', '') or came_from.get('device', ''),
        'status': status,
        'created_at': now(),
        **ctx,
    }
    if once:
        doc['_id'] = f"once:{user.get('id')}:{action}:{ctx.get('target_id')}:{now().date().isoformat()}"
    try:
        await db.audit_logs.insert_one(doc)
    except DuplicateKeyError:
        if not once:
            raise
    return doc['id']


async def _audit_failed_login(user: Optional[dict], detail: str) -> None:
    """A wrong password for an account that exists; the refusal is sent whether or not this row is saved."""
    if user and not _demo_account_on_render(user):
        try:
            await write_audit(user, 'auth.login_failed', detail, status='failure', category='login')
        except Exception:
            logging.exception('Audit row for a failed sign-in was not saved')

# ── Organizations ────────────────────────────────────────────────────────────
ORG_TYPES = ('sponsor', 'cro', 'smo', 'site')

def org_type_for_role(role: str) -> str:
    """sponsor/cro/smo/site users belong to that org type; pi/crc (and anyone
    else) work at a site."""
    return role if role in ORG_TYPES else 'site'

def organization_name_key(name: Optional[str]) -> str:
    """The same for one name typed two ways: spaces, capitals, hidden characters, a full stop at the end."""
    shown = ''.join(ch for ch in unicodedata.normalize('NFKC', name or '') if unicodedata.category(ch) not in ('Cf', 'Cc') or ch.isspace())
    return ' '.join(shown.split()).strip(' .,;:-_').casefold()


async def find_organization_by_name(name: Optional[str]) -> Optional[dict]:
    key = organization_name_key(name)
    if not key:
        return None
    organization = await db.organizations.find_one(
        {'name_key': key}, {'_id': 0})
    if organization:
        return organization
    normalized = ' '.join((name or '').strip().split())
    return await db.organizations.find_one(
        {'name': {'$regex': f'^{re.escape(normalized)}$', '$options': 'i'}},
        {'_id': 0},
    )


async def find_existing_organization(
    name: Optional[str] = None,
    google_place_id: Optional[str] = None,
) -> Optional[dict]:
    """Match a real-world place identifier first, then the normalized name.

    Place IDs protect against duplicate registrations when Google's canonical
    hospital name differs from the name already stored on MTB. Older records
    without a Place ID continue to use the existing exact normalized-name rule.
    """
    place_id = str(google_place_id or '').strip()
    if place_id and google_places.PLACE_ID_RE.fullmatch(place_id):
        organization = await db.organizations.find_one(
            {'google_place_id': place_id}, {'_id': 0})
        if organization:
            return organization
    return await find_organization_by_name(name)


async def _follow_merge(organization: Optional[dict]) -> Optional[dict]:
    """An organization merged into another one stands for that one."""
    for _ in range(10):
        if not organization or organization.get('status') != 'merged':
            break
        organization = await db.organizations.find_one({'id': organization.get('merged_into')}, {'_id': 0})
    return organization


async def _invitation_organization(invitation: dict) -> Optional[dict]:
    """The organization an invitation is for, also after it was renamed or merged."""
    found = await db.organizations.find_one({'id': invitation['org_id']}, {'_id': 0}) if invitation.get('org_id') else None
    return await _follow_merge(found or await find_organization_by_name(invitation.get('org')))


async def carry_organization_name(source: dict, new_name: str, target_id: Optional[str] = None) -> Tuple[int, int]:
    """A renamed (or merged) organization keeps its people, trials, shares and open invitations, which carry its name.
    Returns how many users and trials moved."""
    old = source['name']
    users = await db.users.update_many({'organization': old}, {'$set': {'organization': new_name}})
    trials = await db.trials.update_many(trial_access.sponsored_by(old), {'$set': {'sponsor_name': new_name}})
    await db.trial_shares.update_many({'organization': old}, {'$set': {'organization': new_name}})
    await db.pending_registrations.update_many(
        {'organization': old, 'creates_organization': {'$ne': True}}, {'$set': {'organization': new_name}})
    await db.invitations.update_many({'inviter_organization': old}, {'$set': {'inviter_organization': new_name}})
    await db.invitations.update_many({'$or': [{'org': old}, {'org_id': source['id']}]},
                                     {'$set': {'org': new_name, 'org_id': target_id or source['id']}})
    return users.modified_count, trials.modified_count


async def ensure_organization(
    name: Optional[str],
    org_type: str = 'site',
    actor=None,
    details: Optional[Dict] = None,
):
    """Upsert an organization record the first time its name is seen
    and return ``(organization, created)``."""
    name = ' '.join((name or '').strip().split())
    if not name:
        return None, False
    details = details or {}
    google_place_id = str(
        details.get('googlePlaceId') or details.get('google_place_id') or '').strip()
    existing = await find_existing_organization(name, google_place_id)
    if existing:
        return existing, False
    organization = {
        'id': str(uuid.uuid4()), 'name': name,
        'name_key': organization_name_key(name),
        'type': org_type if org_type in ORG_TYPES else 'site',
        'address': (details.get('orgAddress') or details.get('address') or '').strip(),
        'hospital_type': (
            details.get('hospitalType') or details.get('hospital_type') or '').strip(),
        'contact': (details.get('phone') or '').strip(),
        'email': (details.get('email') or '').strip().lower(),
        'website': (details.get('website') or '').strip(),
        'status': 'active', 'created_at': now(),
    }
    if google_places.PLACE_ID_RE.fullmatch(google_place_id):
        organization['google_place_id'] = google_place_id
        organization['address_source'] = 'google_places'
    try:
        await db.organizations.insert_one(organization)
        created = True
    except DuplicateKeyError:
        organization = await find_existing_organization(name, google_place_id)
        created = False
    if created:
        await write_audit(actor, 'organization.create',
                          f'Organization "{name}" auto-created at registration',
                          target_id=organization['id'])
    return serialize({**organization}), created

async def organization_for_admin(name: Optional[str], role: str, admin: dict) -> Tuple[Optional[dict], bool]:
    """The organization the platform admin adds or invites a person to, made now when it is new, so nobody else can
    sign up under its name. Also: whether that person becomes its administrator, because it has none yet."""
    name = ' '.join((name or '').split())
    if role in ('patient', 'admin') and not name:
        return None, False
    if not name:
        raise HTTPException(400, 'Enter the organization this person belongs to')
    organization = await _follow_merge(await find_organization_by_name(name))
    if organization and organization.get('status') == 'suspended':
        raise HTTPException(400, f'{organization["name"]} is suspended. Activate it first.')
    if not organization:
        if role in ('patient', 'admin'):
            return None, False
        organization, _ = await ensure_organization(name, org_type_for_role(role), actor=admin)
    elif role not in ('patient', 'admin') and role != organization.get('type') and \
            role not in ORG_TEAM_ROLES.get(organization.get('type') or '', set()):
        raise HTTPException(400, f'{role} does not fit {organization["name"]}, which is registered as a '
                                 f'{organization.get("type")} organization')
    first = role not in ('patient', 'admin') and not await db.users.find_one(
        {'organization': organization['name'], 'org_admin': True, 'status': {'$nin': NOT_WORKING}}, {'_id': 1})
    return organization, first


# ── Auth ─────────────────────────────────────────────────────────────────────
@api.post('/auth/register')
async def register(body: RegisterIn):
    """An account with no code sent: only for the tests and the local demo scripts."""
    if ON_RENDER or os.environ.get('LEGACY_REGISTER') != '1':
        raise HTTPException(404, 'Use verified registration to create an account')
    if body.role == 'admin':
        raise HTTPException(403, 'This role cannot self-register')
    email = normalize_email(body.email)
    phone = normalize_phone(body.phone)
    if await db.users.find_one({'email': email}):
        raise HTTPException(400, 'Email already registered')
    if phone and await db.users.find_one({'phone': phone}):
        raise HTTPException(400, 'Phone number already registered')
    uid = str(uuid.uuid4())
    doc = {
        'id': uid,
        'email': email,
        'full_name': body.full_name.strip(),
        'role': body.role,
        'phone': phone or '',
        'organization': (body.organization or '').strip(),
        'hashed_password': pwd_ctx.hash(body.password),
        'security_question': body.security_question or '',
        'security_answer_hash': pwd_ctx.hash(body.security_answer.lower()) if body.security_answer else '',
        'avatar_initials': ''.join([w[0].upper() for w in body.full_name.split()[:2]]) or 'U',
        'created_at': now(),
        'is_online': False,
    }
    await db.users.insert_one(doc)
    organization, created = await ensure_organization(
        body.organization, org_type_for_role(body.role), actor=doc)
    if organization:
        doc['org_admin'] = bool(created and body.role != 'patient')
        # Remote Audit module (Phase 1): a real organization_id, resolved once
        # here rather than re-derived by name-matching on every request (the
        # existing pattern current_uctsm_user() already does ad hoc). Additive
        # only — nothing that reads `organization` (the name string) changes.
        doc['organization_id'] = organization['id']
        await db.users.update_one(
            {'id': uid},
            {'$set': {'org_admin': doc['org_admin'], 'organization_id': doc['organization_id']}})
    refresh, session = await issue_refresh_token(uid, body.role)
    access = make_token(uid, body.role, 'access', session['family_id'])
    return {'access_token': access, 'refresh_token': refresh, 'user': serialize({**doc})}

LOGIN_TRIES = 10             # wrong passwords from one place, then a wait
LOGIN_TRIES_EVERYWHERE = 50  # ... and from everywhere together, so changing networks does not help
LOGIN_WAIT_SEC = 15 * 60


def _login_key(identifier: str) -> str:
    """One count for one email or phone, however it was typed."""
    if '@' not in identifier:
        try:
            identifier = normalize_phone(identifier) or identifier
        except HTTPException:
            pass
    return 'login:' + hashlib.sha256(identifier.strip().lower().encode()).hexdigest()[:32]


async def _take_login_try(identifier: str, request: Request) -> None:
    """Count this try before the password is looked at. The answer is the same whether or not the account exists."""
    key = _login_key(identifier)
    for throttle_id, limit in ((f'{key}:{_client_key(request)}', LOGIN_TRIES), (key, LOGIN_TRIES_EVERYWHERE)):
        n = now()
        await db.otp_throttle.delete_one({'_id': throttle_id, 'expires_at': {'$lte': n}})
        for _ in range(limit):
            try:
                await db.otp_throttle.update_one(
                    {'_id': throttle_id, 'count': {'$lt': limit}},
                    {'$inc': {'count': 1}, '$set': {'expires_at': n + timedelta(seconds=LOGIN_WAIT_SEC)}}, upsert=True)
                break
            except DuplicateKeyError:
                row = await db.otp_throttle.find_one({'_id': throttle_id}) or {}
                if row.get('count', 0) < limit:
                    continue   # not full: another sign-in made or cleared the row at this same moment
                left = max(1, int((row.get('expires_at', n) - n).total_seconds()))
                raise HTTPException(
                    429, f'Too many wrong passwords. Try again in {left // 60 + 1} minute(s), or tap Forgot password.',
                    headers={'Retry-After': str(left)})
        else:
            raise HTTPException(429, 'Too many sign-ins at once. Try again.', headers={'Retry-After': '1'})


async def _clear_login_tries(*identifiers: Optional[str]) -> None:
    for identifier in filter(None, identifiers):
        await db.otp_throttle.delete_many({'_id': {'$regex': f'^{_login_key(identifier)}'}})


@api.post('/auth/login')
async def login(body: LoginIn, request: Request):
    identifier = body.email.strip()
    await _take_login_try(identifier, request)
    if '@' in identifier:
        user = await db.users.find_one({'email': identifier.lower()})
    else:
        try:
            phone = normalize_phone(identifier)
        except HTTPException:
            phone = None
        user = await db.users.find_one({'phone': phone}) if phone else None
    if not user or _demo_account_on_render(user) or not pwd_ctx.verify(body.password, user['hashed_password']):
        await _audit_failed_login(user, 'Wrong password')
        raise HTTPException(401, 'Invalid credentials')
    if _account_closed(user):
        raise HTTPException(403, _closed_message(user), headers=ACCOUNT_CLOSED)
    if user.get('must_reset_password'):
        raise HTTPException(403, 'Set a new password to sign in. Use the link we emailed you, or tap Forgot password.')
    await _clear_login_tries(identifier)
    refresh, refresh_doc = await issue_refresh_token(user['id'], user['role'])
    access = make_token(user['id'], user['role'], 'access', refresh_doc['family_id'])
    await write_audit(
        user, 'auth.login', 'Signed in successfully',
        family_id=refresh_doc['family_id'])
    return {
        'access_token': access,
        'refresh_token': refresh,
        'expires_in': ACCESS_MIN * 60,
        'user': serialize({**user}),
    }

@api.post('/auth/refresh')
async def refresh_token(body: RefreshIn):
    token_hash = _refresh_token_hash(body.refresh_token)
    token_doc = await db.refresh_tokens.find_one({'token_hash': token_hash})
    if not token_doc:
        raise HTTPException(401, 'Invalid refresh token')
    if token_doc.get('status') != 'active':
        if token_doc.get('status') == 'consumed':
            await revoke_refresh_family(token_doc, 'refresh token reused', reuse=True)
        raise HTTPException(401, 'Refresh token is no longer valid')
    if token_doc.get('expires_at') and token_doc['expires_at'] <= now():
        await db.refresh_tokens.update_one(
            {'id': token_doc['id']}, {'$set': {'status': 'expired'}})
        raise HTTPException(401, 'Refresh token expired')

    consumed_at = now()
    consumed = await db.refresh_tokens.find_one_and_update(
        {
            'id': token_doc['id'],
            'status': 'active',
            'expires_at': {'$gt': consumed_at},
        },
        {'$set': {'status': 'consumed', 'consumed_at': consumed_at}},
        return_document=ReturnDocument.AFTER,
    )
    if not consumed:
        latest = await db.refresh_tokens.find_one({'id': token_doc['id']})
        if latest and latest.get('status') == 'consumed':
            await revoke_refresh_family(latest, 'refresh token reused', reuse=True)
        raise HTTPException(401, 'Refresh token is no longer valid')

    user = await db.users.find_one({'id': consumed['user_id']}, {'_id': 0})
    if not user or _demo_account_on_render(user) or _account_closed(user):
        await revoke_refresh_family(consumed, 'user unavailable or suspended')
        raise HTTPException(401, 'Session is no longer active')
    force_logout_at = user.get('force_logout_at')
    if force_logout_at and consumed.get('created_at') < force_logout_at:
        await revoke_refresh_family(consumed, 'administrative force logout')
        raise HTTPException(401, 'Session was terminated')

    rotated, replacement = await issue_refresh_token(
        user['id'], user['role'],
        family_id=consumed['family_id'],
    )
    await db.refresh_tokens.update_one(
        {'id': consumed['id']},
        {'$set': {'replaced_by_id': replacement['id']}},
    )
    return {
        'access_token': make_token(user['id'], user['role'], 'access', consumed['family_id']),
        'refresh_token': rotated,
        'expires_in': ACCESS_MIN * 60,
    }


@api.post('/auth/logout')
async def logout(body: LogoutIn):
    if body.refresh_token:
        token_doc = await db.refresh_tokens.find_one(
            {'token_hash': _refresh_token_hash(body.refresh_token)})
        if token_doc:
            await revoke_refresh_family(token_doc, 'user logout')
    return {'ok': True}

@api.get('/auth/me')
async def me(user=Depends(current_user)):
    return user


@api.get('/master-data/options')
async def master_data_options(
    fieldType: Literal['department', 'designation'] = Query(...),
    user=Depends(optional_current_user),
):
    """Published values plus pending/rejected values private to the caller."""
    global_rows = await db.master_data_values.find(
        {'fieldType': fieldType}, {'_id': 0, 'value': 1},
    ).sort('added_at', 1).to_list(5000)
    global_rows = sorted(master_data.without_duplicates(global_rows), key=lambda row: str(row.get('value') or ''))
    private_rows = []
    if user:
        private_rows = await db.master_data_submissions.find({
            'fieldType': fieldType,
            'submittedById': user['id'],
            'status': {'$in': ['pending', 'rejected']},
        }, {
            '_id': 0, 'id': 1, 'value': 1, 'status': 1, 'rejectReason': 1,
        }).sort('dateSubmitted', -1).to_list(100)
    return {
        'values': [row['value'] for row in global_rows if row.get('value')],
        'private_values': private_rows,
    }

@api.patch('/auth/me')
async def update_me(body: ProfileUpdateIn, user=Depends(current_user)):
    """Update the signed-in user's profile. Name is top-level; dob/gender/language
    ride in the `profile` sub-document. A new phone or email is refused here: it is
    saved only by /auth/change-contact/verify, after its OTP. Sending the value the
    account already has is allowed and changes nothing."""
    if body.phone is not None and normalize_phone(body.phone) != normalize_phone(user.get('phone')):
        raise HTTPException(400, 'Verify the new phone number with an OTP to change it.')
    if body.email is not None and normalize_email(body.email) != normalize_email(user.get('email')):
        raise HTTPException(400, 'Verify the new email with an OTP to change it.')
    updates: Dict = {}
    if body.full_name is not None and body.full_name.strip():
        name = body.full_name.strip()
        updates['full_name'] = name
        updates['avatar_initials'] = ''.join([w[0].upper() for w in name.split()[:2]]) or 'U'
    # profile sub-fields
    normalized_dob = None
    if body.dob is not None:
        normalized_profile = normalize_registration_profile(
            user.get('role') or '', {'dob': body.dob})
        normalized_dob = normalized_profile.get('dob')
        if 'age' in normalized_profile:
            updates['profile.age'] = normalized_profile['age']
    for key, val in (('dob', normalized_dob), ('gender', body.gender), ('language', body.language)):
        if val is not None:
            updates[f'profile.{key}'] = val
    if body.avatar_file_id is not None:
        updates['avatar_file_id'] = body.avatar_file_id.strip() or None
    if updates:
        await db.users.update_one({'id': user['id']}, {'$set': updates})
    fresh = await db.users.find_one({'id': user['id']}, PUBLIC_USER)
    was, new = ({'Name': u.get('full_name'), 'Photo': u.get('avatar_file_id'),
                 **{label: (u.get('profile') or {}).get(key) for label, key in
                    (('Date of birth', 'dob'), ('Gender', 'gender'), ('Language', 'language'))}} for u in (user, fresh))
    diff = [{'what': k} if k == 'Photo' else {'what': k, 'from': str(was[k] or ''), 'to': str(new[k] or '')}
            for k in new if (was[k] or '') != (new[k] or '')]
    if diff:
        # A patient's own details are for their care team only.
        private = {'private': True} if user.get('role') == 'patient' else {}
        await write_audit(user, 'account.profile_update', 'Updated their profile', target_id=user['id'],
                          diff=[{**d, **private} for d in diff])
    return serialize(fresh)

def _require_strong_password(password: str) -> None:
    """The five rules every password screen shows."""
    if not (
        len(password) >= 8
        and re.search(r'[A-Z]', password)
        and re.search(r'[a-z]', password)
        and re.search(r'\d', password)
        and re.search(r'[^A-Za-z0-9]', password)
    ):
        raise HTTPException(
            400,
            'Password must be at least 8 characters and include uppercase, lowercase, number, and special character.')
    if len(password.encode('utf-8')) > 72:
        # Only the first 72 bytes are ever compared, so the rest would protect nothing.
        raise HTTPException(400, 'Password is too long. Use up to 72 characters.')


def _require_different_password(password: str, user: dict) -> None:
    if user.get('hashed_password') and pwd_ctx.verify(password, user['hashed_password']):
        raise HTTPException(400, 'Choose a password different from your current one.')


async def _sign_out_other_sessions(user_id: str, refresh_token: Optional[str]) -> Optional[str]:
    """End every session of the account except the one ``refresh_token`` belongs to, and return that one's family.

    ``force_logout_at`` is a whole second because a token's ``iat`` is one: with fractions, the access token handed
    back right after would count as issued before the logout.
    """
    at = now().replace(microsecond=0)
    own = await db.refresh_tokens.find_one(
        {'token_hash': _refresh_token_hash(refresh_token), 'user_id': user_id}) if refresh_token else None
    family = (own or {}).get('family_id')
    await db.refresh_tokens.update_many(
        {'user_id': user_id, 'status': 'active', 'family_id': {'$ne': family}},
        {'$set': {'status': 'revoked', 'revoked_at': at, 'revoke_reason': 'password changed'}})
    if family:
        # Refresh refuses tokens older than force_logout_at; this session is meant to survive it.
        await db.refresh_tokens.update_many(
            {'user_id': user_id, 'status': 'active', 'family_id': family, 'created_at': {'$lt': at}},
            {'$set': {'created_at': at}})
    await db.users.update_one({'id': user_id}, {'$set': {'force_logout_at': at}})
    await db.push_tokens.delete_many({'user_id': user_id})   # the caller's phone registers again
    return family


@api.post('/auth/change-password')
async def change_password(body: ChangePasswordIn, user=Depends(current_user)):
    full = await db.users.find_one({'id': user['id']})
    if not full or not full.get('hashed_password') or not pwd_ctx.verify(body.current_password, full['hashed_password']):
        raise HTTPException(400, 'Your current password is incorrect.')
    _require_strong_password(body.new_password)
    if body.new_password == body.current_password:
        raise HTTPException(400, 'Choose a password different from your current one.')
    await db.users.update_one({'id': user['id']}, {'$set': {
        'hashed_password': pwd_ctx.hash(body.new_password), 'password_changed_at': now()}})
    out = {'ok': True}
    if body.sign_out_others:
        family = await _sign_out_other_sessions(user['id'], body.refresh_token)
        out['access_token'] = make_token(user['id'], user['role'], 'access', family)
    await write_audit(user, 'account.password_change',
                      'Changed password' + (' and signed out other devices' if body.sign_out_others else ''),
                      target_id=user['id'])
    return out

# ── Support tickets ───────────────────────────────────────────────────────────
@api.get('/support/tickets')
async def list_tickets(user=Depends(current_user)):
    rows = await db.support_tickets.find({'user_id': user['id']}, {'_id': 0}).sort('created_at', -1).to_list(200)
    return [_ticket_for_owner(row) for row in rows]


def _ticket_for_owner(ticket: dict) -> dict:
    """A ticket as its sender sees it: replies say only whether they are theirs or support's, never which admin."""
    return {**{k: ticket.get(k) for k in ('id', 'ticket_id', 'category', 'subject', 'description', 'status', 'created_at')},
            'notes': [{'text': n.get('text', ''), 'at': n.get('at'), 'mine': bool(n.get('from_user'))}
                      for n in ticket.get('notes') or []]}


SUPPORT_TEXT_MAX = 5000


def _support_text(text: Optional[str]) -> str:
    text = (text or '').strip()
    if not text:
        raise HTTPException(400, 'Please write what happened.')
    if len(text) > SUPPORT_TEXT_MAX:
        raise HTTPException(400, f'Please keep it under {SUPPORT_TEXT_MAX} characters.')
    return text


@api.post('/support/tickets/{ticket_id}/messages')
async def reply_to_ticket(ticket_id: str, body: TicketMessageIn, user=Depends(current_user)):
    """The sender writes again on their own ticket; a solved one opens again."""
    text = _support_text(body.text)
    mine = {'id': ticket_id, 'user_id': user['id']}
    n = now()
    # No name on the note: a patient's ticket is shown to admins under a study name.
    ticket = await db.support_tickets.find_one_and_update(
        mine, {'$push': {'notes': {'by_id': user['id'], 'from_user': True, 'at': n, 'text': text}},
               '$set': {'updated_at': n}}, {'_id': 0}, return_document=ReturnDocument.AFTER)
    if not ticket:
        raise HTTPException(404, 'Request not found')
    if ticket.get('status') in ('Resolved', 'Closed'):
        await db.support_tickets.update_one({**mine, 'status': {'$in': ['Resolved', 'Closed']}},
                                            {'$set': {'status': 'Open'}})
        ticket['status'] = 'Open'
    _spawn(notify_admins_of_ticket(ticket, reply=str(uuid.uuid4())))
    await write_audit(user, 'support.reply', f"Replied on {ticket.get('ticket_id')}", target_id=ticket_id)
    return _ticket_for_owner(ticket)


@api.post('/support/tickets')
async def create_ticket(body: TicketIn, user=Depends(current_user)):
    subject, description = body.subject.strip()[:200], _support_text(body.description)
    if not subject:
        raise HTTPException(400, 'Please add a subject.')
    n = now()
    ticket_id = f"#TKT-{n.strftime('%Y%m%d')}-{str(uuid.uuid4().int)[:4]}"
    doc = {
        'id': str(uuid.uuid4()), 'ticket_id': ticket_id, 'user_id': user['id'],
        'category': body.category.strip()[:60] or 'Other', 'subject': subject,
        'description': description, 'status': 'Open',
        'created_at': n,
    }
    await db.support_tickets.insert_one(doc)
    _spawn(notify_admins_of_ticket(doc))
    await write_audit(user, 'support.request', f"Sent {ticket_id} ({doc['category']})", target_id=doc['id'])
    return serialize({**doc})


async def notify_admins_of_ticket(ticket: dict, reply: Optional[str] = None) -> None:
    """A1: tell every active platform admin about a new support ticket, or a new reply on one (``reply``). The push names neither the sender nor the
    subject: people may type health details into a ticket, and a push shows on a locked phone."""
    sender = await db.users.find_one({'id': ticket.get('user_id')}, {'_id': 0, 'full_name': 1, 'role': 1}) or {}
    who = 'A patient' if sender.get('role') == 'patient' else sender.get('full_name') or 'A user'
    admins = await db.users.find(
        {'role': 'admin', 'status': {'$nin': ['Suspended', 'suspended', 'Deactivated', 'deactivated']}},
        {'_id': 0, 'id': 1}).to_list(200)
    for admin in admins:
        try:
            await notify_service.deliver(
                db, admin['id'], code='A1', title='New reply on a support ticket' if reply else 'New support ticket',
                body=f"{who}: {ticket['subject']}", push_body='Open the app to see it.',
                key=f"A1:{ticket['id']}" + (f':{reply}' if reply else ''), route='/(app)/admin/tickets',
                params={'focus': ticket['id'], **({'reply': reply} if reply else {})})
        except Exception:
            logging.exception('Support ticket notice failed for one admin')


async def _deliver_login_support_code(email: str, code: str, user_name: str):
    """Do not let provider behavior disclose whether a pre-login email exists."""
    try:
        await _deliver_otp(
            'email', email, code, user_name=user_name, purpose='login_support')
    except Exception:
        logging.exception('Pre-login support OTP delivery failed')


@api.post('/auth/support/start')
async def start_login_support(
    body: LoginSupportStartIn,
    request: Request,
    background_tasks: BackgroundTasks,
):
    """Start an email-verified support request without requiring a session.

    The response deliberately does not reveal whether the email is registered.
    Unknown addresses receive a synthetic request id and no database record.
    """
    email = normalize_email(body.email)
    subject = body.subject.strip()
    description = body.description.strip()
    if len(subject) < 3 or len(description) < 10:
        raise HTTPException(422, 'Enter a subject and at least 10 characters describing the issue.')

    await _enforce_rate_limit(f'login-support:{email}')
    client_host = request.client.host if request.client else 'unknown'
    await _enforce_rate_limit(f'login-support-ip:{client_host}')
    request_id = str(uuid.uuid4())
    response = {
        'ok': True,
        'message': 'If the email is registered, a verification code has been sent.',
        'request_id': request_id,
        'expires_in': otp_service.OTP_TTL_MIN * 60,
        'resend_cooldown': OTP_RESEND_COOLDOWN_SEC,
    }
    user = await db.users.find_one({'email': email})
    n = now()
    if not user:
        # Kept without a code, so a wrong code gets the same answers as for an account that exists.
        await db.prelogin_support_requests.insert_one({
            'id': request_id, 'user_id': None, 'otp_sent_at': n, 'otp_attempts': 0, 'status': 'pending',
            'created_at': n, 'expires_at': n + timedelta(minutes=otp_service.OTP_TTL_MIN)})
        return response

    code = _new_otp('email', 'login_support')
    await db.prelogin_support_requests.update_many(
        {'user_id': user['id'], 'status': 'pending'},
        {'$set': {'status': 'superseded', 'updated_at': n}},
    )
    await db.prelogin_support_requests.insert_one({
        'id': request_id,
        'user_id': user['id'],
        'registered_email': email,
        'subject': subject,
        'description': description,
        'otp_hash': pwd_ctx.hash(code),
        'otp_sent_at': n,
        'otp_attempts': 0,
        'status': 'pending',
        'created_at': n,
        'expires_at': n + timedelta(minutes=otp_service.OTP_TTL_MIN),
    })
    background_tasks.add_task(
        _deliver_login_support_code, email, code, user.get('full_name') or '')
    return response


@api.post('/auth/support/verify')
async def verify_login_support(body: LoginSupportVerifyIn):
    """Verify the email code and create one admin-visible login support ticket."""
    pending = await db.prelogin_support_requests.find_one({'id': body.request_id})
    if pending and pending.get('status') == 'submitted':
        if not _otp_matches(body.otp, pending.get('otp_hash')):
            raise HTTPException(400, 'Invalid OTP. Please enter the correct OTP.')
        ticket = await db.support_tickets.find_one(
            {'prelogin_request_id': body.request_id}, {'_id': 0})
        if ticket:
            return {'ok': True, 'ticket_id': ticket['ticket_id']}

    if pending and pending.get('status') == 'pending' and pending['expires_at'] < now():
        raise HTTPException(400, 'Verification code expired. Request a new code.')
    sent_at = pending.get('otp_sent_at') if pending else None
    expired = not sent_at or (now() - sent_at).total_seconds() > otp_service.OTP_TTL_MIN * 60
    checkable = bool(pending) and pending.get('status') == 'pending' and not expired
    may_try = checkable and await _take_attempt(
        db.prelogin_support_requests, body.request_id, 'otp_attempts')
    valid = may_try and _otp_matches(body.otp, pending.get('otp_hash'))
    if not valid:
        if pending and expired:
            raise HTTPException(400, 'Verification code expired. Request a new code.')
        if checkable and not may_try:
            raise HTTPException(429, 'Too many incorrect attempts. Request a new code.')
        raise HTTPException(400, 'Invalid OTP. Please enter the correct OTP.')

    claimed = await db.prelogin_support_requests.find_one_and_update(
        {'id': body.request_id, 'status': 'pending'},
        {'$set': {'status': 'submitting', 'verified_at': now()}},
        return_document=ReturnDocument.AFTER,
    )
    if not claimed:
        ticket = await db.support_tickets.find_one(
            {'prelogin_request_id': body.request_id}, {'_id': 0})
        if ticket:
            return {'ok': True, 'ticket_id': ticket['ticket_id']}
        raise HTTPException(409, 'This support request has already been used.')

    n = now()
    ticket_id = f"#TKT-{n.strftime('%Y%m%d')}-{str(uuid.uuid4().int)[:4]}"
    ticket = {
        'id': str(uuid.uuid4()),
        'ticket_id': ticket_id,
        'user_id': claimed['user_id'],
        'registered_email': claimed['registered_email'],
        'category': 'Login Issue',
        'subject': claimed['subject'],
        'description': claimed['description'],
        'source': 'Pre-login',
        'status': 'Open',
        'prelogin_request_id': body.request_id,
        'created_at': n,
    }
    try:
        await db.support_tickets.insert_one(ticket)
        await db.prelogin_support_requests.update_one(
            {'id': body.request_id},
            {'$set': {'status': 'submitted', 'submitted_at': n}},
        )
    except Exception:
        await db.prelogin_support_requests.update_one(
            {'id': body.request_id, 'status': 'submitting'},
            {'$set': {'status': 'pending'}, '$unset': {'verified_at': ''}},
        )
        raise
    _spawn(notify_admins_of_ticket(ticket))
    return {'ok': True, 'ticket_id': ticket_id}


@api.post('/auth/forgot')
async def forgot(body: ForgotIn):
    email = normalize_email(body.email)
    phone = normalize_phone(body.phone)
    if bool(email) == bool(phone):
        raise HTTPException(400, 'Enter either your registered email or phone number')
    channel = 'email' if email else 'phone'
    target = email or phone
    user = await db.users.find_one({channel: target})
    if user and channel == 'phone' and user.get('phone_verified') is False:
        user = None   # typed in by someone else (an administrator): its holder has not proved it is theirs
    recovery_id = str(uuid.uuid4())
    response = {
        'ok': True,
        'message': 'If the account exists, a code has been sent',
        'recovery_id': recovery_id,
        'channel': channel,
        'expires_in': otp_service.OTP_TTL_MIN * 60,
        'resend_cooldown': OTP_RESEND_COOLDOWN_SEC,
        'resend_limit': OTP_MAX_RESENDS,
    }
    await _enforce_rate_limit(f'forgot:{target}')
    # An address without an account gets the same waits, counts and wrong-code answers as one with an account.
    decoy_id = f'forgot-decoy:{channel}:{target}'
    before = user or await db.otp_throttle.find_one({'_id': decoy_id}) or {}
    previous_at = before.get('reset_otp_at')
    previous_count = int(before.get('reset_otp_send_count') or 0)
    if previous_at:
        age = (now() - previous_at).total_seconds()
        if age < OTP_RESEND_COOLDOWN_SEC:
            raise HTTPException(429, f'Please wait {OTP_RESEND_COOLDOWN_SEC - int(age)} seconds before requesting another code.')
        if age > 30 * 60:
            previous_count = 0
    if previous_count >= OTP_MAX_RESENDS + 1:
        raise HTTPException(429, 'Maximum resend attempts reached. Please try again later.')
    if not user:
        await db.otp_throttle.replace_one({'_id': decoy_id}, {
            '_id': decoy_id, 'id': decoy_id, 'reset_recovery_id': recovery_id, 'reset_otp_at': now(),
            'reset_otp_attempts': 0, 'reset_otp_send_count': previous_count + 1,
            'expires_at': now() + timedelta(minutes=30)}, upsert=True)
        return {**response, 'resend_count': previous_count}
    code = _new_otp(channel, 'password_recovery')
    await _deliver_otp(
        channel,
        target,
        code,
        user_name=user.get('full_name') or '',
        purpose='password_recovery',
    )
    await db.users.update_one(
        {'id': user['id']},
        {'$set': {
            'reset_otp_hash': pwd_ctx.hash(code),
            'reset_otp_at': now(),
            'reset_otp_attempts': 0,
            'reset_otp_send_count': previous_count + 1,
            'reset_recovery_id': recovery_id,
            'reset_channel': channel,
        }, '$unset': {'reset_otp': ''}}
    )
    await write_audit(user, 'account.password_forgot', f'Asked for a password code by {channel}', target_id=user['id'])
    return {**response, 'resend_count': max(previous_count, 0)}


async def _take_attempt(collection, doc_id: str, field: str) -> bool:
    """Count one try before the code is looked at, so tries sent at the same moment are counted too."""
    return bool(await collection.find_one_and_update(
        {'id': doc_id, field: {'$not': {'$gte': OTP_MAX_VERIFY_ATTEMPTS}}}, {'$inc': {field: 1}}))


async def _validate_password_recovery_otp(user: Optional[dict], supplied_otp: str,
                                          recovery_id: Optional[str] = None) -> dict:
    decoy = await db.otp_throttle.find_one({'reset_recovery_id': recovery_id}) if recovery_id and not user else None
    sent_at = (user or decoy or {}).get('reset_otp_at')
    expired = not sent_at or (now() - sent_at).total_seconds() > otp_service.OTP_TTL_MIN * 60
    if expired:
        raise HTTPException(400, 'Verification code expired. Request a new code.')
    if not await _take_attempt(db.otp_throttle if decoy else db.users, (decoy or user)['id'], 'reset_otp_attempts'):
        raise HTTPException(429, 'Too many incorrect attempts. Request a new code.')
    if user and _otp_matches(supplied_otp, user.get('reset_otp_hash')):
        # The same code is checked again when the new password is saved.
        await db.users.update_one({'id': user['id']}, {'$set': {'reset_otp_attempts': 0}})
        if _account_closed(user):
            # Said only to who holds the account's phone or email: a new password would not let them in.
            raise HTTPException(403, _closed_message(user))
        return user
    raise HTTPException(400, 'Invalid OTP. Please enter the correct OTP.')


@api.post('/auth/forgot/verify')
async def verify_forgot_password_otp(body: ForgotVerifyIn):
    user = await db.users.find_one({'reset_recovery_id': body.recovery_id})
    user = await _validate_password_recovery_otp(user, body.otp, body.recovery_id)
    await db.users.update_one(
        {'id': user['id']}, {'$set': {'reset_otp_verified_at': now()}})
    return {'verified': True}


@api.post('/auth/reset')
async def reset(body: ResetIn):
    email = normalize_email(body.email)
    phone = normalize_phone(body.phone)
    if body.recovery_id:
        user = await db.users.find_one({'reset_recovery_id': body.recovery_id})
    elif bool(email) != bool(phone):
        user = await db.users.find_one({'email' if email else 'phone': email or phone})
    else:
        raise HTTPException(400, 'Recovery session is required')
    user = await _validate_password_recovery_otp(user, body.otp, body.recovery_id)
    _require_strong_password(body.new_password)
    _require_different_password(body.new_password, user)
    changed_at = now().replace(microsecond=0)   # a whole second, like a token's: see _sign_out_other_sessions
    await db.users.update_one(
        {'id': user['id']},
        {'$set': {'hashed_password': pwd_ctx.hash(body.new_password),
                  'force_logout_at': changed_at, 'password_changed_at': changed_at,
                  # An account an administrator made is in use once its owner sets a password, by the link or by a code.
                  **({'status': 'Active'} if user.get('status') == 'Pending Verification' else {})},
         '$unset': {
             'must_reset_password': '',
             'reset_otp': '', 'reset_otp_hash': '', 'reset_otp_at': '',
              'reset_otp_attempts': '', 'reset_otp_send_count': '',
              'reset_recovery_id': '', 'reset_channel': '', 'reset_otp_verified_at': '',
         }}
    )
    await db.refresh_tokens.update_many(
        {'user_id': user['id'], 'status': 'active'},
        {'$set': {'status': 'revoked', 'revoked_at': now(),
                  'revoke_reason': 'password recovered'}},
    )
    await db.push_tokens.delete_many({'user_id': user['id']})
    await _clear_login_tries(user.get('email'), user.get('phone'))
    await write_audit(user, 'account.password_reset', 'Set a new password with a code', target_id=user['id'])
    return {'ok': True}


# Mail apps open only web addresses, so the password email and invitation links point here and the button opens the app.
# The token or code stays after "#": it is read by the page only and never reaches the server.
OPEN_PAGE_HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>My Trial Board</title>
<style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#F4F6F9;color:#0F1B2D;font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
main{width:100%;max-width:400px;margin:20px;padding:28px 24px;box-sizing:border-box;background:#fff;border:1px solid #DDE3EA;border-radius:18px;text-align:center}
b{color:#1B5FC1;font-size:13px;letter-spacing:1px}h1{margin:12px 0 8px;font-size:23px}p{margin:0 0 14px;color:#556275;font-size:15px;line-height:22px}
a{display:block;margin:22px 0 18px;padding:15px;background:#1B5FC1;border-radius:12px;color:#fff;font-size:16px;font-weight:700;text-decoration:none}
#code{margin:20px 0 0;padding:14px;background:#EAF1FB;border:1px dashed #1B5FC1;border-radius:12px;color:#1B5FC1;font-size:21px;font-weight:700;letter-spacing:2px}
</style>
</head>
<body><main><b>MY TRIAL BOARD</b>
"""
OPEN_PASSWORD_PAGE = OPEN_PAGE_HEAD + """<div id="ok"><h1>Set your password</h1><p>Your password is set inside the app.</p><a id="go" href="#">Open the app</a>
<p>Nothing happens? Install My Trial Board on this phone first, then tap the button again. On a computer, open the email on your phone.</p></div>
<div id="bad" hidden><h1>This link is not complete</h1><p>Open the button in the newest email again, or open the app and tap Forgot password.</p></div>
</main>
<script>
var m = /[#&]token=([A-Za-z0-9_-]{20,200})(?:&|$)/.exec(location.hash);
if (m) { document.getElementById("go").href = "mytrialboard://reset-password?token=" + m[1]; }
else { document.getElementById("ok").hidden = true; document.getElementById("bad").hidden = false; }
</script></body></html>"""
OPEN_INVITE_PAGE = OPEN_PAGE_HEAD + """<div id="ok"><h1>You are invited</h1><p>You join inside the app. Your invitation code:</p><div id="code"></div><a id="go" href="#">Open the app</a>
<p>Nothing happens? Install My Trial Board on this phone, open it, tap Join with an invite and enter the code above.</p></div>
<div id="bad" hidden><h1>This link is not complete</h1><p>Open the app, tap Join with an invite and enter the code you were sent. No code? Ask the person who invited you.</p></div>
</main>
<script>
var m = /^#([A-Za-z0-9-]{6,40})$/.exec(location.hash);
if (m) { document.getElementById("code").textContent = m[1]; document.getElementById("go").href = "mytrialboard://invite/" + m[1]; }
else { document.getElementById("ok").hidden = true; document.getElementById("bad").hidden = false; }
</script></body></html>"""


OPEN_CHAT_PAGE = OPEN_PAGE_HEAD + """<div id="ok"><h1>Join the group chat</h1><p>You are invited to a group in My Trial Board. It opens inside the app.</p><a id="go" href="#">Open the app</a>
<p>Nothing happens? Install My Trial Board on this phone and sign in first, then open this link again. On a computer, open the link on your phone.</p></div>
<div id="bad" hidden><h1>This link is not complete</h1><p>Ask the person who sent it to share the group link again.</p></div>
</main>
<script>
var m = /^#([A-Za-z0-9]{6,40})$/.exec(location.hash);
if (m) { document.getElementById("go").href = "mytrialboard://conversations/join/" + m[1]; }
else { document.getElementById("ok").hidden = true; document.getElementById("bad").hidden = false; }
</script></body></html>"""


def _open_page(html: str) -> Response:
    return Response(html, media_type='text/html', headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})


@api.get('/open/password', include_in_schema=False)
async def open_password_page():
    return _open_page(OPEN_PASSWORD_PAGE)


@api.get('/open/invite', include_in_schema=False)
async def open_invite_page():
    return _open_page(OPEN_INVITE_PAGE)


@api.get('/open/chat', include_in_schema=False)
async def open_chat_page():
    return _open_page(OPEN_CHAT_PAGE)


@api.post('/auth/password-reset-link')
async def complete_password_reset_link(body: PasswordResetLinkIn):
    """Consume an admin-issued reset/setup link exactly once.

    Only a SHA-256 digest is stored. Claiming the token is atomic, so concurrent
    or replayed submissions cannot both reset the account.
    """
    password = body.new_password
    _require_strong_password(password)
    token_hash = hashlib.sha256(body.token.encode('utf-8')).hexdigest()
    consumed_at = now()
    token_doc = await db.password_reset_tokens.find_one_and_update(
        {
            'token_hash': token_hash,
            'used_at': None,
            'revoked_at': None,
            'expires_at': {'$gt': consumed_at},
        },
        {'$set': {'used_at': consumed_at}},
        projection={'_id': 0},
        return_document=ReturnDocument.AFTER,
    )
    if not token_doc:
        raise HTTPException(400, 'This password link is invalid, expired, or already used.')
    user = await db.users.find_one({'id': token_doc['user_id']})
    if not user or _account_closed(user):
        raise HTTPException(400, 'This password link is invalid, expired, or already used.')
    await db.users.update_one(
        {'id': user['id']},
        {
            '$set': {
                'hashed_password': pwd_ctx.hash(password),
                'force_logout_at': consumed_at,
                'password_changed_at': consumed_at,
                'status': 'Active',
                # The link was read in this mailbox.
                'email_verified': True,
            },
            '$unset': {'must_reset_password': ''},
        })
    await db.refresh_tokens.update_many(
        {'user_id': user['id'], 'status': 'active'},
        {'$set': {'status': 'revoked', 'revoked_at': consumed_at,
                  'revoke_reason': 'password reset completed'}},
    )
    await write_audit(
        user,
        'account.password_reset_link_complete',
        'Completed a single-use password setup/reset link',
        target_id=user['id'],
        reset_token_id=token_doc['id'],
    )
    await _clear_login_tries(user.get('email'), user.get('phone'))
    return {'ok': True}

# ── Registration with OTP verification ───────────────────────────────────────
OTP_MAX_VERIFY_ATTEMPTS = 6      # wrong-code attempts before the pending is locked
OTP_MAX_RESENDS = 3              # resend attempts allowed per channel, then …
OTP_RESEND_WAIT_SEC = 15 * 60    # … this long a wait before more can be asked for
OTP_RESEND_COOLDOWN_SEC = 30     # min gap between sends for one registration
# How long an unfinished registration is kept after its last step, then MongoDB's TTL index
# removes it. Each code has its own, shorter life (otp_service.OTP_TTL_MIN).
REGISTER_SESSION_TTL_MIN = 60
OTP_RATE_LIMIT = 10              # sends allowed per identifier (phone/email) …
OTP_RATE_WINDOW_SEC = 3600       # … within this rolling window

# ── DEV-ONLY OTP bypass ───────────────────────────────────────────────────────
# When DEV_OTP_MODE is on, any channel WITHOUT a configured provider (no SMTP /
# no MSG91) is not actually sent, and a single fixed code (DEV_OTP_CODE) is
# accepted for that channel — so the signup flow can be tested end-to-end before
# real providers are wired. A channel that IS configured still sends real codes.
# ⚠️  MUST be OFF in production (leaves signup wide open otherwise).
DEV_OTP_MODE = os.environ.get('DEV_OTP_MODE', '').strip().lower() in ('1', 'true', 'yes', 'on')
DEV_OTP_CODE = os.environ.get('DEV_OTP_CODE', '000000').strip()
# Owner, 2026-12-23: testers may sign up from their own laptop into the shared online database.
DEV_OTP_SHARED_DB = os.environ.get('DEV_OTP_SHARED_DB', '').strip().lower() in ('1', 'true', 'yes', 'on')

def _channel_configured(channel: str) -> bool:
    if channel == 'email':
        return bool(os.environ.get('BREVO_API_KEY') and os.environ.get('BREVO_FROM_EMAIL'))
    return bool(os.environ.get('MSG91_AUTHKEY') and os.environ.get('MSG91_TEMPLATE_ID'))

def _test_code_allowed(channel: str, purpose: str = 'registration') -> bool:
    """Whether DEV_OTP_CODE stands in for a code this channel cannot send. Never on Render.

    With a database on this machine: always. With a shared one: only when DEV_OTP_SHARED_DB says so,
    and never to get into an account that already exists there (password reset, login support).
    """
    if not DEV_OTP_MODE or ON_RENDER or _channel_configured(channel):
        return False
    servers = MONGO_URL.split('://', 1)[-1].split('/', 1)[0].rsplit('@', 1)[-1].split(',')
    if all(re.fullmatch(r'(localhost|127\.0\.0\.1)(:\d+)?', name) for name in servers):
        return True
    return DEV_OTP_SHARED_DB and purpose in ('registration', 'contact_change')


def _new_otp(channel: str, purpose: str = 'registration') -> str:
    return DEV_OTP_CODE if _test_code_allowed(channel, purpose) else otp_service.generate_code()


def required_channels(role: str) -> List[str]:
    """Patients verify by phone only; everyone else verifies email AND phone."""
    return ['phone'] if role == 'patient' else ['email', 'phone']

def _otp_matches(supplied: Optional[str], hashed: Optional[str]) -> bool:
    if not supplied:
        return False
    if not hashed:
        return False
    try:
        return pwd_ctx.verify(supplied.strip(), hashed)
    except Exception:
        return False


async def _enforce_rate_limit(identifier: str):
    """Fixed-window per-identifier cap to curb abuse and runaway SMS spend."""
    key = f'otp:{identifier.lower()}'
    n = now()
    doc = await db.otp_throttle.find_one({'_id': key})
    if doc and (n - doc['window_start']).total_seconds() < OTP_RATE_WINDOW_SEC:
        if doc['count'] >= OTP_RATE_LIMIT:
            mins = int((OTP_RATE_WINDOW_SEC - (n - doc['window_start']).total_seconds()) // 60) + 1
            raise HTTPException(429, f'Too many verification requests. Please try again in about {mins} minute(s).')
        await db.otp_throttle.update_one({'_id': key}, {'$inc': {'count': 1}})
    else:
        await db.otp_throttle.replace_one(
            {'_id': key},
            {'_id': key, 'count': 1, 'window_start': n, 'expires_at': n + timedelta(seconds=OTP_RATE_WINDOW_SEC)},
            upsert=True,
        )

async def _resend_wait_left(target: str) -> int:
    doc = await db.otp_throttle.find_one({'_id': f'resend-wait:{target.lower()}'})
    return max(0, int((doc['expires_at'] - now()).total_seconds())) if doc else 0

async def _enforce_resend_wait(target: str):
    """After the last resend no code goes to this phone or email for a while, also not by starting sign-up again."""
    left = await _resend_wait_left(target)
    if left > 0:
        raise HTTPException(429, f'Maximum resend limit reached. Please try again in {left // 60 + 1} minute(s).',
                            headers={'Retry-After': str(left)})

async def _deliver_otp(
    channel: str,
    target: str,
    code: str,
    *,
    user_name: str = '',
    purpose: str = 'registration',
):
    """Send a code, mapping provider failures to clean HTTP errors. Blocking
    provider I/O runs in a threadpool so it never stalls the event loop."""
    # DEV-ONLY: don't try to send on a channel with no provider when the fixed
    # test code is what was saved. Otherwise sending fails and says so.
    if _test_code_allowed(channel, purpose):
        logging.warning('[DEV_OTP_MODE] Skipped real %s OTP to %s — enter dev code "%s" in the app.', channel, target, DEV_OTP_CODE)
        return
    try:
        if channel == 'email':
            await run_in_threadpool(
                otp_service.send_email,
                target,
                code,
                user_name,
                purpose,
            )
        else:
            await run_in_threadpool(otp_service.send_sms, target, code)
    except otp_service.OTPConfigError:
        logging.error('OTP channel %s is not configured', channel)
        name = 'Email' if channel == 'email' else 'SMS'
        raise HTTPException(503, f'{name} is not set up on this server, so no code could be sent.')
    except otp_service.OTPDeliveryError:
        raise HTTPException(502, f'We could not send the {channel} code. Please try again.')

ORGANIZATION_TAKEN = ('This organization was registered while you were signing up. '
                      'Ask its administrator to invite you.')


async def _finalize_registration(pending: dict, invitation: Optional[dict] = None,
                                 previous: Optional[dict] = None) -> dict:
    """Create the real user from a fully-verified pending registration + issue tokens.

    ``previous`` is the closed account of a person who is invited back. In the same organization they get that account
    again, with its history. In another one they get a new account, so nothing of the old organization opens; the old
    account only gives up its email and phone.
    """
    uid = str(uuid.uuid4())
    name = pending['full_name']
    organization = None
    organization_created = False
    if pending.get('creates_organization') and pending['role'] != 'patient':
        organization, organization_created = await ensure_organization(
            pending.get('organization') or '',
            pending.get('organization_type') or org_type_for_role(pending['role']),
            actor={'id': uid, 'full_name': name, 'role': pending['role']},
            details={
                **(pending.get('profile') or {}),
                **((invitation or {}).get('organization_details') or {}),
                'email': pending.get('email') or '',
                'phone': pending.get('phone') or '',
            },
        )
        if not organization_created:
            raise HTTPException(409, ORGANIZATION_TAKEN)
        await trial_access.unconfirm_sponsor(db, organization, organization_name_key)
    elif invitation:
        organization = await _invitation_organization(invitation)
        if not organization and pending['role'] != 'patient':
            raise HTTPException(
                409, 'The organization attached to this invitation is unavailable')
    organization_name = (organization or {}).get('name') or ''
    org_admin = organization_created
    if invitation and invitation.get('grants_org_admin') and organization and pending['role'] != 'patient':
        # The platform admin invited the first person of a new organization.
        org_admin = not await db.users.find_one(
            {'organization': organization_name, 'org_admin': True, 'status': {'$nin': NOT_WORKING}}, {'_id': 1})

    comes_back = bool(previous) and \
        organization_name_key(previous.get('organization')) == organization_name_key(organization_name)
    doc = {
        'id': uid,
        'email': (pending.get('email') or '').lower(),
        'full_name': name,
        'role': pending['role'],
        'phone': pending.get('phone') or '',
        'organization': organization_name,
        'hashed_password': pending['hashed_password'],
        'security_question': pending.get('security_question') or '',
        'security_answer_hash': pending.get('security_answer_hash') or '',
        'security_questions': pending.get('security_questions') or [],
        'profile': pending.get('profile') or {},
        'avatar_initials': ''.join([w[0].upper() for w in name.split()[:2]]) or 'U',
        'email_verified': bool(pending.get('email_verified')),
        'phone_verified': bool(pending.get('phone_verified')),
        'created_at': now(),
        'is_online': False,
        'org_admin': org_admin,
    }
    if pending.get('terms_version'):
        doc['terms_version'] = pending['terms_version']
        doc['terms_accepted_at'] = pending['terms_accepted_at']
    for place in ('site', 'sites'):
        if pending.get(place):
            doc[place] = pending[place]
    if pending.get('supervising_pi_id'):
        doc['supervising_pi_id'] = pending['supervising_pi_id']
    try:
        if comes_back:
            uid = previous['id']
            doc = {**{k: v for k, v in previous.items() if k not in (
                '_id', 'deactivated_at', 'deactivated_by', 'removed_from_team_at', 'removed_from_team_by',
                'must_reset_password')}, **doc, 'id': uid, 'created_at': previous.get('created_at') or now(),
                'status': 'Active', 'rejoined_at': now()}
            await db.users.replace_one({'id': uid}, doc)
        else:
            if previous:
                await db.users.update_one({'id': previous['id']}, {'$set': {
                    'email': '', 'phone': '', 'former_email': previous.get('email') or '',
                    'former_phone': previous.get('phone') or ''}})
            await db.users.insert_one(doc)
    except Exception as exc:
        if organization_created and organization:
            await db.organizations.delete_one({'id': organization['id']})
        if isinstance(exc, DuplicateKeyError):
            raise HTTPException(409, 'This email was registered while you were signing up. Sign in instead.')
        raise
    refresh, session = await issue_refresh_token(uid, doc['role'])
    access = make_token(uid, doc['role'], 'access', session['family_id'])
    return {'access_token': access, 'refresh_token': refresh, 'user': serialize({**doc})}


async def _open_registration(registration_id: str) -> dict:
    """The unfinished sign-up, or the reason it cannot go on."""
    pending = await db.pending_registrations.find_one({'id': registration_id})
    if not pending or pending.get('completed_user_id'):
        raise HTTPException(404, 'Registration not found or already completed')
    if pending['expires_at'] < now():
        await db.pending_registrations.delete_one({'id': pending['id']})
        raise HTTPException(400, 'Your registration session expired. Please restart registration.')
    return pending


async def _still_possible(pending: dict) -> None:
    """Say at the next step, not after the password, that this sign-up can no longer finish (409)."""
    if pending.get('invitation_id'):
        invitation = await db.invitations.find_one({'id': pending['invitation_id']}, {'_id': 0})
        status = _invitation_status(invitation) if invitation else 'unavailable'
        if status not in ('pending', 'accepting'):
            raise HTTPException(409, f'This invitation is {status} and can no longer be used. '
                                     'Ask the person who invited you for a new one.')
    if pending.get('creates_organization') and await find_existing_organization(
            pending.get('organization'), (pending.get('profile') or {}).get('googlePlaceId')):
        raise HTTPException(409, ORGANIZATION_TAKEN)
    for field, name in (('email', 'email'), ('phone', 'phone number')):
        if pending.get(field) and await db.users.find_one(
                {field: pending[field], 'id': {'$ne': pending.get('previous_user_id')}}, {'_id': 1}):
            raise HTTPException(409, f'This {name} was registered while you were signing up. Sign in instead.')


async def _enrol_invited_patient(invitation: dict, person: dict, session_user: dict) -> Optional[str]:
    """Put the person on the trial they were invited to. ``person`` is what they told us (sign-up form or account).
    Undoes itself when it fails; returns the new patient record's id."""
    patient_data = invitation['patient_data']
    if await db.trials.find_one({'id': invitation['trial_id'], 'archived': True}, {'_id': 1}):
        raise HTTPException(409, 'This study takes no new patients now. Contact your study team.')
    subject_id = patient_data.get('subject_id')
    if subject_id and await db.patients.find_one(
            {'trial_id': invitation['trial_id'], 'subject_id': subject_id}, {'_id': 0, 'id': 1}):
        raise HTTPException(409, f'Subject ID {subject_id} is already enrolled in this trial')
    patient_id = str(uuid.uuid4())
    patient_doc = {
        **patient_data,
        'id': patient_id,
        'trial_id': invitation['trial_id'],
        'user_id': session_user['id'],
        'full_name': person.get('full_name') or invitation.get('full_name', ''),
        'email': person.get('email') or invitation.get('email', ''),
        'phone': person.get('phone') or invitation.get('phone', ''),
        'created_by': invitation.get('invited_by'),
        'created_at': now(),
        'enrolled_date': local_day.today().isoformat(),
        'completed_visit_ids': [],
        'avatar_initials': patient_initials(
            patient_data.get('avatar_initials'),
            person.get('full_name') or invitation.get('full_name', ''),
        ),
    }
    # Invitation values are prefills; the person's own answers win.
    for profile_key in ('dob', 'gender', 'language', 'age'):
        if (person.get('profile') or {}).get(profile_key) not in (None, ''):
            patient_doc[profile_key] = person['profile'][profile_key]
    await db.patients.insert_one(patient_doc)
    try:
        trial = await db.trials.find_one({'id': invitation['trial_id']}, {'_id': 0}) or {}
        actor = await db.users.find_one({'id': invitation.get('invited_by')}, {'_id': 0}) or session_user
        if patient_doc.get('brief'):
            # Protocol-brief patients keep no visit rows: the trial's checked
            # template works their dates out on every read (brief_routes.py).
            created_visits, schedule_source = 0, "the protocol brief's schedule template"
        else:
            created_visits = await _project_operational_enrollment(patient_doc, trial, actor)
            schedule_source = 'canonical UCTSM'
        if created_visits < 0:
            created_visits = await materialize_visit_instances(patient_doc)
            schedule_source = 'legacy templates'
        await db.invitations.update_one(
            {'id': invitation['id'], 'status': 'accepted'}, {'$set': {'patient_id': patient_id}})
        await write_audit(
            session_user, 'patient.enroll',
            f"Accepted invitation and enrolled in trial {invitation['trial_id']} "
            f"({created_visits} visit instance(s) materialized from {schedule_source})",
            target_id=patient_id, trial_id=invitation['trial_id'],
        )
    except Exception:
        await db.patients.delete_one({'id': patient_id})
        await db.visit_instances.delete_many({'patient_id': patient_id})
        raise
    _spawn(notify_enrolled(patient_doc, trial))   # P1 + S8
    return patient_id


async def _complete_registration(pending: dict) -> dict:
    """Create the account and consume its invitation as one lifecycle."""
    # Two taps on Create Account make one account.
    claimed = await db.pending_registrations.update_one(
        {'id': pending['id'], 'finishing': {'$ne': True}}, {'$set': {'finishing': True}})
    if not claimed.matched_count:
        raise HTTPException(409, 'Your account is being created. Please wait a moment.')
    try:
        await _still_possible(pending)
        session = await _create_account(pending)
    except BaseException:
        await db.pending_registrations.update_one({'id': pending['id']}, {'$unset': {'finishing': ''}})
        raise
    # Kept for a few minutes: if the answer never reached the phone, Create Account can be pressed again.
    await db.pending_registrations.replace_one({'id': pending['id']}, {
        'id': pending['id'], 'completed_user_id': session['user']['id'], 'expires_at': now() + timedelta(minutes=15)})
    return session


async def _add_signup_sites(organization: Optional[dict], user: dict) -> None:
    """The hospitals entered when an SMO signed up are its sites. Done once: a site removed later stays removed."""
    if not organization or organization.get('type') != 'smo' or organization.get('signup_sites_added'):
        return
    have = {organization_name_key(row.get('name')) for row in
            await db.org_sites.find({'org_id': organization['id']}, {'_id': 0, 'name': 1}).to_list(2000)}
    for hospital in (user.get('profile') or {}).get('hospitals') or []:
        key = organization_name_key(hospital.get('name'))
        if key and key not in have:
            have.add(key)
            await db.org_sites.insert_one({
                'id': str(uuid.uuid4()), 'org_id': organization['id'], 'name': ' '.join(hospital['name'].split()),
                'address': hospital.get('address') or '', 'hospital_type': hospital.get('type') or '',
                'created_at': now(), 'created_by': user['id']})
    await db.organizations.update_one({'id': organization['id']}, {'$set': {'signup_sites_added': True}})


async def _create_account(pending: dict) -> dict:
    invitation = None
    invitation_id = pending.get('invitation_id')
    if invitation_id:
        invitation = await db.invitations.find_one_and_update(
            {
                'id': invitation_id,
                'token': pending.get('invite_token'),
                'status': 'pending',
                'expires_at': {'$gt': now()},
            },
            {'$set': {
                'status': 'accepting',
                'registration_id': pending['id'],
                'accepting_at': now(),
            }},
            return_document=ReturnDocument.AFTER,
        )
        if not invitation:
            current = await db.invitations.find_one(
                {'id': invitation_id}, {'_id': 0, 'status': 1, 'expires_at': 1})
            status = _invitation_status(current) if current else 'unavailable'
            raise HTTPException(
                409, f'This invitation is {status} and can no longer be used')

    created_user_id = None
    created_master_submission_ids = []
    previous = await db.users.find_one(
        {'id': pending['previous_user_id']}) if pending.get('previous_user_id') else None
    try:
        session = await _finalize_registration(pending, invitation, previous)
        created_user_id = session['user']['id']
        profile = pending.get('profile') or {}
        typed_departments = {
            master_data.value_key(entry['department']): entry['department'].strip()
            for entry in (profile, *(profile.get('hospitals') or []))
            if pending.get('role') == 'pi' and entry.get('department_is_custom')}
        for department in typed_departments.values():
            submission = {
                'id': str(uuid.uuid4()),
                'fieldType': 'department',
                'value': department,
                'submittedBy': pending.get('full_name') or '',
                'submittedById': created_user_id,
                'org': pending.get('organization') or '',
                'dateSubmitted': now(),
                'status': 'pending',
                'actionBy': None,
                'rejectReason': '',
            }
            await db.master_data_submissions.insert_one(submission)
            created_master_submission_ids.append(submission['id'])
            await master_data.settle_department(db, created_user_id, department, {
                'department_submission_id': submission['id'],
                'department_review_status': 'pending',
            })
        if typed_departments:
            fresh = await db.users.find_one({'id': created_user_id}, {'_id': 0, 'profile': 1})
            session['user']['profile'] = fresh['profile']
        if pending.get('creates_organization'):
            await _add_signup_sites(await find_organization_by_name(session['user']['organization']), session['user'])
        if pending.get('role') == 'pi' and pending.get('email'):
            # Sponsors that added this PI's hospital to a trial see that the PI has joined.
            await db.org_sites.update_many({'pi_email': pending['email'], 'status': 'invited'},
                                           {'$set': {'status': 'active', 'user_id': created_user_id}})
            await db.org_sites.update_many({'trial_pis.pi_email': pending['email']},
                                           {'$set': {'trial_pis.$[own].user_id': created_user_id}},
                                           array_filters=[{'own.pi_email': pending['email']}])
        if invitation:
            accepted_details = {
                'full_name': pending.get('full_name') or '',
                'designation': (pending.get('profile') or {}).get('designation', ''),
                'phone': pending.get('phone') or '',
                'role': pending.get('role') or invitation.get('role') or 'patient',
            }
            result = await db.invitations.update_one(
                {
                    'id': invitation['id'],
                    'status': 'accepting',
                    'registration_id': pending['id'],
                },
                {'$set': {
                    'status': 'accepted',
                    'accepted_at': now(),
                    'accepted_user_id': created_user_id,
                    **accepted_details,
                }, '$unset': {'accepting_at': ''}},
            )
            if result.modified_count != 1:
                raise RuntimeError('Invitation acceptance could not be finalized')
            if invitation.get('trial_id') and accepted_details['role'] in ('pi', 'crc'):
                # S17: staff who joined through a trial invitation see which trial and role they were added to.
                _trial = await db.trials.find_one({'id': invitation['trial_id']}, {'_id': 0, 'protocol_id': 1, 'title': 1}) or {}
                _spawn(notify_service.deliver(
                    db, created_user_id, code='S17', title='Added to trial',
                    body=f"You were added to {_trial.get('protocol_id') or _trial.get('title') or 'a trial'} "
                         f"as {accepted_details['role'].upper()}.",
                    push_body='You were added to a trial.', key=f"S17:{invitation['id']}",
                    route='/(app)/clinical/my-trials'))

            if invitation.get('role') == 'patient' and invitation.get('trial_id'):
                if invitation.get('patient_data'):
                    await _enrol_invited_patient(invitation, pending, session['user'])
                else:
                    # Legacy patient invitations link the account to a record that
                    # was created before the invitation was sent.
                    contacts = []
                    if pending.get('email'):
                        contacts.append({'email': pending['email']})
                    if pending.get('phone'):
                        contacts.append({'phone': pending['phone']})
                    if contacts:
                        await db.patients.update_one(
                            {
                                '$and': [
                                    {'trial_id': invitation['trial_id']},
                                    {'$or': contacts},
                                    {'$or': [
                                        {'user_id': {'$exists': False}},
                                        {'user_id': None},
                                    ]},
                                ],
                            },
                            {'$set': {
                                'user_id': created_user_id,
                                'full_name': pending.get('full_name') or invitation.get('full_name', ''),
                                'phone': pending.get('phone') or invitation.get('phone', ''),
                            }},
                        )
            await write_audit(
                session['user'], 'invitation.accept',
                f"Invitation for {invitation.get('email') or invitation.get('phone')} accepted",
                target_id=invitation['id'])
        if pending.get('email'):
            # The email is theirs: checked with a code, or the invitation's code was sent to it.
            if pending.get('role') == 'pi' and (pending.get('email_verified')
                                                or (invitation or {}).get('email') == pending['email']):
                await _join_other_site_trials(session['user'], (invitation or {}).get('trial_id'))
            # Another organization's invitation can no longer be used, so it stops saying "Invited" there.
            await db.invitations.update_many(
                {'email': pending['email'], 'status': 'pending', 'role': {'$ne': 'patient'}},
                {'$set': {'status': 'cancelled', 'cancelled_at': now(), 'cancel_reason': 'joined another way'}})
        return session
    except Exception:
        if created_master_submission_ids:
            await db.master_data_submissions.delete_many(
                {'id': {'$in': created_master_submission_ids}})
        if created_user_id:
            await db.refresh_tokens.delete_many({'user_id': created_user_id})
            await db.users.delete_one({'id': created_user_id})
            if pending.get('creates_organization'):
                await db.organizations.delete_one({'name_key': organization_name_key(pending.get('organization'))})
        if previous:
            await db.users.replace_one({'id': previous['id']}, previous, upsert=True)
        if invitation:
            await db.invitations.update_one(
                {
                    'id': invitation['id'],
                    'status': 'accepting',
                    'registration_id': pending['id'],
                },
                {'$set': {'status': 'pending'},
                 '$unset': {'registration_id': '', 'accepting_at': ''}},
            )
        raise


async def _join_other_site_trials(user: dict, joined: Optional[str]) -> None:
    """Sponsors may have added a new PI to several trials (Add Site) before they join; one code opens the account, and
    the PI gets all of those trials (2026-12-25; before, the others were cancelled without a word)."""
    seen = {joined}
    for row in await db.invitations.find(
            {'email': user['email'], 'status': 'pending', 'role': 'pi', 'creates_organization': True,
             'trial_id': {'$nin': [None, '']}}, {'_id': 0}).to_list(500):
        changed = await db.invitations.update_one({'id': row['id'], 'status': 'pending'}, {'$set': {
            'status': 'accepted', 'accepted_at': now(), 'accepted_user_id': user['id']}})
        trial = await db.trials.find_one({'id': row['trial_id']}, {'_id': 0, 'protocol_id': 1, 'title': 1})
        if not changed.modified_count or row['trial_id'] in seen or not trial:
            continue
        seen.add(row['trial_id'])
        _spawn(notify_service.deliver(
            db, user['id'], code='S17', title='Added to trial',
            body=f"You were added to {trial.get('protocol_id') or trial.get('title') or 'a trial'} as PI.",
            push_body='You were added to a trial.', key=f"S17:{row['id']}", route='/(app)/clinical/my-trials'))
        await write_audit(user, 'invitation.accept', f"Invitation for {row['email']} accepted",
                          target_id=row['id'], trial_id=row['trial_id'])


@api.post('/auth/register/check-availability')
async def register_check_availability(body: RegisterAvailabilityIn, request: Request):
    """Field-level duplicate check for the registration details screen.

    The authoritative checks in ``register_start`` remain in place to protect
    against races between this preview and submission.
    """
    await _enforce_signup_rate_limit(request, 'signup-check')
    email = normalize_email(body.email)
    phone = normalize_phone(body.phone)
    return {
        'email': ({
            'available': not bool(await db.users.find_one({'email': email}, {'_id': 1})),
        } if email else None),
        'phone': ({
            'available': not bool(await db.users.find_one({'phone': phone}, {'_id': 1})),
        } if phone else None),
    }


# In the order that decides which dashboard the account opens.
SMO_ROLES = ['PI', 'Research Team', 'Administrative']


def _smo_hospitals(profile: Optional[Dict]) -> List[Dict]:
    """The hospitals of an SMO sign-up, each with the person's role there and, for a PI, the department."""
    raw_hospitals = (profile or {}).get('hospitals')
    roles = {'pi': 'PI', 'research team': 'Research Team', 'crc': 'Research Team',
             'administrative': 'Administrative'}
    hospital_types = {'private': 'Private', 'government': 'Government'}
    if not isinstance(raw_hospitals, list) or not raw_hospitals:
        raise HTTPException(
            400, 'Add at least one hospital or clinical trial site managed by the SMO')
    hospitals = []
    for hospital in raw_hospitals:
        if not isinstance(hospital, dict):
            raise HTTPException(400, 'Each SMO hospital entry must be an object')
        text = {key: str(hospital.get(key) or '').strip()
                for key in ('name', 'address', 'type', 'role', 'department', 'google_place_id')}
        if not text['name'] or not text['address']:
            raise HTTPException(400, 'Hospital / site name and location are required')
        if text['type'].lower() not in hospital_types:
            raise HTTPException(400, 'Select a hospital type: Private or Government')
        if text['role'].lower() not in roles:
            raise HTTPException(
                400, 'Select a hospital role: PI, Research Team, or Administrative')
        row = {'name': text['name'], 'address': text['address'],
               'type': hospital_types[text['type'].lower()], 'role': roles[text['role'].lower()]}
        if row['role'] == 'PI' and (text['department'] or hospital.get('department_is_custom')):
            row['department'] = text['department']
            if hospital.get('department_is_custom'):
                row['department_is_custom'] = True
        if google_places.PLACE_ID_RE.fullmatch(text['google_place_id']):
            row['google_place_id'] = text['google_place_id']
            row['address_source'] = 'google_places'
        hospitals.append(row)
    return hospitals


async def _settle_typed_department(entry: Dict) -> None:
    """Check a typed ("Others Specify") department; one already in everyone's list is used as listed."""
    if not entry.get('department_is_custom'):
        entry.pop('department_is_custom', None)
        return
    typed = str(entry.get('department') or '').strip()
    if typed.lower() == 'others specify':
        typed = ''
    if len(typed) < 2 or len(typed) > 120:
        raise HTTPException(400, 'Specify a department between 2 and 120 characters')
    if not master_data.value_key(typed):
        raise HTTPException(400, 'Specify a department using letters')
    # Already in everyone's list, typed another way ("cardiology"): use that entry, nothing to review.
    listed = await master_data.listed_value(db, 'department', typed)
    entry['department'] = listed or typed
    if listed:
        entry.pop('department_is_custom', None)
    else:
        entry['department_is_custom'] = True


def _code_fields(channel: str, code: str) -> dict:
    """A new code starts its own time and its own wrong tries."""
    return {
        f'{channel}_otp_hash': pwd_ctx.hash(code),
        f'{channel}_code_expires_at': now() + timedelta(minutes=otp_service.OTP_TTL_MIN),
        f'{channel}_attempts': 0,
    }


def _registration_deadline() -> datetime:
    return now() + timedelta(minutes=REGISTER_SESSION_TTL_MIN)


@api.post('/auth/register/start')
async def register_start(body: RegisterStartIn, request: Request):
    await _enforce_signup_rate_limit(request, 'signup-start')
    full_name = ' '.join(body.full_name.split())
    if not any(ch.isalpha() for ch in full_name) or len(full_name) > 120:
        raise HTTPException(400, 'Full name is required')
    if len(body.organization or '') > 200:
        raise HTTPException(400, 'The organization name is too long. Use up to 200 characters.')
    if not _text_fits(body.profile):
        raise HTTPException(400, 'One of the answers is too long. Use up to 500 characters.')
    if body.password:
        _require_strong_password(body.password)
    invitation = None
    if body.invite_token:
        invitation = await _find_invitation_by_code(body.invite_token)
        if not invitation:
            raise HTTPException(404, 'Invitation not found')
        status = _invitation_status(invitation)
        if status != 'pending':
            raise HTTPException(
                400, f'This invitation is {status} and can no longer be used')

    registration_entity_role = invitation.get('role') if invitation else body.role
    effective_role = registration_entity_role
    if not invitation and registration_entity_role in ('site', 'smo'):
        # An SMO user has a role at each hospital; the account opens as the first of
        # PI, Research Team, Administrative that they hold anywhere.
        smo_hospitals = _smo_hospitals(body.profile) if registration_entity_role == 'smo' else []
        selected_organization_role = (
            min((h['role'] for h in smo_hospitals), key=SMO_ROLES.index) if smo_hospitals
            else str((body.profile or {}).get('role') or '').strip()).lower()
        if selected_organization_role == 'pi':
            effective_role = 'pi'
        elif selected_organization_role in ('research team', 'crc'):
            effective_role = 'crc'
        elif selected_organization_role in ('administrative', 'administrator', 'admin'):
            effective_role = registration_entity_role
        else:
            raise HTTPException(
                400,
                f'Select PI, Research Team, or Administrative for '
                f'{registration_entity_role.upper()} registration',
            )
    if effective_role == 'admin':
        raise HTTPException(403, 'This role cannot self-register')
    # Possession of the emailed invitation code establishes the invited email.
    # Invited users therefore verify only the phone number they enter during
    # registration; normal self-registration keeps its role-based channels.
    channels = ['phone'] if invitation else required_channels(effective_role)
    email = normalize_email(body.email)
    phone = normalize_phone(body.phone)
    organization = ' '.join((body.organization or '').split()) or None
    if effective_role == 'patient':
        organization = None   # only a study team's invitation puts a patient with a hospital
    if invitation:
        invited_email = (invitation.get('email') or '').lower().strip() or None
        if invited_email and email and invited_email != email:
            raise HTTPException(400, 'Email must match the invitation')
        email = invited_email or email
        invited_phone = invitation.get('phone')
        if effective_role == 'patient' and invited_phone and not _same_phone(invited_phone, phone):
            raise HTTPException(400, f'Use the phone number your study team has for you, ending {str(invited_phone)[-4:]}. '
                                     'If it has changed, ask them to send a new invitation.')
        organization = (invitation.get('org') or '').strip() or None
    elif email:
        email = _real_email(email)

    profile = normalize_registration_profile(effective_role, body.profile)
    if effective_role == 'pi':
        await _settle_typed_department(profile)
    else:
        profile.pop('department_is_custom', None)
        if registration_entity_role == 'site':
            profile.pop('department', None)  # asked only of a PI
    if not invitation and registration_entity_role == 'smo':
        for hospital in smo_hospitals:
            await _settle_typed_department(hospital)
        profile['hospitals'] = smo_hospitals
        profile['role'] = min((h['role'] for h in smo_hospitals), key=SMO_ROLES.index)
        # Team lists show one department per person: the first one entered.
        first = next((h for h in smo_hospitals if h.get('department')), None)
        if first:
            profile['department'] = first['department']
            if first.get('department_is_custom'):
                profile['department_is_custom'] = True

    if 'email' in channels and not email:
        raise HTTPException(400, 'Email is required for this role')
    if 'phone' in channels and not phone:
        raise HTTPException(400, 'Phone number is required')
    previous = None
    for field, value, taken in (('email', email, 'Email already registered'),
                                ('phone', phone, 'Phone number already registered')):
        holder = await db.users.find_one({field: value}) if value else None
        if not holder or (previous and holder['id'] == previous['id']):
            continue
        if invitation and _can_be_invited_back(holder) and not previous:
            previous = holder   # removed from their organization earlier, and now invited again
            continue
        if invitation and effective_role == 'patient' and holder.get('role') == 'patient':
            raise HTTPException(409, 'You already have an account. Sign in, and this invitation is on your home screen.')
        raise HTTPException(400, taken)

    creates_organization = effective_role != 'patient' and bool(
        not invitation or invitation.get('creates_organization'))
    organization_record = None
    if creates_organization:
        if not organization:
            raise HTTPException(
                400, 'Organization name is required when registering an organization')
        google_place_id = str(
            profile.get('googlePlaceId') or profile.get('google_place_id') or '').strip()
        if google_place_id and not google_places.PLACE_ID_RE.fullmatch(google_place_id):
            raise HTTPException(400, 'Invalid Google Place ID')
        organization_record = await find_existing_organization(
            organization, google_place_id)
        if organization_record:
            raise HTTPException(
                409,
                'This organization is already registered. '
                'Ask its administrator to invite you.',
            )
    elif invitation:
        organization_record = await _invitation_organization(invitation)
        if (organization_record or {}).get('status') == 'suspended':
            raise HTTPException(403, 'This organization is suspended, so nobody can join it now.')
        if not organization_record and effective_role != 'patient':
            raise HTTPException(*((409, 'The organization attached to this invitation is unavailable') if organization
                                  else (400, 'This invitation is not linked to an organization')))
        organization = (organization_record or {}).get('name')

    # Throttle per identifier before we generate or send anything.
    for target in filter(None, (phone, email)):
        await _enforce_resend_wait(target)
    if phone:
        await _enforce_rate_limit(phone)
    if email:
        await _enforce_rate_limit(email)

    # Going back to the form and on again does not give new resends for the same phone or email.
    resend_counts = {ch: 0 for ch in channels}
    for ch, target in (('phone', phone), ('email', email)):
        if ch in channels:
            async for earlier in db.pending_registrations.find({ch: target}, {'resend_counts': 1}):
                resend_counts[ch] = max(resend_counts[ch], int((earlier.get('resend_counts') or {}).get(ch, 0)))
            if resend_counts[ch] >= OTP_MAX_RESENDS:
                resend_counts[ch] = 0  # the wait after the last one is over, or it would have been refused above

    # Drop any earlier in-flight attempt for these identifiers so they can't pile up.
    await db.pending_registrations.delete_many({'$or': [
        *([{'phone': phone}] if phone else []),
        *([{'email': email}] if email else []),
    ]})

    # Hash the three security-question answers (design step 3), storing only hashes.
    sec_qs = []
    for q in (body.security_questions or []):
        question = (q.get('question') or '').strip()
        answer = (q.get('answer') or '').strip().lower()
        if question and answer:
            sec_qs.append({'question': question, 'answer_hash': pwd_ctx.hash(answer)})

    rid = str(uuid.uuid4())
    doc = {
        'id': rid,
        'full_name': full_name,
        'role': effective_role,
        'email': email,
        'phone': phone,
        'organization': organization,
        # Password may be set now (legacy callers) or later via /register/complete.
        'hashed_password': pwd_ctx.hash(body.password) if body.password else None,
        'security_question': body.security_question or (sec_qs[0]['question'] if sec_qs else ''),
        'security_answer_hash': (pwd_ctx.hash(body.security_answer.lower()) if body.security_answer
                                 else (sec_qs[0]['answer_hash'] if sec_qs else '')),
        'security_questions': sec_qs,
        'security_questions_completed': bool(sec_qs),
        'profile': profile,
        'channels': channels,
        # The person who sent the invitation knows its code too, so using it proves nothing about the mailbox.
        # The owner confirms the email from their profile.
        'email_verified': False,
        'phone_verified': False,
        'send_count': len(channels),
        'resend_counts': resend_counts,
        'last_sent_at': now(),
        'created_at': now(),
        'expires_at': now() + timedelta(minutes=REGISTER_SESSION_TTL_MIN),
    }
    if body.terms_version:
        doc['terms_version'] = body.terms_version
        doc['terms_accepted_at'] = now()
    if creates_organization:
        doc['creates_organization'] = True
        doc['organization_type'] = (invitation or {}).get('organization_type') or org_type_for_role(registration_entity_role)
    if previous:
        doc['previous_user_id'] = previous['id']
    if invitation:
        doc['invitation_id'] = invitation['id']
        doc['invite_token'] = normalize_invite_code(invitation['token'])
        if invitation.get('supervising_pi_id'):
            doc['supervising_pi_id'] = invitation['supervising_pi_id']
        for place in ('site', 'sites'):
            if invitation.get(place):
                doc[place] = invitation[place]

    # Generate codes, store ONLY their hashes. The SMS goes first: if it cannot be sent nothing else
    # is sent and nothing is saved. An email that fails after it can be sent again from its own screen.
    undelivered = []
    for ch in sorted(channels, key=lambda channel: channel != 'phone'):
        target = email if ch == 'email' else phone
        assert target  # validated present above for every required channel
        code = _new_otp(ch)
        try:
            await _deliver_otp(ch, target, code, user_name=doc['full_name'], purpose='registration')
        except HTTPException:
            if ch == 'phone' or 'phone' not in channels:
                raise
            undelivered.append(ch)
            continue
        doc.update(_code_fields(ch, code))

    await db.pending_registrations.insert_one(doc)
    return {
        'registration_id': rid,
        'channels': channels,
        'email': email,
        'phone': phone,
        'expires_in': otp_service.OTP_TTL_MIN * 60,
        'resend_cooldown': OTP_RESEND_COOLDOWN_SEC,
        'undelivered': undelivered,
        'resend_counts': resend_counts,
    }

@api.post('/auth/register/verify')
async def register_verify(body: RegisterVerifyIn):
    pending = await _open_registration(body.registration_id)

    if not body.email_otp and not body.phone_otp:
        raise HTTPException(400, 'A verification code is required')

    # Channels are verified independently, one call per channel or both
    # together — a code supplied for a channel that's already verified or
    # not required is simply ignored rather than treated as an error, so the
    # phone-verify and email-verify screens can each call this with only
    # their own channel's code.
    for ch, supplied in (('email', body.email_otp), ('phone', body.phone_otp)):
        if not supplied or ch not in pending['channels'] or pending.get(f'{ch}_verified'):
            continue
        if pending.get(f'{ch}_code_expires_at', pending['expires_at']) < now():
            raise HTTPException(400, 'This code has expired. Request a new code.')
        if not await _take_attempt(db.pending_registrations, pending['id'], f'{ch}_attempts'):
            raise HTTPException(429, 'Too many incorrect attempts. Request a new code.')
        if not _otp_matches(supplied, pending.get(f'{ch}_otp_hash')):
            raise HTTPException(400, f'Incorrect {ch} verification code')
        # Kept at once: a wrong code for the other channel does not undo this one.
        verified = {f'{ch}_verified': True, 'expires_at': _registration_deadline()}
        await db.pending_registrations.update_one({'id': pending['id']}, {'$set': verified})
        await db.otp_throttle.delete_one({'_id': f"resend-wait:{pending[ch].lower()}"})
        pending.update(verified)

    if not all(pending.get(f'{ch}_verified') for ch in pending['channels']):
        # The other code was sent at the start too, so part of its time is already used.
        left = {ch: max(0, int((pending[f'{ch}_code_expires_at'] - now()).total_seconds())) for ch in pending['channels']
                if not pending.get(f'{ch}_verified') and pending.get(f'{ch}_code_expires_at')}
        # A code with no tries left has ended, however much time it had.
        left.update({ch: 0 for ch in left if pending.get(f'{ch}_attempts', 0) >= OTP_MAX_VERIFY_ATTEMPTS})
        waits = {ch: await _resend_wait_left(pending[ch]) for ch in pending['channels'] if not pending.get(f'{ch}_verified')}
        return {'verified': False, 'channels': pending['channels'], 'code_expires_in': left,
                'resend_counts': pending.get('resend_counts') or {}, 'resend_wait': waits,
                'email_verified': pending.get('email_verified', False),
                'phone_verified': pending.get('phone_verified', False)}

    # All channels verified. In the design flow the password isn't set yet — keep the
    # pending record and let /register/complete create the account. Legacy callers that
    # supplied a password at /start are finalized immediately here.
    if not pending.get('hashed_password'):
        await _still_possible(pending)
        await db.pending_registrations.update_one(
            {'id': pending['id']},
            {'$set': {'fully_verified': True, 'expires_at': _registration_deadline()}},
        )
        return {'verified': True, 'pending_password': True}

    session = await _complete_registration(pending)
    return {'verified': True, **session}

@api.post('/auth/register/complete')
async def register_complete(body: RegisterCompleteIn):
    """Final step of the design flow: set the password on an already-verified pending
    registration and create the account."""
    done = await db.pending_registrations.find_one(
        {'id': body.registration_id, 'completed_user_id': {'$exists': True}, 'expires_at': {'$gt': now()}})
    if done:
        # The account was made but the answer did not reach the phone: the same password opens it.
        user = await db.users.find_one({'id': done['completed_user_id']})
        if user and not _account_closed(user) and pwd_ctx.verify(body.password, user['hashed_password']):
            refresh, session = await issue_refresh_token(user['id'], user['role'])
            return {'verified': True, 'access_token': make_token(user['id'], user['role'], 'access', session['family_id']),
                    'refresh_token': refresh, 'user': serialize(user)}
    pending = await _open_registration(body.registration_id)
    if not all(pending.get(f'{ch}_verified') for ch in pending['channels']):
        raise HTTPException(400, 'Please verify your contact details before setting a password.')
    if not pending.get('security_questions_completed'):
        raise HTTPException(400, 'Please complete your security questions before setting a password.')
    _require_strong_password(body.password)
    pending['hashed_password'] = pwd_ctx.hash(body.password)
    session = await _complete_registration(pending)
    return {'verified': True, **session}


@api.post('/auth/register/security-questions')
async def register_security_questions(body: RegisterSecurityQuestionsIn):
    """Save recovery questions after phone/email verification, for every
    registration path (invited or self-registered)."""
    pending = await _open_registration(body.registration_id)
    if not pending.get('fully_verified'):
        raise HTTPException(400, 'Please verify your phone number before setting security questions.')
    await _still_possible(pending)
    if len(body.security_questions) != 3:
        raise HTTPException(400, 'Please answer all three security questions')

    questions = []
    seen = set()
    for item in body.security_questions:
        question = str(item.get('question') or '').strip()
        answer = str(item.get('answer') or '').strip().lower()
        if not question or not answer:
            raise HTTPException(400, 'Please answer all three security questions')
        normalized_question = question.casefold()
        if normalized_question in seen:
            raise HTTPException(400, 'Please select three different security questions')
        seen.add(normalized_question)
        questions.append({
            'question': question,
            'answer_hash': pwd_ctx.hash(answer),
        })

    await db.pending_registrations.update_one(
        {'id': pending['id']},
        {'$set': {
            'security_question': questions[0]['question'],
            'security_answer_hash': questions[0]['answer_hash'],
            'security_questions': questions,
            'security_questions_completed': True,
            'expires_at': _registration_deadline(),
        }},
    )
    return {'ok': True}

@api.post('/auth/register/ask-administrator')
async def register_ask_administrator(body: RegisterAskIn, request: Request):
    """A sign-up that cannot finish asks the people who can help: the administrators of the organization that is already
    registered, or whoever sent the invitation that ended. Their addresses are not given out; they get a notice."""
    await _enforce_client_rate(request, 'ask-administrator', 10, 'Too many requests. Please wait a minute.')
    pending = await _open_registration(body.registration_id)
    if not pending.get('fully_verified'):
        raise HTTPException(400, 'Please verify your phone number or email first.')
    invitation = await db.invitations.find_one({'id': pending['invitation_id']}, {'_id': 0}) \
        if pending.get('invitation_id') else None
    organization = await _invitation_organization(invitation) if invitation else await find_existing_organization(
        pending.get('organization'), (pending.get('profile') or {}).get('googlePlaceId'))
    if invitation and _invitation_status(invitation) == 'pending' or not (invitation or organization):
        raise HTTPException(409, 'You can still finish signing up.')
    people = []
    if invitation:
        sender = await db.users.find_one({'id': invitation.get('invited_by')}, PUBLIC_USER)
        people = [sender['id']] if sender and not _account_closed(sender) else []
    patient = pending.get('role') == 'patient'
    if not people and organization and not patient:
        people = [u['id'] for u in await db.users.find(
            {'organization': organization['name'], 'org_admin': True}, PUBLIC_USER).to_list(20) if not _account_closed(u)]
    if not people:
        raise HTTPException(404, 'We could not reach an administrator. Please contact support.')
    name = organization['name'] if organization else (invitation or {}).get('org') or 'your organization'
    who = f"{pending.get('full_name')} ({pending.get('email') or pending.get('phone')})"
    for person in people:
        await notify_service.deliver(
            db, person, code='S23', title='Asking for a new invitation' if invitation else 'Asking to join',
            body=(f'{who} could not finish signing up because the invitation ended. Send a new invitation if they should join.'
                  if invitation else f'{who} tried to register {name}. Invite them if they work with you.'),
            push_body='Someone is asking for an invitation.', kind='join_request', key=f"ask:{pending['id']}",
            route='/(app)/clinical/patients' if patient else '/(app)/clinical/team')
    return {'ok': True, 'organization': name}


@api.post('/auth/register/resend')
async def register_resend(body: RegisterResendIn):
    pending = await _open_registration(body.registration_id)
    if body.channel not in pending['channels']:
        raise HTTPException(400, 'Channel not used for this registration')
    if pending.get(f'{body.channel}_verified'):
        raise HTTPException(400, f"This {'email' if body.channel == 'email' else 'phone number'} is already verified.")

    last_sent = pending.get('last_sent_at')
    # A code that never went out can be sent at once.
    if last_sent and pending.get(f'{body.channel}_code_expires_at') and (now() - last_sent).total_seconds() < OTP_RESEND_COOLDOWN_SEC:
        wait = OTP_RESEND_COOLDOWN_SEC - int((now() - last_sent).total_seconds())
        raise HTTPException(429, f'Please wait {wait}s before requesting another code.')
    target = pending['email'] if body.channel == 'email' else pending['phone']
    await _enforce_resend_wait(target)
    used = int((pending.get('resend_counts') or {}).get(body.channel, 0))
    used = 1 if used >= OTP_MAX_RESENDS else used + 1  # the wait is over: a new set of resends
    await _enforce_rate_limit(target)

    code = _new_otp(body.channel)
    await _deliver_otp(
        body.channel,
        target,
        code,
        user_name=pending.get('full_name') or '',
        purpose='registration',
    )
    await db.pending_registrations.update_one(
        {'id': pending['id']},
        {'$set': {**_code_fields(body.channel, code),
                  'last_sent_at': now(),
                  'expires_at': _registration_deadline(),
                  f'resend_counts.{body.channel}': used},
         '$inc': {'send_count': 1}},
    )
    wait = OTP_RESEND_WAIT_SEC if used >= OTP_MAX_RESENDS else 0
    if wait:
        await db.otp_throttle.update_one({'_id': f'resend-wait:{target.lower()}'}, {
            '$set': {'expires_at': now() + timedelta(seconds=wait)}}, upsert=True)
    return {'ok': True, 'resend_cooldown': OTP_RESEND_COOLDOWN_SEC,
            'resend_count': used, 'resend_wait': wait,
            'resend_limit': OTP_MAX_RESENDS, 'expires_in': otp_service.OTP_TTL_MIN * 60}

# ── Contact change (email / phone) with OTP verification ─────────────────────
# Reuses the registration OTP machinery (_deliver_otp / _otp_matches /
# _enforce_rate_limit / DEV_OTP_MODE). A single pending change per user lives in
# `pending_contact_changes`; a new /start replaces any earlier one, and rows
# auto-expire via the TTL index on `expires_at` (see _ensure_indexes).

async def _contact_value_taken(field: str, value: str, user_id: str) -> bool:
    return bool(await db.users.find_one({field: value, 'id': {'$ne': user_id}}))

@api.post('/auth/change-contact/start')
async def change_contact_start(body: ChangeContactStartIn, request: Request, user=Depends(current_user)):
    field = body.field
    value = (body.value or '').strip()
    if field == 'email':
        value = _real_email(value)
    elif not value:
        raise HTTPException(400, 'Please enter a valid phone number.')
    unchanged = value == user.get('email') if field == 'email' else _same_phone(value, user.get('phone'))
    if not unchanged:
        # Someone holding an unlocked phone must not be able to take the account over.
        await _take_login_try(f'contact-change:{user["id"]}@', request)
        full = await db.users.find_one({'id': user['id']}, {'hashed_password': 1})
        if not body.current_password or not pwd_ctx.verify(body.current_password, full['hashed_password']):
            raise HTTPException(400, 'Your current password is incorrect.' if body.current_password
                                else 'Enter your current password to change this.')
        await _clear_login_tries(f'contact-change:{user["id"]}@')
    if await _contact_value_taken(field, value, user['id']):
        raise HTTPException(409, f'That {field} is already in use by another account.')

    await _enforce_rate_limit(value)
    # Single pending change per user — a new start supersedes the old one.
    await db.pending_contact_changes.delete_many({'user_id': user['id']})

    code = _new_otp(field, 'contact_change')
    doc = {
        'id': str(uuid.uuid4()),
        'user_id': user['id'],
        'field': field,
        'value': value,
        'channel': field,   # email -> email channel, phone -> sms channel
        'otp_hash': pwd_ctx.hash(code),
        'attempts': 0,
        'created_at': now(),
        'expires_at': now() + timedelta(minutes=otp_service.OTP_TTL_MIN),
    }
    # Deliver first — if the send fails we raise and persist nothing.
    await _deliver_otp(
        field,
        value,
        code,
        user_name=user.get('full_name') or '',
        purpose='contact_change',
    )
    await db.pending_contact_changes.insert_one(doc)
    return {'field': field, 'value': value, 'channel': field,
            'expires_in': otp_service.OTP_TTL_MIN * 60}

async def _patient_contact_changed(user: dict, field: str, value: str) -> None:
    """A patient's new phone or email goes into their study records too, and their study team is told."""
    mine = {'$or': [{'user_id': user['id']}, *([{'user_id': None, 'email': user['email']}] if user.get('email') else [])]}
    for patient in await db.patients.find(mine, {'_id': 0}).to_list(50):
        await db.patients.update_one({'id': patient['id']}, {'$set': {field: value}})
        what = 'Phone number' if field == 'phone' else 'Email'
        await write_audit(user, 'patient.contact_change', 'Changed their own contact details', target_id=patient['id'],
                          patient_id=patient['id'], trial_id=patient.get('trial_id'),
                          diff=[{'what': what, 'from': str(patient.get(field) or ''), 'to': value, 'private': True}])
        for uid in brief_notices.unique([patient.get('pi_id'), patient.get('crc_id')]):
            try:
                await notify_service.deliver(
                    db, uid, code='S22', title='Contact details changed',
                    body=f'{brief_notices.staff_name(patient)} changed their {what.lower()}.',
                    push_body=f'{brief_notices.subject(patient)} changed their contact details.', push=False,
                    route='/(app)/clinical/brief-patient' if patient.get('brief') else None,
                    params={'id': patient['id']} if patient.get('brief') else None,
                    extra={'patient_id': patient['id'], 'trial_id': patient.get('trial_id')})
            except Exception:
                logging.exception('Notice about changed contact details failed')


@api.post('/auth/change-contact/verify')
async def change_contact_verify(body: ChangeContactVerifyIn, user=Depends(current_user)):
    pending = await db.pending_contact_changes.find_one({'user_id': user['id']})
    if not pending:
        raise HTTPException(404, 'No pending contact change. Please start again.')
    if pending['expires_at'] < now():
        await db.pending_contact_changes.delete_one({'id': pending['id']})
        raise HTTPException(400, 'Your verification code expired. Please start again.')
    if not await _take_attempt(db.pending_contact_changes, pending['id'], 'attempts'):
        await db.pending_contact_changes.delete_one({'id': pending['id']})
        raise HTTPException(429, 'Too many incorrect attempts. Please start again.')
    if not _otp_matches(body.code, pending.get('otp_hash')):
        raise HTTPException(400, 'Incorrect verification code')

    field, value = pending['field'], pending['value']
    # Re-check uniqueness at commit time (another account may have taken it since).
    if await _contact_value_taken(field, value, user['id']):
        await db.pending_contact_changes.delete_one({'id': pending['id']})
        raise HTTPException(409, f'That {field} is already in use by another account.')

    await db.users.update_one(
        {'id': user['id']},
        {'$set': {field: value, f'{field}_verified': True}})
    await db.pending_contact_changes.delete_one({'id': pending['id']})
    await write_audit(user, 'contact.change', f'Changed {field} to {value}',
                      target_id=user['id'], field=field)
    if user.get('role') == 'patient':
        await _patient_contact_changed(user, field, value)
    fresh = await db.users.find_one(
        {'id': user['id']}, PUBLIC_USER)
    return {'ok': True, 'field': field, 'value': value, 'user': serialize(fresh)}

# ── Trials ───────────────────────────────────────────────────────────────────
def _protocol_details(doc: dict) -> dict:
    indications = doc.get('indications') or []
    if not indications and doc.get('condition'):
        indications = [part.strip() for part in doc['condition'].split(',')
                       if part.strip()]
    return {
        'ctri_number': doc.get('ctri_number') or '',
        'title': doc.get('title') or '',
        'phase': doc.get('phase') or '',
        'indications': indications,
        'drug': doc.get('drug') or '',
        'duration': doc.get('duration') or '',
        'target_enrollment': doc.get('target_enrollment'),
        'total_visits': doc.get('total_visits'),
        'status': doc.get('status') or 'active',
    }


@api.get('/protocols/lookup/{protocol_id}',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'smo', 'site'))])
async def lookup_protocol(protocol_id: str, user=Depends(current_user)):
    """Resolve a protocol without exposing another sponsor's private studies."""
    await _may_add_trials(user)        # the first step of Add Trial: said here, before anything is typed or paid for
    key = protocol_id.strip()
    if not key:
        raise HTTPException(400, 'Protocol ID is required')
    same = await _same_protocol(user, key)      # the organization already has this trial: the page says so
    registry = await db.protocol_registry.find_one(
        {'protocol_id': {'$regex': f'^{re.escape(key)}$', '$options': 'i'}},
        {'_id': 0})
    if registry:
        return {'existing': same, 'found': True, 'protocol_id': registry.get('protocol_id', key),
                'source': 'registry', 'details': _protocol_details(registry)}

    candidates = await db.trials.find(
        {'protocol_id': {'$regex': f'^{re.escape(key)}$', '$options': 'i'}},
        {'_id': 0}).to_list(50)
    for trial in candidates:
        if await _can_access_trial(user, trial):
            details = _protocol_details(trial)
            if details['total_visits'] is None:
                details['total_visits'] = await db.visits.count_documents(
                    {'trial_id': trial['id']})
            return {'existing': same, 'found': True, 'protocol_id': trial['protocol_id'],
                    'source': 'organization', 'details': details}
    return {'existing': same, 'found': False, 'protocol_id': key, 'source': None, 'details': None}


@api.get('/protocols/lookup',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'smo', 'site'))])
async def lookup_protocol_query(
    protocol_id: str = Query(..., min_length=1),
    user=Depends(current_user),
):
    """Query-parameter form used by the Add Trial UI.

    Keep the original path-parameter endpoint for backwards compatibility;
    both forms deliberately execute the same scoped lookup.
    """
    return await lookup_protocol(protocol_id, user)


def raise_extraction_unavailable(detail: str | None = None) -> None:
    """No extraction provider is configured (UCTSM_EXTRACTION_PROVIDER plus
    its API key). Upload validation still runs first, so callers keep the
    same contract; the sponsor falls back to entering the schedule manually.
    """
    raise HTTPException(
        503, detail or 'Automatic protocol extraction is not configured on this '
                       'server. Enter the trial details and schedule manually.')


def _extraction_pages(data: bytes, *, is_text: bool):
    from app.extraction.documents import pages_from_pdf, pages_from_text
    if is_text:
        return pages_from_text(data.decode('utf-8-sig'))
    try:
        return pages_from_pdf(data)
    except Exception as exc:  # noqa: BLE001 - any parser failure is a bad upload
        raise ValueError(f'The uploaded PDF could not be read: {exc}') from exc


def _extraction_details(metadata) -> dict:
    """The Add Trial form's details, in the legacy ExtractedTrialDetails shape."""
    details = pe.ExtractedTrialDetails.model_validate(metadata.model_dump()).model_dump()
    details['status'] = (
        details.get('status') if details.get('status') in
        ('active', 'completed', 'terminated') else 'active')
    return details


def _extraction_table_preview(result) -> dict:
    """Schedule preview plus the accountability ledgers (source coverage and
    statement dispositions, shape ``uctsm-extraction-accountability.v1``) so
    the review screen can show what was read, skipped and left uncompiled."""
    from app.domain.schedule.projection import project_schedule
    accountability = getattr(result, 'accountability', None)
    if result.schedule is None:
        return {'schedule': None, 'projections': [],
                'issues': [item.model_dump(mode='json') for item in result.issues],
                'accountability': accountability}
    schedule = result.schedule.model_copy(deep=True)
    schedule.validation_issues = result.issues
    return {'schedule': schedule.model_dump(mode='json'),
            'projections': [item.model_dump(mode='json') for item in project_schedule(schedule)],
            'issues': [item.model_dump(mode='json') for item in result.issues],
            'accountability': accountability}


def _extraction_verification(result) -> dict:
    summary = (getattr(result, 'accountability', None) or {}).get('summary') or {}
    return {
        'status': 'needs_review' if result.issues or summary.get('complete') is False else 'ok',
        'confidence': None,
        'refinement_count': 0,
        'issues': [item.message for item in result.issues],
        'accuracy': None,
        # Never "complete" while any page is unread or a statement uncompiled.
        'coverage_status': summary.get('coverage_status'),
        'uncompiled_statements': summary.get('uncompiled_statements'),
    }


def _identity_org_uuid_for(organization: dict | None) -> uuid.UUID:
    if not organization or not organization.get('id'):
        raise HTTPException(403, 'No organization context is available')
    return identity_runtime.organization_uuid(organization['id'])


async def _gate_protocol_upload(
    data: bytes, filename: str, content_type: str, user: dict, *, is_text: bool,
    trial_id: str | None = None, trial_record_ids: list[str] | None = None,
    expected_protocol_id: str | None = None, stage: str = 'UPLOAD',
):
    """The protocol identity gate (P2). Runs AFTER file/MIME/size validation and
    BEFORE any model call:

        binary hash -> page text -> normalized-text fingerprint -> cited identity
        -> deterministic classification -> (quarantine 409 | return the identity)

    A MISMATCH or UNCERTAIN upload is stored privately for review, never
    attached to a trial or protocol, and never reaches a model. Provider
    availability is deliberately not consulted here.

    Returns ``(identity, pages)``; raises 409 ``PROTOCOL_IDENTITY_BLOCKED``.
    """
    try:
        pages = await run_in_threadpool(_extraction_pages, data, is_text=is_text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    organization = await find_organization_by_name(user.get('organization'))
    organization_id = _identity_org_uuid_for(organization)
    service = await run_in_threadpool(identity_runtime.service)
    claims = identity_runtime.expected_claims(
        submitted=expected_protocol_id, filename=filename or '',
        trial_record_ids=trial_record_ids)
    identity = await run_in_threadpool(
        lambda: service.assess(
            organization_id=organization_id, owner_user_id=user['id'],
            filename=filename or 'protocol.pdf', content_type=content_type,
            size_bytes=len(data), binary_sha256=hashlib.sha256(data).hexdigest(),
            pages=identity_runtime.pages_input(pages), expected=claims, trial_id=trial_id,
            stage=stage))
    if identity.blocked:
        key = f'protocol-identity/{identity.id}.{"txt" if is_text else "pdf"}'
        await file_storage.get_storage().save(
            key, data, 'text/plain' if is_text else 'application/pdf')
        identity = await run_in_threadpool(service.attach_storage, identity, key)
        await write_audit(
            user, 'protocol.identity_quarantined',
            f'{identity.effective_classification.value} '
            f'({", ".join(identity_runtime.identity_view(identity)["issue_codes"])}) for '
            f'{filename or "protocol document"}', target_id=str(identity.id),
            **({'trial_id': trial_id} if trial_id else {}))
        raise HTTPException(409, detail=identity_runtime.blocked_detail(identity))
    return identity, pages


def _extraction_payload(extraction, details: dict, storage_key: str, document_hash: str) -> dict:
    """The durable, reusable form of one full extraction (every schedule option)."""
    options = []
    for option, result in extraction.results:
        schedule_dict = result.schedule.model_dump(mode='json') if result.schedule else None
        options.append({
            'option': option,
            'native_schedule': schedule_dict,
            'native_issues': [item.model_dump(mode='json') for item in result.issues],
            'native_accountability': result.accountability,
            'visit_count': len(schedule_dict.get('events', [])) if schedule_dict else 0,
            'preview': _extraction_table_preview(result),
            'verification': _extraction_verification(result),
        })
    return {'details': details, 'options': options, 'pdf_storage_key': storage_key,
            'pdf_document_hash': document_hash}


async def _materialize_drafts(
    payload: dict, filename: str, owner_user_id: str, identity, *, trial_id: str | None,
) -> tuple[dict, list[dict]]:
    """Cache each schedule option of a (new or reused) result as a 2-hour,
    user-scoped draft carrying the identity it was verified under. No model call."""
    created_at = now()
    await db.protocol_extractions.delete_many({'expires_at': {'$lte': created_at}})
    entries = []
    for item in payload['options']:
        option = item.get('option')
        document = {
            'id': str(uuid.uuid4()),
            'user_id': owner_user_id,
            'file_name': filename or 'protocol.pdf',
            'details': payload['details'],
            'native_schedule': item['native_schedule'],
            'native_issues': item['native_issues'],
            'native_accountability': item['native_accountability'],
            'pdf_storage_key': payload['pdf_storage_key'],
            'pdf_document_hash': payload['pdf_document_hash'],
            'option_id': option['id'] if option else '',
            'option_label': option['label'] if option else '',
            'option_description': (option.get('description') or '') if option else '',
            'identity_id': str(identity.id),
            'identity_classification': identity.effective_classification.value,
            'created_at': created_at,
            'expires_at': created_at + timedelta(hours=2),
        }
        effective_trial = trial_id or identity.trial_id
        if effective_trial:
            document['trial_id'] = effective_trial
        await db.protocol_extractions.insert_one(dict(document))
        entries.append({
            'document': document, 'option': option, 'visit_count': item['visit_count'],
            'preview': item['preview'], 'verification': item['verification'],
        })
    return payload['details'], entries


async def _extract_for_identity(
    data: bytes, pages, filename: str, user: dict, identity, *, is_text: bool,
    trial_id: str | None = None, owner_user_id: str | None = None,
) -> tuple[dict, list[dict], bool]:
    """Full extraction for a document that PASSED the identity gate, or reuse of
    a stored compatible result. Returns ``(details, entries, reused)``.

    Exactly one model run exists per (organization, document content, engine
    signature): the claim is storage-enforced. Another request for the same
    content gets the stored result, or 409 ``EXTRACTION_IN_PROGRESS``.
    """
    from app.extraction import runner as extraction_runner
    from app.extraction.llm_client import ExtractionModelError, ExtractionNotConfigured
    from app.extraction.artifacts import StorageArtifactStore

    signature = extraction_runner.engine_signature()
    if signature is None:
        raise_extraction_unavailable()
    service = await run_in_threadpool(identity_runtime.service)
    plan = await run_in_threadpool(service.begin_extraction, identity, signature)
    owner = owner_user_id or user['id']
    if plan.kind == 'BLOCKED':  # pragma: no cover - the caller already gated
        raise HTTPException(409, detail=identity_runtime.blocked_detail(identity))
    if plan.kind == 'IN_PROGRESS':
        raise HTTPException(409, detail={
            'code': 'EXTRACTION_IN_PROGRESS', 'workflow_state': 'EXTRACTION_IN_PROGRESS',
            'message': 'This protocol is already being extracted. Try again shortly; '
                       'the result will be reused.',
            'identity': identity_runtime.identity_view(identity)})
    if plan.kind == 'REUSE' and plan.result is not None:
        details, entries = await _materialize_drafts(
            plan.result.payload, filename, owner, identity, trial_id=trial_id)
        return details, entries, True

    document_hash = hashlib.sha256(data).hexdigest()
    try:
        # Blocking model calls; offloaded so a multi-minute read does not
        # stall this process's event loop. Every model call is stored as an
        # artifact keyed by this document's hash, so re-uploading the same
        # file after a failure resumes instead of repeating completed calls.
        extraction = await run_in_threadpool(
            extraction_runner.extract_protocol, pages,
            pdf_bytes=None if is_text else data, document_hash=document_hash,
            schedule_name=filename or 'Schedule of Assessments',
            artifacts=StorageArtifactStore(file_storage.get_storage()),
        )
        if not extraction.results:
            raise HTTPException(502, 'Could not analyse protocol: no schedule could be extracted')
        if not any(result.schedule is not None and result.schedule.events
                   for _, result in extraction.results):
            # Never an empty-success draft (AT-20): completed reads are kept as
            # artifacts, so uploading the same file again resumes.
            coverage = (extraction.results[0][1].accountability or {}).get('summary') or {}
            raise HTTPException(
                502, 'Could not analyse protocol: no visit could be extracted '
                     f'(source coverage {coverage.get("coverage_status") or "unknown"}). '
                     'Completed reading is kept; upload the same file again to resume.')
        # The document is kept so the protocol version built at consume time
        # points at a real, auditable file (native_import.py).
        storage_key = f'protocol-uploads/{uuid.uuid4()}.{"txt" if is_text else "pdf"}'
        await file_storage.get_storage().save(
            storage_key, data, 'text/plain' if is_text else 'application/pdf')
        payload = _extraction_payload(
            extraction, _extraction_details(extraction.details), storage_key, document_hash)
        await run_in_threadpool(
            lambda: service.complete_extraction(plan, signature=signature, payload=payload))
    except ExtractionNotConfigured as exc:
        await run_in_threadpool(service.fail_extraction, plan, str(exc))
        raise_extraction_unavailable(f'Protocol extraction is not configured: {exc}')
    except (ExtractionModelError, ValueError) as exc:
        await run_in_threadpool(service.fail_extraction, plan, str(exc))
        raise HTTPException(502, f'Could not analyse protocol: {exc}') from exc
    except BaseException as exc:
        await run_in_threadpool(service.fail_extraction, plan, f'{type(exc).__name__}: {exc}')
        raise
    details, entries = await _materialize_drafts(
        payload, filename, owner, identity, trial_id=trial_id)
    return details, entries, False


async def _run_protocol_extraction(data: bytes, filename: str, user: dict, *,
                                   is_text: bool = False,
                                   trial_id: str | None = None,
                                   content_type: str | None = None,
                                   trial_record_ids: list[str] | None = None,
                                   expected_protocol_id: str | None = None,
                                   ) -> tuple[dict, list[dict], dict]:
    """Gate one uploaded protocol, then read it with the fact reader +
    deterministic compiler (app/extraction/) - or reuse a stored result - and
    cache every schedule option as a 2-hour protocol_extractions draft.

    Returns the trial details, one entry per schedule option carrying the
    stored draft document and its API preview, and the identity view.
    """
    identity, pages = await _gate_protocol_upload(
        data, filename, content_type or ('text/plain' if is_text else 'application/pdf'),
        user, is_text=is_text, trial_id=trial_id, trial_record_ids=trial_record_ids,
        expected_protocol_id=expected_protocol_id)
    details, entries, reused = await _extract_for_identity(
        data, pages, filename, user, identity, is_text=is_text, trial_id=trial_id)
    view = identity_runtime.identity_view(identity, detail=True)
    view['reused_extraction'] = reused
    return details, entries, view


@api.post('/protocols/extract-details',
          dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def extract_protocol_details(file: UploadFile = File(...),
                                   expected_protocol_id: Optional[str] = Form(None),
                                   user=Depends(current_user)):
    await _require_uctsm_capability(user, authz_catalog.Capability.SCHEDULE_EXTRACT)
    content_type = (file.content_type or '').lower()
    filename = (file.filename or '').lower()
    if content_type != 'application/pdf' and not filename.endswith('.pdf'):
        raise HTTPException(400, 'Upload a PDF protocol document')
    data = await file.read(pe.MAX_PDF_BYTES + 1)
    if not data:
        raise HTTPException(400, 'The uploaded PDF is empty')
    if len(data) > pe.MAX_PDF_BYTES:
        raise HTTPException(413, 'Protocol PDF is too large (maximum 25 MB)')

    from app.extraction import runner as extraction_runner
    from app.extraction.llm_client import ExtractionModelError, ExtractionNotConfigured

    # Identity first (no model call, and independent of provider availability):
    # details of the wrong document must never pre-fill the form.
    identity, pages = await _gate_protocol_upload(
        data, file.filename or 'protocol.pdf', 'application/pdf', user, is_text=False,
        expected_protocol_id=expected_protocol_id, stage='UPLOAD')
    if not extraction_runner.engine_available():
        raise_extraction_unavailable()
    try:
        metadata = await run_in_threadpool(
            extraction_runner.extract_trial_details, pages, pdf_bytes=data)
    except ExtractionNotConfigured as exc:
        raise_extraction_unavailable(f'Protocol extraction is not configured: {exc}')
    except (ExtractionModelError, ValueError) as exc:
        raise HTTPException(502, f'Could not extract protocol details: {exc}') from exc
    details = _extraction_details(metadata)
    await write_audit(
        user, 'trial.extract_details',
        f'Extracted creation details from {file.filename or "protocol PDF"}')
    return {'details': details, 'identity': identity_runtime.identity_view(identity)}


@api.post('/protocols/extract',
          dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def extract_protocol_alias(file: UploadFile = File(...),
                                 schedule_option_id: Optional[str] = Form(None),
                                 expected_protocol_id: Optional[str] = Form(None),
                                 trial_id: Optional[str] = Form(None),
                                 user=Depends(current_user)):
    """Add Trial protocol upload: trial details plus every schedule the
    protocol prints, each compiled from cited facts and cached for 2 hours so
    the trial can consume it after creation without another model call.

    ``schedule_option_id`` is accepted for backward compatibility; every
    independent Schedule of Assessments is extracted and returned together.
    """
    await _require_uctsm_capability(user, authz_catalog.Capability.SCHEDULE_EXTRACT)
    content_type = (file.content_type or '').lower()
    filename = (file.filename or '').lower()
    is_text = content_type == 'text/plain' or filename.endswith('.txt')
    if content_type != 'application/pdf' and not filename.endswith('.pdf') and not is_text:
        raise HTTPException(400, 'Upload a PDF or UTF-8 text protocol document')
    data = await file.read(pe.MAX_PDF_BYTES + 1)
    if not data:
        raise HTTPException(400, 'The uploaded PDF is empty')
    if len(data) > pe.MAX_PDF_BYTES:
        raise HTTPException(413, 'Protocol PDF is too large (maximum 25 MB)')
    if is_text:
        try:
            if not data.decode('utf-8-sig').strip():
                raise ValueError('The uploaded text is empty')
        except UnicodeDecodeError as exc:
            raise HTTPException(400, 'Text protocols must use UTF-8 encoding') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # Uploading INTO an existing trial (re-extraction): the expected identity is the
    # persisted, authorized trial record - the client's trial id is checked for
    # access first and never trusted for the identifiers.
    recorded: list[str] = []
    if trial_id:
        trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
        if not trial:
            raise HTTPException(404, 'Trial not found')
        if user['role'] in ('sponsor', 'cro'):
            owns = await _trial_in_caller_org(user, trial_id)
        else:
            owns = await _pi_owns_trial(user, trial)
        if not owns:
            raise HTTPException(403, 'You do not have access to this trial')
        recorded = [str(trial[key]).strip() for key in ('protocol_id', 'ctri_number')
                    if str(trial.get(key) or '').strip()]

    display_name = file.filename or 'protocol.pdf'
    details, entries, identity_view = await _run_protocol_extraction(
        data, display_name, user, is_text=is_text, content_type=content_type or None,
        trial_id=trial_id or None, trial_record_ids=recorded or None,
        expected_protocol_id=expected_protocol_id)
    extractions = [{
        'extraction_id': entry['document']['id'],
        'option_id': entry['document']['option_id'],
        'option_label': entry['document']['option_label'],
        'option_description': entry['document']['option_description'],
        'schedule_visit_count': entry['visit_count'],
        'preview': entry['preview'],
        'verification': entry['verification'],
    } for entry in entries]
    await write_audit(
        user, 'trial.extract_protocol',
        f'Extracted trial details and {sum(item["schedule_visit_count"] for item in extractions)} '
        f'schedule visit(s) across {len(extractions)} schedule(s) from {display_name}')

    if len(entries) == 1 and entries[0]['option'] is None:
        only = extractions[0]
        return {
            'details': details,
            'extraction_id': only['extraction_id'],
            'schedule_visit_count': only['schedule_visit_count'],
            'needs_schedule_selection': False,
            'verification': only['verification'],
            'preview': only['preview'],
            'identity': identity_view,
        }
    return {
        'details': details,
        'extractions': extractions,
        'needs_schedule_selection': False,
        'identity': identity_view,
    }


PATIENT_TRIAL = ('id', 'protocol_id', 'title', 'phase', 'condition', 'drug', 'duration', 'description', 'status',
                 'recruitment_status', 'sponsor_name', 'risks', 'side_effects', 'emergency_phone', 'emergency_contact',
                 'emergency_contact_name', 'access')


@api.get('/trials')
async def list_trials(user=Depends(current_user)):
    trials = await db.trials.find({}, {'_id': 0}).to_list(500)
    # Every non-platform trial list is tenant/relationship scoped. A crafted
    # client must never turn this convenient list endpoint into a global trial
    # directory.
    scoped = []
    shared = await trial_access.shared_with(db, user)
    for trial in trials:
        if await _can_work_on_trial(user, trial):
            scoped.append({**trial, 'access': 'full'})
        elif trial['id'] in shared:
            scoped.append({**trial, 'access': 'view', 'shared_by': shared[trial['id']]})
    trials = scoped
    if user['role'] == 'patient':
        # What their own screens show; patient numbers, targets, design and staff are the study team's.
        return [{key: trial[key] for key in PATIENT_TRIAL if key in trial} for trial in trials]

    # Batched enrolment counts — one grouped query over db.patients (no per-trial
    # N+1). enrolled_count is an aggregate (not patient PII), fine for sponsors.
    trial_ids = [t['id'] for t in trials]
    counts: Dict[str, int] = {}
    site_names: Dict[str, set] = {}
    patient_rows = []
    if trial_ids:
        patient_rows = await db.patients.find(
            await trial_access.patients_seen(db, user, trial_ids),
            {'_id': 0, 'trial_id': 1, 'pi_id': 1, 'crc_id': 1}
        ).to_list(5000)
        for patient in patient_rows:
            tid = patient['trial_id']
            counts[tid] = counts.get(tid, 0) + 1

    creator_ids = {t.get('created_by') for t in trials if t.get('created_by')}
    staff_ids = {
        staff_id for patient in patient_rows
        for staff_id in (patient.get('pi_id'), patient.get('crc_id'))
        if staff_id
    }
    people_ids = list(creator_ids | staff_ids)
    people_rows = await db.users.find(
        {'id': {'$in': people_ids}} if people_ids else {'id': {'$in': []}},
        {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1, 'organization': 1}
    ).to_list(5000)
    people = {row['id']: row for row in people_rows}
    for patient in patient_rows:
        tid = patient['trial_id']
        for staff_id in (patient.get('pi_id'), patient.get('crc_id')):
            organization = (people.get(staff_id) or {}).get('organization')
            if organization:
                site_names.setdefault(tid, set()).add(organization)

    for t in trials:
        t['enrolled_count'] = counts.get(t['id'], 0)
        # target_enrollment is NOT captured at trial creation (POST /trials is frozen
        # and TrialIn has no target field; the seed doesn't set one either). Surface
        # it only when a trial doc genuinely carries it, else null — never fabricate
        # a target. Keying it explicitly makes the null obvious and consistent.
        t['target_enrollment'] = t.get('target_enrollment')
        creator = people.get(t.get('created_by')) or {}
        t['created_by_name'] = creator.get('full_name') or ''
        t['created_by_role'] = creator.get('role') or ''
        t['site_names'] = sorted(site_names.get(t['id'], set()))
        t['site_count'] = len(t['site_names'])
        # schedule_status (approved/flagged/…) is already on `t` when stored — the
        # find() above returns the full doc, so we neither add nor fabricate it.
    if user['role'] in trial_access.HOSPITAL_ROLES:
        await _own_site_details(user, trials, patient_rows, people)
    return trials


async def _own_site_details(user: dict, trials: List[dict], patient_rows: List[dict], people: Dict[str, dict]) -> None:
    """For a hospital's or SMO's people: ``pi_name``, ``site_name`` and ``department`` of each trial at their own
    organization, in place. A PI sees themselves; others see the PIs a sponsor named there or whose patients are in it.
    (Before 2026-12-25 the trial card called whoever created the trial its PI, often the sponsor's person.)"""
    org = (user.get('organization') or '').strip()
    rows = await db.users.find(
        {'role': 'pi', 'status': {'$nin': NOT_WORKING}, **({'organization': org} if org else {'id': user['id']})},
        {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'organization': 1, 'site': 1, 'sites': 1,
         'profile.department': 1}).to_list(5000)
    own = {row['id']: row for row in rows}
    by_email = {row['email'].lower(): row for row in rows if row.get('email')}
    sites = await db.org_sites.find(
        {'trial_ids': {'$in': [t['id'] for t in trials]}},
        {'_id': 0, 'trial_ids': 1, 'trial_pis': 1, **{key: 1 for key in trial_access.PI_FIELDS}}).to_list(5000) if own else []
    for t in trials:
        found: Dict[str, str] = {}                     # own PI -> the department the sponsor gave
        for site in sites:
            if t['id'] in (site.get('trial_ids') or []):
                named = trial_access.site_pi(site, t['id'])
                account = own.get(named['user_id']) or by_email.get((named['pi_email'] or '').lower())
                if account:
                    found[account['id']] = named['department'] or ''
        for pi_id in (*(p.get('pi_id') for p in patient_rows if p['trial_id'] == t['id']), t.get('created_by')):
            if pi_id in own:
                found.setdefault(pi_id, '')
        if user['id'] in own and (user['id'] in found or (not found and t.get('access') == 'full')):
            found = {user['id']: found.get(user['id'], '')}
        pis = [own[pi_id] for pi_id in found]
        creator = people.get(t.get('created_by')) or {}
        t['pi_name'] = ', '.join(pi.get('full_name') or '' for pi in pis) or (
            creator.get('full_name') or '' if creator.get('role') == 'pi' else '')
        t['site_name'] = next((name for pi in pis for name in (*trial_access.workplaces(pi), pi.get('organization')) if name),
                              (t.get('site_names') or [''])[0])
        t['department'] = next((d for pi in pis for d in (found[pi['id']], (pi.get('profile') or {}).get('department')) if d), '')

async def _may_add_trials(user: dict) -> Optional[dict]:
    """Refuses who may not add trials. A hospital's or SMO's administrator needs MTB's permission for the organization;
    returns that organization, None for the others. An SMO's administrator who is a PI needs it as well (2026-12-25:
    their own role let them skip it); a PI of a hospital adds their own trials."""
    role = user.get('role')
    if role in ('sponsor', 'cro'):
        return None
    organization = await find_organization_by_name(user.get('organization'))
    if role == 'pi' and not (user.get('org_admin') and (organization or {}).get('type') == 'smo'):
        return None
    if role not in ('pi', 'smo', 'site'):
        raise HTTPException(403, 'Your account cannot add trials')
    if not (user.get('organization') or '').strip():
        raise HTTPException(400, 'Your account is not linked to an organization')
    if not user.get('org_admin'):
        raise HTTPException(403, 'Only the organization administrator can add trials')
    if not organization or organization.get('type') not in ('smo', 'site'):
        raise HTTPException(403, 'A valid Site or SMO organization is required')
    if not organization.get('trial_creation_delegated'):
        raise HTTPException(403, 'MTB has not allowed your organization to add trials yet. '
                                 'Ask for it with New Trial on your organization page.')
    return organization


async def _same_protocol(user: dict, protocol_id: str) -> Optional[dict]:
    """The organization's own trial with this protocol ID, that ``user`` may open: {id, protocol_id, title}, or None."""
    key = (protocol_id or '').strip()
    if not key:
        return None
    async for trial in db.trials.find({'protocol_id': {'$regex': f'^\\s*{re.escape(key)}\\s*$', '$options': 'i'}}, {'_id': 0}):
        if await _can_work_on_trial(user, trial):
            return {'id': trial['id'], 'protocol_id': trial['protocol_id'].strip(), 'title': trial.get('title') or 'Untitled trial'}
    return None


@api.post('/trials', dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'smo', 'site'))])
async def create_trial(body: TrialIn, user=Depends(current_user)):
    tid = str(uuid.uuid4())
    values = body.model_dump(exclude={'allow_duplicate'})
    # Sponsor/CRO ownership is derived from the authenticated account, never
    # from caller-controlled JSON.
    if user['role'] in ('sponsor', 'cro'):
        organization = (user.get('organization') or '').strip()
        if not organization:
            raise HTTPException(400, 'Your account is not linked to an organization')
        values['sponsor_name'] = organization
    organization = await _may_add_trials(user)
    if organization:
        values['owning_organization_id'] = organization['id']
        values['owning_organization_name'] = organization['name']
        values['created_under_delegation_request_id'] = (
            organization.get('trial_creation_delegation_request_id'))
    same = None if body.allow_duplicate else await _same_protocol(user, body.protocol_id)
    if same:
        raise HTTPException(409, f"Your organization already has {same['protocol_id']}: {same['title']}")
    values['status'] = values.get('status') or 'active'
    doc = {'id': tid, **values, 'created_by': user['id'], 'created_at': now()}
    await db.trials.insert_one(doc)
    await write_audit(user, 'trial.create',
                      f"Created trial {doc.get('protocol_id') or tid}",
                      target_id=tid, trial_id=tid)
    return serialize(doc)

@api.get('/trials/{trial_id}')
async def get_trial(trial_id: str, user=Depends(current_user)):
    t = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not t: raise HTTPException(404, 'Trial not found')
    held = {'access': 'full'}
    if not await _can_work_on_trial(user, t):
        sharer = await trial_access.shared_by(db, user, trial_id)
        if sharer is None:
            raise HTTPException(403, 'You do not have access to this trial')
        held = {'access': 'view', 'shared_by': sharer}
        await trial_access.opened(db, user, trial_id)
    visits = await db.visits.find({'trial_id': trial_id}, {'_id': 0}).sort('visit_number', 1).to_list(200)
    return {**t, **held, 'visits': visits}

@api.patch('/trials/{trial_id}')
async def patch_trial(trial_id: str, body: TrialPatchIn,
                      user=Depends(require_roles('sponsor', 'cro', 'pi'))):
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    if user['role'] in ('sponsor', 'cro'):
        if (trial.get('sponsor_name') or '').strip().casefold() != (
                user.get('organization') or '').strip().casefold():
            raise HTTPException(403, 'Only the owning Sponsor/CRO can edit this trial')
    elif trial.get('created_by') != user['id']:
        raise HTTPException(403, 'Only the trial creator can edit this trial')

    updates = body.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(400, 'No trial fields were provided')
    updates.update({
        'updated_at': now(),
        'updated_by': user['id'],
        'updated_by_name': user.get('full_name') or '',
    })
    await db.trials.update_one({'id': trial_id}, {'$set': updates})
    await write_audit(
        user, 'trial.update',
        f"Updated trial {trial.get('protocol_id') or trial_id}",
        target_id=trial_id, trial_id=trial_id,
        changes={key: value for key, value in updates.items()
                 if key not in ('updated_at', 'updated_by', 'updated_by_name')},
        before={key: trial.get(key) for key in updates},
    )
    fresh = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    return serialize(fresh)


@api.get('/sponsor/dashboard',
         dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_dashboard(user=Depends(current_user)):
    """One de-identified, organization-scoped payload for the Sponsor/CRO app.

    Patient names/contact fields never leave this endpoint. Site performance is
    derived from aggregate enrolment and visit-instance status only.
    """
    all_trials = await db.trials.find({}, {'_id': 0}).to_list(500)
    trials = [trial for trial in all_trials
              if await _can_access_trial(user, trial)]
    trial_ids = [trial['id'] for trial in trials]

    patients = []
    if trial_ids:
        patients = await db.patients.find(
            {'trial_id': {'$in': trial_ids}},
            {'_id': 0, 'id': 1, 'trial_id': 1, 'pi_id': 1, 'crc_id': 1,
             'created_by': 1, 'status': 1, 'brief': 1, 'brief_version': 1}).to_list(5000)
    brief_schedules = await _set_study_status(patients)

    counts: Dict[str, int] = {}
    randomized_counts: Dict[str, int] = {}
    trial_recruitment: Dict[str, dict] = {}
    recruitment = {
        'screened': 0,
        'screen_fail': 0,
        'randomized': 0,
        'active': 0,
        'withdrawn': 0,
        'dropout': 0,
        'follow_up': 0,
        'completed': 0,
    }
    for patient in patients:
        trial_id = patient['trial_id']
        counts[trial_id] = counts.get(trial_id, 0) + 1
        bucket = _recruitment_bucket(patient.get('status'))
        funnel = trial_recruitment.setdefault(trial_id, {
            'screened': 0, 'screen_fail': 0, 'randomized': 0,
            'active': 0, 'withdrawn': 0, 'dropout': 0,
            'follow_up': 0, 'completed': 0,
        })
        funnel['screened'] += 1
        if bucket in funnel and bucket != 'screened':
            funnel[bucket] += 1
        elif bucket not in LEFT_STUDY:
            funnel['active'] += 1
        if bucket in recruitment:
            recruitment[bucket] += 1
        elif bucket not in LEFT_STUDY:
            recruitment['active'] += 1
        if bucket == 'randomized':
            randomized_counts[patient['trial_id']] = (
                randomized_counts.get(patient['trial_id'], 0) + 1)

    trial_cards = []
    for trial in trials:
        enrolled = counts.get(trial['id'], 0)
        target = trial.get('target_enrollment')
        trial_cards.append({
            'id': trial['id'],
            'protocol_id': trial.get('protocol_id') or trial['id'][:8],
            'title': trial.get('title') or 'Untitled trial',
            'phase': trial.get('phase') or '',
            'condition': trial.get('condition') or '',
            'drug': trial.get('drug') or '',
            'status': 'archived' if trial.get('archived') else trial.get('status') or 'active',
            'recruitment_status': trial.get('recruitment_status') or '',
            'enrolled_count': enrolled,
            'randomized_count': randomized_counts.get(trial['id'], 0),
            'recruitment': trial_recruitment.get(trial['id'], {
                'screened': 0, 'screen_fail': 0, 'randomized': 0,
                'active': 0, 'withdrawn': 0, 'dropout': 0,
                'follow_up': 0, 'completed': 0,
            }),
            'target_enrollment': target,
            'site_count': 0,
            'created_by': trial.get('created_by'),
            'created_at': iso(trial.get('created_at')),
        })

    # Resolve each enrolled subject to a site through its assigned PI/CRC. Only
    # staff-facing professional contact data is used; subject PII is excluded.
    staff_ids = {
        staff_id for patient in patients
        for staff_id in (patient.get('pi_id'), patient.get('crc_id'))
        if staff_id
    }
    staff_ids.update(
        trial.get('created_by') for trial in trials if trial.get('created_by'))
    staff_rows = await db.users.find(
        {'id': {'$in': list(staff_ids)}} if staff_ids else {'id': {'$in': []}},
        {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'phone': 1,
         'organization': 1, 'role': 1, 'profile.department': 1}).to_list(2000)
    staff = {row['id']: row for row in staff_rows}
    for card in trial_cards:
        creator = staff.get(card.get('created_by')) or {}
        card['created_by_name'] = creator.get('full_name') or ''
        card['created_by_role'] = creator.get('role') or ''

    site_groups: Dict[str, dict] = {}
    patient_site: Dict[str, str] = {}
    for patient in patients:
        pi = staff.get(patient.get('pi_id')) or {}
        crc = staff.get(patient.get('crc_id')) or {}
        site_name = (pi.get('organization') or crc.get('organization') or
                     'Unassigned site')
        group = site_groups.setdefault(site_name, {
            'patient_ids': [], 'trial_ids': set(), 'pi': pi, 'crc': crc})
        group['patient_ids'].append(patient['id'])
        group['trial_ids'].add(patient['trial_id'])
        if pi and not group.get('pi'):
            group['pi'] = pi
        if crc and not group.get('crc'):
            group['crc'] = crc
        patient_site[patient['id']] = site_name

    # Include organization-network sites even before their first enrolment.
    org_name = (user.get('organization') or '').strip()
    organization = await db.organizations.find_one(
        {'name': org_name}, {'_id': 0}) if org_name else None
    network_sites = []
    if organization:
        network_sites = await db.org_sites.find(
            {'org_id': organization['id']}, {'_id': 0}).sort('name', 1).to_list(500)
        named_pis = [row for site in network_sites for row in (site, *(site.get('trial_pis') or []))]
        site_pi_ids = [row.get('user_id') for row in named_pis if row.get('user_id')]
        site_pi_emails = [str(row.get('pi_email') or '').lower().strip()
                          for row in named_pis if row.get('pi_email')]
        site_pi_filters = []
        if site_pi_ids:
            site_pi_filters.append({'id': {'$in': site_pi_ids}})
        if site_pi_emails:
            site_pi_filters.append({'email': {'$in': site_pi_emails}})
        site_pi_rows = await db.users.find(
            {'$or': site_pi_filters} if site_pi_filters else {'id': {'$in': []}},
            {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'phone': 1,
             'organization': 1, 'role': 1, 'profile.department': 1},
        ).to_list(1000)
        site_pis_by_id = {row['id']: row for row in site_pi_rows}
        site_pis_by_email = {
            str(row.get('email') or '').lower(): row for row in site_pi_rows
            if row.get('email')
        }
        linked_pi_orgs = sorted({
            str(row.get('organization') or '').strip()
            for row in site_pi_rows if row.get('organization')
        })
        organization_pi_rows = await db.users.find(
            {
                'role': 'pi',
                'organization': {'$in': linked_pi_orgs},
            } if linked_pi_orgs else {'id': {'$in': []}},
            {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'phone': 1,
             'organization': 1, 'role': 1, 'profile.department': 1},
        ).to_list(2000)
        site_pis_by_org: Dict[str, List[dict]] = {}
        for pi_row in organization_pi_rows:
            site_pis_by_org.setdefault(pi_row.get('organization') or '', []).append(pi_row)
        for site in network_sites:
            group = site_groups.setdefault(site.get('name') or 'Unnamed site', {
                'patient_ids': [], 'trial_ids': set(), 'pi': {}, 'crc': {}})
            group['id'] = site.get('id')
            group['address'] = site.get('address') or ''
            group['city'] = site.get('city') or ''
            group['state'] = site.get('state') or ''
            group['hospital_type'] = site.get('hospital_type') or ''
            group['department'] = site.get('department') or ''
            group['access_type'] = site.get('access_type') or 'full'
            group['status'] = site.get('status') or 'active'
            group['trial_targets'] = site.get('trial_targets') or {}
            group['trial_ids'].update(site.get('trial_ids') or [])
            for trial_id in site.get('trial_ids') or []:
                named = trial_access.site_pi(site, trial_id)
                account = site_pis_by_id.get(named['user_id']) or site_pis_by_email.get(str(named['pi_email'] or '').lower()) or {}
                group.setdefault('trial_pis', {})[trial_id] = {
                    'id': account.get('id') or '', 'name': account.get('full_name') or named['pi_name'] or '',
                    'department': (account.get('profile') or {}).get('department') or named['department'] or ''}
            linked_pi = (
                site_pis_by_id.get(site.get('user_id')) or
                site_pis_by_email.get(str(site.get('pi_email') or '').lower())
            )
            if linked_pi:
                group['pi'] = linked_pi
                related_pis = [linked_pi, *site_pis_by_org.get(
                    linked_pi.get('organization') or '', [])]
                deduplicated_pis = []
                seen_pi_ids = set()
                for related_pi in related_pis:
                    identity = related_pi.get('id') or str(
                        related_pi.get('email') or '').strip().lower()
                    if identity and identity not in seen_pi_ids:
                        seen_pi_ids.add(identity)
                        deduplicated_pis.append(related_pi)
                group['pis'] = deduplicated_pis
            elif site.get('pi_name'):
                configured_pi = {
                    'full_name': site.get('pi_name') or '',
                    'email': site.get('pi_email') or '',
                    'phone': site.get('pi_phone') or '',
                    'role': 'pi',
                    'organization': site.get('name') or '',
                    'profile': {'department': site.get('department') or ''},
                }
                group['pi'] = configured_pi
                group['pis'] = [configured_pi]
            # A trial with its own PI there: that PI is one of the hospital's too.
            for named in site.get('trial_pis') or []:
                account = site_pis_by_id.get(named.get('user_id')) or site_pis_by_email.get(str(named.get('pi_email') or '').lower()) or {
                    'full_name': named.get('pi_name') or '', 'email': named.get('pi_email') or '', 'phone': named.get('pi_phone') or ''}
                if all((account.get('email') or '').lower() != (one.get('email') or '').lower() for one in group.setdefault('pis', [])):
                    group['pis'].append(account)

    instances = []
    patient_ids = [patient['id'] for patient in patients]
    if patient_ids:
        instances = await db.visit_instances.find(
            {'patient_id': {'$in': patient_ids}},
            {'_id': 0, 'patient_id': 1, 'status': 1, 'operational_status': 1, 'scheduled_date': 1,
             'window_start': 1, 'window_end': 1}).to_list(20000)
    instance_stats: Dict[str, dict] = {}
    for instance in instances:
        site_name = patient_site.get(instance.get('patient_id'))
        if site_name and instance.get('patient_id') not in brief_schedules:
            _count_visit(instance_stats.setdefault(site_name, dict(NO_VISITS)), instance)
    # Protocol-brief patients have no visit rows: count their worked-out
    # schedules instead (counts only, nothing about the patient leaves here).
    for patient_id, result in brief_schedules.items():
        site_name = patient_site.get(patient_id)
        if not site_name:
            continue
        counted = brief_service.visit_counts(result)
        stats = instance_stats.setdefault(site_name, dict(NO_VISITS))
        for field in stats:
            stats[field] += counted[field]

    # Aggregate de-identified dose outcomes in one bounded portfolio query.
    # This keeps the dashboard composite honest without exposing medication or
    # patient details and avoids one adherence query per enrolled subject.
    dose_logs = await db.dose_logs.find(
        {'patient_id': {'$in': patient_ids}} if patient_ids else
        {'patient_id': {'$in': []}},
        {'_id': 0, 'patient_id': 1, 'status': 1},
    ).to_list(50000)
    dose_stats: Dict[str, dict] = {}
    for log in dose_logs:
        stats = dose_stats.setdefault(
            log.get('patient_id'), {'total': 0, 'taken': 0})
        stats['total'] += 1
        if (log.get('status') or '').lower() == 'taken':
            stats['taken'] += 1

    site_cards = []
    for index, (site_name, group) in enumerate(sorted(site_groups.items())):
        # Always in the same order: a set's own order changes, and each card has a Remove button.
        linked_trials = [trial for trial in trials if trial['id'] in group['trial_ids']]
        linked_statuses = {
            (trial.get('status') or 'active').lower()
            for trial in linked_trials
        }
        stored_status = (group.get('status') or '').lower()
        site_status = (
            'completed' if linked_statuses == {'completed'} else
            'terminated' if linked_statuses == {'terminated'} else
            stored_status if stored_status in {'active', 'completed', 'terminated'} else
            'invited' if stored_status == 'invited' and not (group.get('pi') or {}).get('id') else
            'active'
        )
        enrolled = len(group['patient_ids'])
        group_patient_ids = set(group['patient_ids'])
        site_funnel = {
            'screened': 0, 'screen_fail': 0, 'randomized': 0, 'active': 0,
            'withdrawn': 0, 'dropout': 0, 'follow_up': 0, 'completed': 0,
        }
        for patient in patients:
            if patient.get('id') not in group_patient_ids:
                continue
            bucket = _recruitment_bucket(patient.get('status'))
            site_funnel['screened'] += 1
            if bucket in site_funnel and bucket != 'screened':
                site_funnel[bucket] += 1
            elif bucket not in LEFT_STUDY:
                site_funnel['active'] += 1
        trial_targets = group.get('trial_targets') or {}
        target = sum(
            trial_targets.get(trial['id'], trial.get('target_enrollment') or 0)
            for trial in linked_trials
        )
        stats = instance_stats.get(site_name, NO_VISITS)
        compliance = _visit_compliance(stats)
        site_dose_total = sum(
            dose_stats.get(patient_id, {}).get('total', 0)
            for patient_id in group['patient_ids'])
        site_dose_taken = sum(
            dose_stats.get(patient_id, {}).get('taken', 0)
            for patient_id in group['patient_ids'])
        adherence = round((site_dose_taken / site_dose_total) * 100) if site_dose_total else None
        enrollment_pct = round((enrolled / target) * 100) if target else 0
        performance_score = round((
            min(100, enrollment_pct) + (100 if compliance is None else compliance) + (100 if adherence is None else adherence)
        ) / 3)
        pi, crc = group.get('pi') or {}, group.get('crc') or {}
        site_pis = group.get('pis') or ([pi] if pi else [])

        def own_pi(trial_id, group=group, pi=pi):
            return (group.get('trial_pis') or {}).get(trial_id) or {
                'id': pi.get('id'), 'name': pi.get('full_name'),
                'department': (pi.get('profile') or {}).get('department') or group.get('department') or ''}
        site_cards.append({
            'id': group.get('id') or (f"pi-{pi['id']}" if pi.get('id') else f'site-{index + 1}'),
            'name': site_name,
            'hospital': site_name,
            'address': group.get('address') or '',
            'city': group.get('city') or '',
            'state': group.get('state') or '',
            'hospital_type': group.get('hospital_type') or '',
            'department': ((pi.get('profile') or {}).get('department') or
                           group.get('department') or ''),
            'access_type': group.get('access_type') or 'full',
            'status': site_status,
            'pi_name': pi.get('full_name') or '',
            'pi_id': pi.get('id') or '',
            'pi_email': pi.get('email') or '',
            'pi_phone': pi.get('phone') or '',
            'pis': [{
                'id': site_pi.get('id') or '',
                'name': site_pi.get('full_name') or '',
                'email': site_pi.get('email') or '',
                'phone': site_pi.get('phone') or '',
                'department': ((site_pi.get('profile') or {}).get('department') or ''),
            } for site_pi in site_pis if site_pi.get('full_name')],
            'crc_name': crc.get('full_name') or '',
            'enrolled': enrolled,
            'target_enrollment': target or None,
            'enrollment_pct': enrollment_pct,
            'visit_compliance': compliance,
            'adherence_pct': adherence,
            'performance_score': performance_score,
            'overdue_visits': stats['overdue'],
            'recruitment': site_funnel,
            'trials': [{
                'id': trial['id'],
                'protocol_id': trial.get('protocol_id') or trial['id'][:8],
                'title': trial.get('title') or 'Untitled trial',
                'phase': trial.get('phase') or '',
                'condition': trial.get('condition') or '',
                'drug': trial.get('drug') or '',
                'status': 'archived' if trial.get('archived') else trial.get('status') or 'active',
                'recruitment_status': trial.get('recruitment_status') or '',
                'pi_name': own_pi(trial['id']).get('name') or '',
                'department': own_pi(trial['id']).get('department') or '',
                # For the sponsor's administrator: Change PI and Remove from trial (only at a site they added).
                'can_change_site': bool(user.get('org_admin') and trial['id'] in (group.get('trial_pis') or {})),
                'pi_invited': trial['id'] in (group.get('trial_pis') or {}) and not own_pi(trial['id']).get('id'),
                'site_patients': sum(1 for p in patients if p['trial_id'] == trial['id'] and (
                    p['id'] in group_patient_ids or (own_pi(trial['id']).get('id') and p.get('pi_id') == own_pi(trial['id'])['id']))),
                'pi_patients': sum(1 for p in patients if p['trial_id'] == trial['id']
                                   and own_pi(trial['id']).get('id') and p.get('pi_id') == own_pi(trial['id'])['id']),
            } for trial in linked_trials],
        })

    site_count_for_trial: Dict[str, int] = {}
    for site in site_cards:
        for trial in site['trials']:
            site_count_for_trial[trial['id']] = site_count_for_trial.get(trial['id'], 0) + 1
    for card in trial_cards:
        card['site_count'] = site_count_for_trial.get(card['id'], 0)

    notifications = await db.notifications.find(
        {'user_id': user['id']}, {'_id': 0}).sort('created_at', -1).to_list(5)
    alerts = sum(1 for notification in notifications if not notification.get('read'))
    alerts += sum(site.get('overdue_visits', 0) for site in site_cards)
    active_trials = sum(1 for trial in trials
                        if not trial.get('archived') and (trial.get('status') or 'active').lower() == 'active')
    enrolled = len(patients)
    target = sum(int(trial.get('target_enrollment') or 0) for trial in trials)
    enrollment_pct = round((enrolled / target) * 100) if target else 0
    compliance_pct = _visit_compliance({key: sum(stats[key] for stats in instance_stats.values()) for key in NO_VISITS})
    compliance_pct = 100 if compliance_pct is None else compliance_pct
    dose_total = sum(stats['total'] for stats in dose_stats.values())
    doses_taken = sum(stats['taken'] for stats in dose_stats.values())
    adherence_pct = round((doses_taken / dose_total) * 100) if dose_total else 100
    health_score = round((
        min(100, enrollment_pct) + compliance_pct + adherence_pct
    ) / 3) if trials else 0

    pi_keys = {
        site.get('pi_id') or (site.get('pi_email') or '').lower()
        for site in site_cards
        if site.get('pi_id') or site.get('pi_email')
    }
    return serialize({
        'portfolio': {
            'health_score': health_score,
            'status': (
                'no_portfolio_data' if not trials else
                'on_track' if health_score >= 75 else
                'steady' if health_score >= 60 else
                'needs_attention'
            ),
            'active_trials': active_trials,
            'alerts': alerts,
            'enrolled': enrolled,
            'target': target,
            'enrollment_pct': enrollment_pct,
            'compliance_pct': compliance_pct,
            'adherence_pct': adherence_pct,
            'recruitment': recruitment,
        },
        'totals': {
            'trials': len(trials),
            'sites': len(site_cards),
            'subjects': len(patients),
            'pis': len(pi_keys),
        },
        'trials': trial_cards,
        'sites': site_cards,
        'recent_notifications': notifications,
        'capabilities': {
            'can_add_trial': True,
            'can_add_site': bool(user.get('org_admin')),
            'can_share_schedule': True,
            'can_manage_organization': bool(user.get('org_admin')),
        },
    })


def _recruitment_bucket(status_value: Optional[str]) -> str:
    status_key = (status_value or 'active').strip().lower().replace('-', '_').replace(' ', '_')
    aliases = {
        'screen_failure': 'screen_fail',
        'screenfailed': 'screen_fail',
        'followup': 'follow_up',
        'in_follow_up': 'follow_up',
        'drop_out': 'dropout',
    }
    return aliases.get(status_key, status_key)


#: Patients who no longer take part: never counted as active.
LEFT_STUDY = ('screen_fail', 'withdrawn', 'dropout', 'completed', 'ended')


async def _set_study_status(patients: List[dict], memo: Optional[dict] = None) -> Dict[str, dict]:
    """Protocol-brief patients have no stored status: their worked-out schedule says whether they are active, have
    completed or have left (sets ``status`` in place; a stored one that is not "active" stays). Returns their
    schedules by patient id."""
    brief = [p for p in patients if p.get('brief') is not None]
    worked = await brief_routes.schedules_for(db, brief, local_day.today().isoformat(), memo) if brief else {}
    out = {}
    for p in brief:
        result = (worked.get(p['id']) or (None, None))[1]
        if result is None:
            continue
        out[p['id']] = result
        if _recruitment_bucket(p.get('status')) == 'active':
            p['status'] = brief_service.study_status(result)
    return out


def _visit_compliance(stats: dict) -> Optional[int]:
    """Of the visits whose time has come (done, missed or overdue), the share that was done. Visits still ahead do not
    count (before 2026-12-25 they did, so an up-to-date patient showed 8%); None while nothing was due yet: the screen says so
    instead of showing 100%."""
    due = stats['completed'] + stats['missed'] + stats['overdue']
    return round(stats['completed'] / due * 100) if due else None


NO_VISITS = {'completed': 0, 'overdue': 0, 'missed': 0}


def _count_visit(stats: dict, instance: dict) -> str:
    """Adds one stored visit to ``stats``; its status today."""
    status = _effective_visit_status(instance).lower()
    if status in stats:
        stats[status] += 1
    return status


async def _sponsor_trial_detail_payload(trial: dict, user: dict) -> dict:
    """Build the sponsor/CRO detail contract from scoped aggregate data.

    Subjects are represented only by study identifiers/initials. Names,
    contact details, DOB and other direct patient identifiers are never added.
    """
    trial_id = trial['id']
    works = await _can_work_on_trial(user, trial)
    # A hospital sees its own patients, not those of the other hospitals in the trial.
    patients = await db.patients.find(
        await trial_access.patients_seen(db, user, [trial_id]),
        {'_id': 0, 'id': 1, 'subject_id': 1, 'avatar_initials': 1,
         'pi_id': 1, 'crc_id': 1, 'created_by': 1, 'status': 1,
         'enrolled_date': 1, 'created_at': 1, 'uctsm_patient_id': 1,
         'trial_id': 1, 'brief': 1, 'brief_version': 1},
    ).to_list(5000)
    brief_schedules = await _set_study_status(patients)
    staff_ids = {
        staff_id for patient in patients
        for staff_id in (patient.get('pi_id'), patient.get('crc_id'), patient.get('created_by'))
        if staff_id
    }
    staff_rows = await db.users.find(
        {'id': {'$in': list(staff_ids)}} if staff_ids else {'id': {'$in': []}},
        {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'phone': 1,
         'organization': 1, 'role': 1, 'profile.designation': 1},
    ).to_list(2000)
    staff = {row['id']: row for row in staff_rows}

    org_name = (user.get('organization') or '').strip()
    organization = await db.organizations.find_one(
        {'name': org_name}, {'_id': 0, 'id': 1}) if org_name else None
    stored_sites = await db.org_sites.find(
        {'org_id': organization['id'], 'trial_ids': trial_id},
        {'_id': 0},
    ).sort('name', 1).to_list(500) if organization else []

    site_groups: Dict[str, dict] = {}
    for site in stored_sites:
        site_groups[site.get('name') or 'Unnamed site'] = {
            **site, **trial_access.site_pi(site, trial_id), 'patients': [], 'staff': [],
        }
    for patient in patients:
        pi = staff.get(patient.get('pi_id')) or {}
        crc = staff.get(patient.get('crc_id')) or {}
        creator = staff.get(patient.get('created_by')) or {}
        site_name = (
            pi.get('organization') or crc.get('organization')
            or creator.get('organization') or 'Unassigned site'
        )
        group = site_groups.setdefault(site_name, {
            'id': f"site-{len(site_groups) + 1}",
            'name': site_name,
            'address': '', 'city': '', 'state': '', 'department': '',
            'hospital_type': '', 'trial_targets': {}, 'patients': [], 'staff': [],
        })
        group['patients'].append(patient)
        for person in (pi, crc):
            if person and person.get('id') and all(
                current.get('id') != person['id'] for current in group['staff']
            ):
                group['staff'].append(person)

    patient_ids = [patient['id'] for patient in patients]
    visit_instances = await db.visit_instances.find(
        {'patient_id': {'$in': patient_ids}} if patient_ids else
        {'patient_id': {'$in': []}},
        {
            '_id': 0, 'id': 1, 'patient_id': 1, 'status': 1, 'operational_status': 1,
            'visit_number': 1, 'seq': 1, 'name': 1, 'visit_type': 1,
            'scheduled_date': 1, 'window_start': 1, 'window_end': 1,
        },
    ).to_list(20000)
    completed_visits: Dict[str, int] = {}
    current_visits: Dict[str, dict] = {}
    site_visit_stats: Dict[str, dict] = {}

    def visit_sort_timestamp(value) -> float:
        if not value:
            return float('inf')
        try:
            parsed = value if isinstance(value, datetime) else datetime.fromisoformat(
                str(value).replace('Z', '+00:00'))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.timestamp()
        except (TypeError, ValueError):
            return float('inf')

    patient_site: Dict[str, str] = {}
    for site_name, group in site_groups.items():
        for patient in group['patients']:
            patient_site[patient['id']] = site_name
    for instance in visit_instances:
        patient_id = instance.get('patient_id')
        site_name = patient_site.get(patient_id)
        if not site_name or patient_id in brief_schedules:
            continue
        effective_status = _count_visit(site_visit_stats.setdefault(site_name, dict(NO_VISITS)), instance)
        if effective_status == 'completed':
            completed_visits[patient_id] = completed_visits.get(patient_id, 0) + 1
        if effective_status not in VISIT_QUEUE_TERMINAL_STATUSES:
            candidate = {**instance, 'status': effective_status}
            existing = current_visits.get(patient_id)
            candidate_rank = 0 if effective_status == 'overdue' else 1
            existing_rank = 0 if existing and existing.get('status') == 'overdue' else 1
            candidate_date = visit_sort_timestamp(candidate.get('scheduled_date'))
            existing_date = visit_sort_timestamp((existing or {}).get('scheduled_date'))
            if existing is None or (candidate_rank, candidate_date) < (existing_rank, existing_date):
                current_visits[patient_id] = candidate

    funnel_keys = (
        'screened', 'screen_fail', 'randomized', 'active', 'withdrawn',
        'dropout', 'follow_up', 'completed',
    )
    recruitment = {key: 0 for key in funnel_keys}
    # Protocol-brief subjects have no visit rows: their trial's schedule template works out what is done and next. An
    # overdue visit comes first, as for stored visits.
    for patient_id, result in brief_schedules.items():
        counted = brief_service.visit_counts(result)
        completed_visits[patient_id] = counted['completed']
        stats = site_visit_stats.setdefault(patient_site.get(patient_id, 'Unassigned site'), dict(NO_VISITS))
        for field in stats:
            stats[field] += counted[field]
        late = brief_service.first_overdue(result)
        next_visit = late or brief_service.summary(result)['next_visit']
        if next_visit:
            current_visits[patient_id] = {
                'id': next_visit['id'], 'visit_number': next_visit['seq'], 'name': next_visit['name'],
                'status': 'overdue' if late else 'scheduled',
                'scheduled_date': next_visit['scheduled_date'], 'window_start': next_visit.get('window_start'),
                'window_end': next_visit.get('window_end'),
            }
    subjects = []
    for index, patient in enumerate(patients):
        bucket = _recruitment_bucket(patient.get('status'))
        recruitment['screened'] += 1
        if bucket in recruitment and bucket != 'screened':
            recruitment[bucket] += 1
        elif bucket not in LEFT_STUDY:
            recruitment['active'] += 1
        site_name = patient_site.get(patient['id'], 'Unassigned site')
        current_visit = current_visits.get(patient['id'])
        subjects.append({
            'id': patient['id'],
            'subject_id': patient.get('subject_id') or f"SUBJ-{index + 1:03d}",
            'initials': patient.get('avatar_initials') or '',
            'site': site_name,
            'status': patient.get('status') or 'active',
            'enrolled_at': iso(patient.get('enrolled_date') or patient.get('created_at')),
            'visits_completed': completed_visits.get(patient['id'], 0),
            'current_visit': {
                'id': current_visit.get('id'),
                'visit_number': current_visit.get('visit_number') or current_visit.get('seq'),
                'name': current_visit.get('name') or 'Visit',
                'status': current_visit.get('status') or 'scheduled',
                'visit_type': current_visit.get('visit_type') or '',
                'scheduled_date': iso(current_visit.get('scheduled_date')),
                'window_start': iso(current_visit.get('window_start')),
                'window_end': iso(current_visit.get('window_end')),
            } if current_visit else None,
            # Doc 9 - the canonical patient this subject is linked to, if any,
            # so a caller can open the engine's schedule for them (same field
            # visit-detail.tsx already reads for its own canonical-schedule
            # link) without a second lookup.
            'uctsm_patient_id': patient.get('uctsm_patient_id') or None,
            # Dates worked out on the server by the trial's protocol-brief template.
            'brief_schedule': bool(patient.get('brief')),
            # The caller may open this patient's page: only their own PI and CRC.
            'can_open': user['role'] in ('pi', 'crc') and await _can_access_patient(user, patient),
            'deidentified': True,
        })

    sites = []
    team_by_id: Dict[str, dict] = {}
    for site_name, group in site_groups.items():
        site_patients = group['patients']
        site_funnel = {key: 0 for key in funnel_keys}
        for patient in site_patients:
            bucket = _recruitment_bucket(patient.get('status'))
            site_funnel['screened'] += 1
            if bucket in site_funnel and bucket != 'screened':
                site_funnel[bucket] += 1
            elif bucket not in LEFT_STUDY:
                site_funnel['active'] += 1
        site_staff = group.get('staff') or []
        pis_here = [person for person in site_staff if person.get('role') == 'pi']
        # The PI the sponsor named, also when another PI there still has patients.
        pi = next((person for person in pis_here if person['id'] == group.get('user_id')),
                  None if group.get('user_id') else next(iter(pis_here), None))
        crc = next((person for person in site_staff if person.get('role') == 'crc'), None)
        if not pi and group.get('pi_name'):
            pi = {
                'id': f"{group.get('id')}-pi",
                'full_name': group.get('pi_name') or '',
                'email': group.get('pi_email') or '',
                'phone': group.get('pi_phone') or '',
                'role': 'pi',
                'organization': site_name,
            }
        for person in filter(None, (pi, crc)):
            team_by_id[person['id']] = {
                'id': person['id'],
                'name': person.get('full_name') or '',
                'role': person.get('role') or '',
                'organization': person.get('organization') or site_name,
                'designation': (person.get('profile') or {}).get('designation') or '',
                'email': person.get('email') or '',
                'phone': person.get('phone') or '',
            }
        stats = site_visit_stats.get(site_name, NO_VISITS)
        trial_target = (group.get('trial_targets') or {}).get(
            trial_id, trial.get('target_enrollment') or 0)
        sites.append({
            'id': group.get('id'),
            'name': site_name,
            'address': group.get('address') or '',
            'city': group.get('city') or '',
            'state': group.get('state') or '',
            'hospital_type': group.get('hospital_type') or '',
            'department': group.get('department') or '',
            'access_type': group.get('access_type') or 'full',
            'status': group.get('status') or 'active',
            'pi_name': (pi or {}).get('full_name') or '',
            'pi_email': (pi or {}).get('email') or '',
            'pi_phone': (pi or {}).get('phone') or '',
            'crc_name': (crc or {}).get('full_name') or '',
            'enrolled': len(site_patients),
            'target_enrollment': trial_target or None,
            'enrollment_pct': round((len(site_patients) / trial_target) * 100)
            if trial_target else 0,
            'visit_compliance': _visit_compliance(stats),
            'overdue_visits': stats['overdue'],
            'recruitment': site_funnel,
        })

    creator = await db.users.find_one(
        {'id': trial.get('created_by')},
        {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1},
    ) or {}
    sponsor_contact = {
        'id': user['id'],
        'name': user.get('full_name') or '',
        'role': user.get('role') or '',
        'organization': org_name,
        'designation': (user.get('profile') or {}).get('designation') or '',
        'email': user.get('email') or '',
        'phone': user.get('phone') or '',
    }
    # The caller is on the team only when they work on the trial themselves.
    on_team = works and user.get('role') not in ('smo', 'site')
    team = [*([sponsor_contact] if on_team else []),
            *(person for person in team_by_id.values() if not (on_team and person['id'] == user['id']))]
    visits = await db.visits.find(
        {'trial_id': trial_id}, {'_id': 0}).sort('visit_number', 1).to_list(200)
    documents = await db.files.find(
        {'scope.type': 'trial', 'scope.id': trial_id},
        {'_id': 0, 'key': 0},
    ).sort('created_at', -1).to_list(500)
    for document in documents:
        document['url'] = f"/api/files/{document['id']}"
    version_rows = await db.schedule_versions.find(
        {'trial_id': trial_id},
        {'_id': 0, 'visits': 0},
    ).sort('version', -1).to_list(500)

    return serialize({
        **trial,
        'visits': visits,
        'total_visits': len(visits),
        'site_count': len(sites),
        'enrolled_count': len(patients),
        'created_by_name': creator.get('full_name') or '',
        'created_by_role': creator.get('role') or '',
        'recruitment': recruitment,
        'sites': sites,
        'subjects': subjects,
        'team': team,
        'documents': documents,
        'schedule_version': trial.get('schedule_version') or (
            version_rows[0].get('version') if version_rows else 0),
        'versions': version_rows,
        'capabilities': {
            'can_add_site': works and not trial.get('archived') and bool(user.get('org_admin')),
            'can_manage_schedule': works and not trial.get('archived'),
            'can_share': works,
        },
    })


async def _require_sponsor_trial_detail(trial_id: str, user: dict) -> dict:
    """Resolve one trial and enforce its role-appropriate relationship boundary."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    return trial


@api.get('/trials/{trial_id}/recruitment',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def trial_recruitment(trial_id: str, user=Depends(current_user)):
    trial = await _require_sponsor_trial_detail(trial_id, user)
    payload = await _sponsor_trial_detail_payload(trial, user)
    return {
        'trial_id': trial_id,
        'recruitment': payload['recruitment'],
        'sites': [{
            'id': site.get('id'),
            'name': site.get('name'),
            'address': site.get('address') or '',
            'city': site.get('city') or '',
            'state': site.get('state') or '',
            'target_enrollment': site.get('target_enrollment'),
            'enrolled': site.get('enrolled', 0),
            'enrollment_pct': site.get('enrollment_pct', 0),
            'recruitment': site.get('recruitment') or {},
            'department': site.get('department') or '',
            'pi_name': site.get('pi_name') or '',
            'pi_email': site.get('pi_email') or '',
            'pi_phone': site.get('pi_phone') or '',
            'crc_name': site.get('crc_name') or '',
        } for site in payload['sites']],
    }


@api.get('/trials/{trial_id}/subjects',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def trial_subjects(
    trial_id: str,
    site: Optional[str] = None,
    subject_status: Optional[str] = Query(None, alias='status'),
    user=Depends(current_user),
):
    trial = await _require_sponsor_trial_detail(trial_id, user)
    rows = (await _sponsor_trial_detail_payload(trial, user))['subjects']
    if site:
        rows = [row for row in rows if row.get('site') == site]
    if subject_status:
        wanted = _recruitment_bucket(subject_status)
        rows = [row for row in rows
                if _recruitment_bucket(row.get('status')) == wanted]
    return rows


@api.get('/trials/{trial_id}/subjects/{subject_id}/visits',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def trial_subject_visits(
    trial_id: str,
    subject_id: str,
    user=Depends(current_user),
):
    await _require_sponsor_trial_detail(trial_id, user)
    subject = await db.patients.find_one(
        {'$and': [await trial_access.patients_seen(db, user, [trial_id]),
                  {'$or': [{'id': subject_id}, {'subject_id': subject_id}]}]},
        {'_id': 0, 'id': 1},
    )
    if not subject:
        raise HTTPException(404, 'Subject not found in this trial')
    rows = await db.visit_instances.find(
        {'trial_id': trial_id, 'patient_id': subject['id']},
        {
            '_id': 0, 'id': 1, 'visit_id': 1, 'visit_number': 1, 'name': 1,
            'status': 1, 'scheduled_date': 1, 'window_start': 1,
            'window_end': 1, 'completed_at': 1,
        },
    ).sort('visit_number', 1).to_list(500)
    return rows


@api.get('/trials/{trial_id}/team',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def trial_team(trial_id: str, user=Depends(current_user)):
    trial = await _require_sponsor_trial_detail(trial_id, user)
    return (await _sponsor_trial_detail_payload(trial, user))['team']


@api.get('/trials/{trial_id}/documents',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def trial_documents(trial_id: str, user=Depends(current_user)):
    trial = await _require_sponsor_trial_detail(trial_id, user)
    return (await _sponsor_trial_detail_payload(trial, user))['documents']


@api.get('/trials/{trial_id}/versions',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def trial_versions(trial_id: str, user=Depends(current_user)):
    await _require_sponsor_trial_detail(trial_id, user)
    rows = await db.schedule_versions.find(
        {'trial_id': trial_id},
        {'_id': 0, 'visits': 0},
    ).sort('version', -1).to_list(500)
    return rows


@api.get('/sponsor/trials/{trial_id}',
         dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_trial_detail(trial_id: str, user=Depends(current_user)):
    trial = await _require_sponsor_trial_detail(trial_id, user)
    return await _sponsor_trial_detail_payload(trial, user)


@api.get('/sponsor/pi-lookup',
         dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_pi_lookup(email: PlainEmail, user=Depends(current_user)):
    """Resolve an exact PI email for an organization-admin site assignment."""
    if not user.get('org_admin'):
        raise HTTPException(403, 'Only an organization admin can look up PIs')
    pi = await db.users.find_one(
        {'email': str(email).lower(), 'role': 'pi'},
        {'_id': 0, 'id': 1, 'email': 1, 'full_name': 1, 'phone': 1,
         'organization': 1, 'profile.department': 1},
    )
    if not pi:
        return {'found': False}
    return {
        'found': True,
        'pi': {
            'id': pi['id'],
            'email': pi.get('email') or '',
            'full_name': pi.get('full_name') or '',
            'phone': pi.get('phone') or '',
            'organization': pi.get('organization') or '',
            'department': (pi.get('profile') or {}).get('department') or '',
        },
    }


@api.get('/sponsor/share-site-directory',
         dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_share_site_directory(
    trial_id: Optional[str] = None,
    user=Depends(current_user),
):
    """All active Site organizations available to the schedule-share picker.

    Sponsor dashboard sites are deliberately scoped to the caller's existing
    network. Schedule sharing additionally needs a discovery surface so a
    sponsor can find a new registered Site and establish the relationship by
    sharing a trial. Only professional PI identity is returned; patient data is
    never part of this directory contract.
    """
    if trial_id:
        trial = await db.trials.find_one({'id': trial_id}, {'_id': 0, 'id': 1})
        if not trial:
            raise HTTPException(404, 'Trial not found')
        if not await _trial_in_caller_org(user, trial_id):
            raise HTTPException(403, 'You do not have access to this trial')

    sponsor_org_name = (user.get('organization') or '').strip()
    sponsor_org = await db.organizations.find_one(
        {'name': sponsor_org_name}, {'_id': 0, 'id': 1},
    ) if sponsor_org_name else None
    network_sites = await db.org_sites.find(
        {'org_id': sponsor_org['id']} if sponsor_org else {'id': {'$in': []}},
        {'_id': 0},
    ).to_list(2000)

    site_orgs = await db.organizations.find(
        {
            'type': 'site',
            'status': {'$nin': ['merged', 'inactive', 'Inactive', 'suspended', 'Suspended']},
        },
        {'_id': 0, 'id': 1, 'name': 1, 'address': 1, 'city': 1,
         'state': 1, 'status': 1},
    ).sort('name', 1).to_list(2000)
    site_names = [str(row.get('name') or '').strip() for row in site_orgs]
    pi_rows = await db.users.find(
        {
            'role': 'pi',
            'organization': {'$in': site_names},
            'status': {'$nin': NOT_WORKING},
        },
        {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'phone': 1,
         'organization': 1, 'org_admin': 1, 'created_at': 1,
         'profile.department': 1},
    ).to_list(5000)
    pis_by_org: Dict[str, List[dict]] = {}
    for pi in pi_rows:
        key = str(pi.get('organization') or '').strip().casefold()
        if key:
            pis_by_org.setdefault(key, []).append(pi)
    for rows in pis_by_org.values():
        rows.sort(key=lambda row: (
            not bool(row.get('org_admin')),
            str(row.get('created_at') or ''),
            str(row.get('full_name') or row.get('email') or '').casefold(),
        ))

    network_by_org_id = {
        row.get('site_org_id'): row for row in network_sites
        if row.get('site_org_id')
    }
    network_by_name = {
        str(row.get('name') or '').strip().casefold(): row
        for row in network_sites if row.get('name')
    }
    result = []
    for organization in site_orgs:
        org_name = str(organization.get('name') or '').strip()
        network_site = (
            network_by_org_id.get(organization.get('id'))
            or network_by_name.get(org_name.casefold())
        )
        available_pis = pis_by_org.get(org_name.casefold(), [])
        pi = None
        if network_site:
            linked_id = network_site.get('user_id')
            linked_email = str(network_site.get('pi_email') or '').strip().lower()
            pi = next((row for row in available_pis if row.get('id') == linked_id), None)
            if not pi and linked_email:
                pi = next((row for row in available_pis
                           if str(row.get('email') or '').strip().lower() == linked_email), None)
        pi = pi or (available_pis[0] if available_pis else None)
        ordered_pis = (
            ([pi] if pi else [])
            + [row for row in available_pis if not pi or row.get('id') != pi.get('id')]
        )
        trial_ids = (network_site or {}).get('trial_ids') or []
        result.append({
            'id': (network_site or {}).get('id') or f"directory:{organization['id']}",
            'organization_id': organization['id'],
            'name': org_name,
            'address': (network_site or {}).get('address') or organization.get('address') or '',
            'city': (network_site or {}).get('city') or organization.get('city') or '',
            'state': (network_site or {}).get('state') or organization.get('state') or '',
            'status': organization.get('status') or 'active',
            'pi_id': (pi or {}).get('id') or '',
            'pi_name': (pi or {}).get('full_name') or '',
            'pi_email': (pi or {}).get('email') or '',
            'pi_phone': (pi or {}).get('phone') or '',
            'pis': [{
                'id': row.get('id') or '',
                'name': row.get('full_name') or '',
                'email': row.get('email') or '',
                'phone': row.get('phone') or '',
                'department': (row.get('profile') or {}).get('department') or '',
                'is_default': bool(pi and row.get('id') == pi.get('id')),
            } for row in ordered_pis],
            'pi_count': len(available_pis),
            'in_network': bool(network_site),
            'assigned_to_trial': bool(trial_id and trial_id in trial_ids),
            'can_receive_schedule': bool(available_pis),
        })
    return result


@api.get('/sponsor/trials/{trial_id}/subjects',
         dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_trial_subjects(trial_id: str,
                                 site: Optional[str] = None,
                                 subject_status: Optional[str] = Query(
                                     None, alias='status'),
                                 user=Depends(current_user)):
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    payload = await _sponsor_trial_detail_payload(trial, user)
    rows = payload['subjects']
    if site:
        rows = [row for row in rows if row.get('site') == site]
    if subject_status:
        wanted = _recruitment_bucket(subject_status)
        rows = [
            row for row in rows
            if _recruitment_bucket(row.get('status')) == wanted
        ]
    return rows


async def _sponsor_site(trial_id: str, site_id: str, user: dict) -> Tuple[dict, dict]:
    """(trial, site) for a sponsor's or CRO's administrator who changes one of their trial's sites."""
    trial = await _require_sponsor_trial_detail(trial_id, user)
    if not user.get('org_admin') or not await _trial_in_caller_org(user, trial_id):
        raise HTTPException(403, "Only the administrator of the trial's organization can change its sites")
    organization = await db.organizations.find_one({'name': (user.get('organization') or '').strip()}, {'_id': 0, 'id': 1})
    site = await db.org_sites.find_one({'id': site_id, 'org_id': (organization or {}).get('id'), 'trial_ids': trial_id}, {'_id': 0})
    if not organization or not site:
        raise HTTPException(404, 'This site is not in this trial')
    return trial, site


async def _site_pi_account(site_name: str, pi_email: str) -> Optional[dict]:
    """The PI with this email, or None when they are to be invited; refuses who can be neither."""
    registered_pi = await db.users.find_one(
        {'email': pi_email, 'role': 'pi'},
        {'_id': 0, 'id': 1, 'email': 1, 'full_name': 1, 'phone': 1, 'status': 1,
         'organization': 1, 'profile.department': 1},
    )
    site_org = await _follow_merge(await find_organization_by_name(site_name))
    if registered_pi and _account_closed(registered_pi):
        raise HTTPException(409, "This person's account is closed. Choose another PI.")
    if not registered_pi:
        # The email must be free, and only a hospital itself lets people into its organization.
        await _contact_can_be_invited(pi_email, None, None)
        if site_org:
            raise HTTPException(409, (
                f'{site_org["name"]} already uses My Trial Board, so only its administrator can add people there. '
                'Ask them to invite this PI, then try again once the PI has joined.'))
    return registered_pi


async def _share_with_site_pi(user: dict, trial: dict, site: dict, registered_pi: Optional[dict]) -> dict:
    """The PI named at ``site`` gets the trial: at once when they have an account, else by an invitation email."""
    trial_id, org_name = trial['id'], (user.get('organization') or '').strip()
    # "Save & Share with PI": persist an invitation alongside the site
    # assignment. Reuse a still-pending invite rather than sending duplicates.
    invitation = await db.invitations.find_one({
        'email': site['pi_email'], 'trial_id': trial_id,
        'role': 'pi',
        **({'status': {'$in': ['pending', 'accepted']}} if registered_pi else _usable_invitation()),
    }, {'_id': 0})
    if registered_pi and invitation and invitation.get('status') != 'accepted':
        await db.invitations.update_one(
            {'id': invitation['id']},
            {'$set': {
                'status': 'accepted',
                'accepted_user_id': registered_pi['id'],
                'accepted_at': now(),
            }},
        )
        invitation = {**invitation, 'status': 'accepted',
                      'accepted_user_id': registered_pi['id']}
    # A hospital that is not in the app yet: this PI registers it and becomes its administrator.
    new_hospital = {} if registered_pi else {
        'creates_organization': True, 'organization_type': 'site',
        'organization_details': {'address': ', '.join(filter(None, (
            site['address'], site['city'], site['state']))), 'hospital_type': site['hospital_type']}}
    send_email = not registered_pi and (not invitation or invitation.get('status') == 'pending')
    if invitation and send_email:
        # Added again while the PI has not joined: the same code is sent again and lasts from today.
        fresh = {'expires_at': now() + timedelta(days=INVITE_TTL_DAYS), 'last_sent_at': now(),
                 'full_name': site['pi_name'], **({'phone': site['pi_phone']} if site['pi_phone'] else {}),
                 **(new_hospital if invitation.get('creates_organization') else {})}
        await db.invitations.update_one({'id': invitation['id']}, {'$set': fresh, '$inc': {'resend_count': 1}})
        invitation = {**invitation, **fresh}
    is_new = not invitation
    if is_new:
        invitation = {
            'id': str(uuid.uuid4()), 'token': new_invite_code(),
            'email': site['pi_email'], 'phone': site['pi_phone'] or '',
            'full_name': site['pi_name'], 'role': 'pi',
            'trial_id': trial_id, 'invited_by': user['id'],
            'org': site['name'], 'organization': site['name'],
            **new_hospital,
            'inviter_name': user.get('full_name') or '',
            'inviter_organization': org_name,
            'status': 'accepted' if registered_pi else 'pending',
            'accepted_user_id': registered_pi.get('id') if registered_pi else None,
            'accepted_at': now() if registered_pi else None,
            'created_at': now(),
            'expires_at': now() + timedelta(days=INVITE_TTL_DAYS),
            'resend_count': 0,
        }
        await db.invitations.insert_one(invitation)
    if send_email:
        try:
            await run_in_threadpool(
                otp_service.send_invitation_email,
                invitation['email'],
                _invite_link(invitation['token']),
                invitation['full_name'],
                invitation.get('inviter_name') or user.get('full_name') or '',
                invitation.get('inviter_organization') or org_name,
            )
        except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
            if is_new:
                await db.invitations.delete_one({'id': invitation['id']})
            raise HTTPException(502, 'The PI invitation email could not be delivered.')
    if registered_pi:
        # S17: a registered PI is told they were added (an unregistered one gets the invitation email instead).
        protocol = trial.get('protocol_id') or trial.get('title') or 'a trial'
        _spawn(notify_service.deliver(
            db, registered_pi['id'], code='S17', title='Added to trial',
            body=f"You were added to {protocol} as PI at {site['name']}.", push_body='You were added to a trial.',
            key=f"S17:{trial_id}:{registered_pi['id']}:{site['id']}", route='/(app)/clinical/my-trials'))
    return invitation


@api.post('/sponsor/trials/{trial_id}/sites',
          dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_add_trial_site(trial_id: str, body: SponsorTrialSiteIn,
                                 user=Depends(current_user)):
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _trial_in_caller_org(user, trial_id):
        raise HTTPException(403, 'You do not have access to this trial')
    if not user.get('org_admin'):
        raise HTTPException(403, 'Only an organization admin can add trial sites')
    org_name = (user.get('organization') or '').strip()
    organization = await db.organizations.find_one(
        {'name': org_name}, {'_id': 0})
    if not organization:
        raise HTTPException(400, 'Your organization could not be resolved')

    site_name = body.name.strip()
    pi_email = _real_email(body.pi_email)
    registered_pi = await _site_pi_account(site_name, pi_email)
    existing = await db.org_sites.find_one(
        {'org_id': organization['id'], 'name': site_name}, {'_id': 0})
    fields = {
        'address': (body.address or '').strip(),
        'city': (body.city or '').strip(),
        'state': (body.state or '').strip(),
        'hospital_type': body.hospital_type or 'Private',
        'department': ((registered_pi or {}).get('profile') or {}).get('department')
                      or (body.department or '').strip(),
        'pi_name': (registered_pi or {}).get('full_name') or body.pi_name.strip(),
        'pi_email': pi_email,
        'pi_phone': (registered_pi or {}).get('phone') or (body.pi_phone or '').strip(),
        'access_type': body.access_type,
        'status': 'active' if registered_pi else 'invited',
        'updated_at': now(),
        'updated_by': user['id'],
    }
    if registered_pi:
        fields['user_id'] = registered_pi['id']
    pi = {'user_id': (registered_pi or {}).get('id'), **{k: fields[k] for k in ('pi_name', 'pi_email', 'pi_phone', 'department')}}
    before = trial_access.site_pi(existing, trial_id) if existing and trial_id in (existing.get('trial_ids') or []) else None
    if existing:
        # Its other trials keep their own PI (before 2026-12-25 the newest PI replaced them on every trial's page).
        update_set = {**fields, **trial_access.with_trial_pi(existing, trial_id, pi)}
        if fields['status'] == 'invited' and len(update_set['trial_ids']) > 1:
            update_set['status'] = existing.get('status') or 'active'
        if body.target_enrollment is not None:
            update_set[f'trial_targets.{trial_id}'] = body.target_enrollment
        await db.org_sites.update_one({'id': existing['id']}, {'$set': update_set})
        site_id = existing['id']
    else:
        site_id = str(uuid.uuid4())
        doc = {
            'id': site_id, 'org_id': organization['id'], 'name': site_name,
            **fields, 'trial_ids': [trial_id],
            'trial_targets': {
                trial_id: body.target_enrollment
            } if body.target_enrollment is not None else {},
            'created_at': now(), 'created_by': user['id'],
        }
        await db.org_sites.insert_one(doc)
    if before and before.get('pi_email') not in (None, '', pi_email):
        # Added again with another PI (often a mistyped email): the first one's code or access ends.
        await trial_access.end_pi_access(db, existing, trial_id, before)
    invitation = await _share_with_site_pi(user, trial, {**fields, 'id': site_id, 'name': site_name}, registered_pi)
    await write_audit(
        user, 'trial.site_add',
        f'Added {site_name} to {trial.get("protocol_id") or trial_id} and shared with PI',
        target_id=site_id, trial_id=trial_id, org_id=organization['id'])
    stored = await db.org_sites.find_one({'id': site_id}, {'_id': 0})
    return {
        'site': serialize(stored),
        'invitation': {
            'id': invitation['id'],
            'status': invitation.get('status') or 'pending',
            'invite_link': _invite_link(invitation['token']),
            'expires_at': iso(invitation.get('expires_at')),
        },
    }


class SitePiIn(BaseModel):
    pi_email: PlainEmail
    pi_name: Optional[str] = Field(default='', max_length=120)       # needed only for a PI who is not in the app yet


@api.put('/sponsor/trials/{trial_id}/sites/{site_id}/pi',
         dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_change_site_pi(trial_id: str, site_id: str, body: SitePiIn, user=Depends(current_user)):
    """Another PI for a hospital in one trial; the hospital and its other trials stay as they are."""
    trial, site = await _sponsor_site(trial_id, site_id, user)
    pi_email, before = _real_email(body.pi_email), trial_access.site_pi(site, trial_id)
    registered_pi = await _site_pi_account(site['name'], pi_email)
    if pi_email == before.get('pi_email') or (registered_pi and registered_pi['id'] == before.get('user_id')):
        raise HTTPException(409, 'This person is already the PI here')
    name = (registered_pi or {}).get('full_name') or ' '.join((body.pi_name or '').split())
    if not name:
        raise HTTPException(400, "Enter the new PI's name")
    pi = {'user_id': (registered_pi or {}).get('id'), 'pi_name': name, 'pi_email': pi_email,
          'pi_phone': (registered_pi or {}).get('phone') or '',
          'department': ((registered_pi or {}).get('profile') or {}).get('department') or ''}
    # First the new PI: an email that cannot be sent changes nothing.
    invitation = await _share_with_site_pi(user, trial, {
        **{k: site.get(k) or '' for k in ('id', 'name', 'address', 'city', 'state')},
        'hospital_type': site.get('hospital_type') or 'Private', **pi}, registered_pi)
    fields = trial_access.with_trial_pi(site, trial_id, pi)
    await db.org_sites.update_one({'id': site_id}, {'$set': {
        **fields, **({'status': 'active' if registered_pi else 'invited'} if len(fields['trial_ids']) == 1 else {}),
        'updated_at': now(), 'updated_by': user['id']}})
    ended = await trial_access.end_pi_access(db, site, trial_id, before)
    await write_audit(user, 'trial.site_pi_change',
                      f"PI of {site['name']} in {trial.get('protocol_id') or trial_id} changed",
                      target_id=site_id, trial_id=trial_id, org_id=site['org_id'],
                      diff=[{'what': 'PI', 'from': before.get('pi_name') or '', 'to': name}])
    return {'ok': True, 'pi_name': name, 'invited': invitation.get('status') != 'accepted', 'old_pi_kept': bool(ended['kept'])}


@api.delete('/sponsor/trials/{trial_id}/sites/{site_id}',
            dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_remove_trial_site(trial_id: str, site_id: str, user=Depends(current_user)):
    """Takes a hospital out of one trial. Not while it has patients there."""
    trial, site = await _sponsor_site(trial_id, site_id, user)
    pi = trial_access.site_pi(site, trial_id)
    people = [x for x in {pi.get('user_id'), *await db.users.distinct(
        'id', {'$or': [{'organization': site['name']}, *([{'email': pi['pi_email']}] if pi.get('pi_email') else [])],
               'role': {'$ne': 'patient'}})} if x]
    waiting = {'trial_id': trial_id, 'role': 'patient', 'status': {'$in': ['pending', 'accepting']}, 'expires_at': {'$gt': now()},
               '$or': [{'patient_data.pi_id': {'$in': people}}, {'patient_data.crc_id': {'$in': people}}]}
    if await db.patients.find_one({'trial_id': trial_id, **trial_access.patients_of(people)}, {'_id': 1}) \
            or await db.invitations.find_one(waiting, {'_id': 1}):
        raise HTTPException(409, f"{site['name']} has patients in this trial, so it cannot be removed. "
                                 'If only the PI is wrong, change the PI.')
    left = trial_access.without_trial(site, trial_id)
    if left['trial_ids']:
        await db.org_sites.update_one({'id': site_id}, {
            '$set': {**left, 'updated_at': now(), 'updated_by': user['id']}, '$unset': {f'trial_targets.{trial_id}': ''}})
    else:
        await db.org_sites.delete_one({'id': site_id})
    await trial_access.end_pi_access(db, site, trial_id, pi, site.get('pi_ids'))
    await write_audit(user, 'trial.site_remove',
                      f"Removed {site['name']} from {trial.get('protocol_id') or trial_id}",
                      target_id=site_id, trial_id=trial_id, org_id=site['org_id'])
    return {'ok': True, 'site_removed': not left['trial_ids']}


ROSTER_WORDS = {
    'name': 'Write the name of the site', 'pi_name': 'Write the name of the PI', 'pi_email': "The PI's email is not a real email address",
    'hospital_type': 'Hospital type must be Private or Government', 'target_enrollment': 'The target number of patients must be 0 or more',
    'access_type': 'Access type must be full, restricted or view only',
}


def _roster_problem(exc: ValidationError) -> str:
    """What is wrong with a row of the site file, in the words of its columns."""
    columns = list(dict.fromkeys(str(error['loc'][0]) if error['loc'] else '' for error in exc.errors()))
    return '. '.join(ROSTER_WORDS.get(column, f"Check the column {column.replace('_', ' ')}" if column else 'Check this row')
                     for column in columns)


async def _add_roster_sites(trial: dict, rows: List[dict], user: dict, first_row: int = 1) -> dict:
    """Adds the sites of a file one by one, each like the single form does, and says for each what happened."""
    trial_id, results, seen = trial['id'], [], set()
    for index, raw in enumerate(rows, start=first_row):
        row = {(key or '').strip().lower(): str(value or '').strip() for key, value in raw.items()}
        try:
            try:
                target = int(row['target_enrollment']) if row.get('target_enrollment') else None
            except ValueError:
                raise ValueError('The target number of patients must be a whole number')
            body = SponsorTrialSiteIn(
                **{key: row.get(key) or '' for key in (
                    'name', 'address', 'city', 'state', 'department', 'pi_name', 'pi_email', 'pi_phone')},
                hospital_type=(row.get('hospital_type') or 'Private').capitalize(),
                target_enrollment=target,
                access_type=(row.get('access_type') or 'full').lower().replace(' ', '_'),
            )
            if body.name.lower() in seen:
                # One PI per hospital in a trial: a second row would silently take the first PI's place.
                raise ValueError('This hospital is in the list twice. A hospital has one PI in a trial.')
            added = await sponsor_add_trial_site(trial_id, body, user)
            seen.add(body.name.lower())
            results.append({'row': index, 'status': 'imported', 'site_id': added['site']['id'],
                            'invitation_id': added['invitation']['id']})
        except HTTPException as exc:
            results.append({'row': index, 'status': 'error', 'error': str(exc.detail)})
        except ValidationError as exc:
            results.append({'row': index, 'status': 'error', 'error': _roster_problem(exc)})
        except ValueError as exc:
            results.append({'row': index, 'status': 'error', 'error': str(exc)})
        except Exception:
            logging.getLogger(__name__).exception('site roster row %s could not be imported', index)
            results.append({'row': index, 'status': 'error',
                            'error': 'This row could not be added. Try it again or add the site by hand.'})
    imported = sum(1 for result in results if result['status'] == 'imported')
    await write_audit(
        user, 'trial.site_import',
        f"Imported {imported}/{len(results)} sites for {trial.get('protocol_id') or trial_id}",
        trial_id=trial_id, imported=imported, failed=len(results) - imported)
    return {'total': len(results), 'imported': imported, 'failed': len(results) - imported, 'results': results}


SITE_FILE_READS_PER_DAY = 40
SITE_FILE_WAIT_SEC = 20                        # a short file is answered in the same request
SITE_FILE_STALE = timedelta(minutes=3)         # a read that runs reports every 30 seconds
SITE_FILE_FAILED = 'The file could not be read right now. Try again in a few minutes, or add the site by hand.'
_site_file_tasks: set = set()                  # keeps the running reads alive


async def _site_file_trial(trial_id: str, user: dict) -> dict:
    trial = await _require_sponsor_trial_detail(trial_id, user)
    if not user.get('org_admin'):
        raise HTTPException(403, 'Only an organization admin can import trial sites')
    return trial


@api.post('/sponsor/trials/{trial_id}/sites/read-file', dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_read_site_file(trial_id: str, file: UploadFile = File(...), user=Depends(current_user)):
    """The hospitals in any file (site_files.py), for the person to check on screen. No site is saved here.

    A long file goes on in the background: the answer is then {reading, done, total} and the app asks
    ``.../read-file/{reading}`` until it is ready, so a phone that loses its connection loses nothing."""
    import site_files
    trial = await _site_file_trial(trial_id, user)

    async def allow_ai():
        key, at = f"site-file:{user['id']}", now()
        await db.otp_throttle.delete_one({'_id': key, 'expires_at': {'$lte': at}})
        row = await db.otp_throttle.find_one_and_update(
            {'_id': key}, {'$inc': {'count': 1}, '$setOnInsert': {'expires_at': at + timedelta(days=1)}},
            upsert=True, return_document=ReturnDocument.AFTER)
        if row['count'] > SITE_FILE_READS_PER_DAY:
            raise HTTPException(429, 'You have read many files today. Try again tomorrow, or add the site by hand.')

    data = await file.read(site_files.MAX_BYTES + 1)
    if len(data) > site_files.MAX_BYTES:
        raise HTTPException(413, f'This file is larger than {site_files.MAX_BYTES // 1024 // 1024} MB. Save it as two files '
                                 'and upload them one after the other.')
    reading = str(uuid.uuid4())

    async def progress(done: int, total: int):
        await db.site_file_reads.update_one({'id': reading}, {'$set': {'done': done, 'total': total, 'seen_at': now()}})

    async def alive():
        while True:
            await asyncio.sleep(30)
            await db.site_file_reads.update_one({'id': reading}, {'$set': {'seen_at': now()}})

    async def work() -> dict:
        beat = asyncio.create_task(alive())
        try:
            found = await site_files.read(data, allow_ai, progress)
        except site_files.SiteFileError as exc:
            out = {'error': str(exc), 'error_status': exc.status}
        except HTTPException as exc:
            out = {'error': exc.detail, 'error_status': exc.status_code}
        except Exception:
            logging.getLogger(__name__).exception('a site file could not be read')
            out = {'error': SITE_FILE_FAILED, 'error_status': 502}
        else:
            out = {'found': found}
            await write_audit(user, 'trial.site_file_read',
                              f"Read {len(found['sites'])} sites from a file for {trial.get('protocol_id') or trial_id}, not saved yet",
                              trial_id=trial_id)
        finally:
            beat.cancel()
        await db.site_file_reads.update_one({'id': reading}, {'$set': {**out, 'seen_at': now()}})
        return out

    await db.site_file_reads.insert_one({'id': reading, 'user_id': user['id'], 'trial_id': trial_id, 'done': 0, 'total': 0,
                                         'created_at': now(), 'seen_at': now()})
    task = asyncio.create_task(work())
    _site_file_tasks.add(task)
    task.add_done_callback(_site_file_tasks.discard)
    await asyncio.wait({task}, timeout=SITE_FILE_WAIT_SEC)
    if task.done():
        return _site_file_answer({'id': reading, **task.result()})
    return _site_file_answer(await db.site_file_reads.find_one({'id': reading}, {'_id': 0}) or {'id': reading})


def _site_file_answer(row: dict) -> dict:
    if row.get('error'):
        raise HTTPException(row['error_status'], row['error'])
    return row.get('found') or {'reading': row['id'], 'done': row.get('done', 0), 'total': row.get('total', 0)}


@api.get('/sponsor/trials/{trial_id}/sites/read-file/{reading}', dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_site_file_answer(trial_id: str, reading: str, user=Depends(current_user)):
    """The answer of a file that is still being read, or how far it is. Only for the person who uploaded it."""
    row = await db.site_file_reads.find_one({'id': reading, 'trial_id': trial_id, 'user_id': user['id']}, {'_id': 0})
    if not row:
        raise HTTPException(404, 'This file is no longer here. Choose it again.')
    if not row.get('found') and not row.get('error') and now() - row['seen_at'].replace(tzinfo=timezone.utc) > SITE_FILE_STALE:
        raise HTTPException(410, SITE_FILE_FAILED)      # the server restarted while it was reading
    return _site_file_answer(row)


class SiteBulkIn(BaseModel):
    sites: List[Dict[str, Any]] = Field(min_length=1, max_length=500)


@api.post('/sponsor/trials/{trial_id}/sites/bulk', dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_add_checked_sites(trial_id: str, body: SiteBulkIn, user=Depends(current_user)):
    """Saves the sites the person has checked, and invites their PIs."""
    return await _add_roster_sites(await _site_file_trial(trial_id, user), body.sites, user)


@api.post('/sponsor/trials/{trial_id}/sites/import',
          dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def sponsor_import_trial_sites(
    trial_id: str,
    file: UploadFile = File(...),
    user=Depends(current_user),
):
    """Import a CSV site roster with explicit per-row success/error results.

    Successful rows use the exact same persistent site-assignment and PI
    invitation workflow as single entry. A malformed row cannot be mistaken
    for an import: it is returned with its 1-based spreadsheet row number and
    validation message.
    """
    import csv
    import io

    trial = await _require_sponsor_trial_detail(trial_id, user)
    if not user.get('org_admin'):
        raise HTTPException(403, 'Only an organization admin can import trial sites')
    filename = (file.filename or '').strip().lower()
    content_type = (file.content_type or '').lower().split(';')[0]
    if not filename.endswith('.csv') and content_type not in (
        'text/csv', 'application/csv', 'application/vnd.ms-excel',
    ):
        raise HTTPException(400, 'Upload a CSV site roster')
    data = await file.read(2 * 1024 * 1024 + 1)
    if not data:
        raise HTTPException(400, 'The uploaded CSV is empty')
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(413, 'Site roster is too large (maximum 2 MB)')
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise HTTPException(400, 'Site roster must be UTF-8 encoded CSV')
    reader = csv.DictReader(io.StringIO(text))
    headers = {
        (header or '').strip().lower() for header in (reader.fieldnames or [])
    }
    required_headers = {'name', 'pi_name', 'pi_email'}
    missing_headers = sorted(required_headers - headers)
    if missing_headers:
        raise HTTPException(
            400, f"Missing required CSV columns: {', '.join(missing_headers)}")

    rows = list(reader)
    if not rows:
        raise HTTPException(400, 'Site roster contains no data rows')
    if len(rows) > 500:
        raise HTTPException(413, 'Site roster may contain at most 500 rows')

    return await _add_roster_sites(trial, rows, user, first_row=2)


@api.get('/smo/dashboard', dependencies=[Depends(require_roles('smo', 'site'))])
@api.get('/site/dashboard', dependencies=[Depends(require_roles('smo', 'site'))])
async def smo_dashboard(user=Depends(current_user)):
    """De-identified OPERATIONAL dashboard for SMO/Site organization members.

    Deliberately separate from the org-admin console: this is available to
    every SMO/Site account and exposes network totals, masked subjects and
    visit workload, while member management, ownership transfer and other
    governance remain in the org-admin console (org_admin only).
    """
    org_name = (user.get('organization') or '').strip()
    if not org_name:
        raise HTTPException(400, 'Your account is not linked to an organization')

    all_trials = await db.trials.find({}, {'_id': 0}).to_list(1000)
    trials = [trial for trial in all_trials if await _can_access_trial(user, trial)]
    trial_ids = [trial['id'] for trial in trials]
    patients = await db.patients.find(
        await trial_access.patients_seen(db, user, trial_ids),
        {'_id': 0, 'id': 1, 'trial_id': 1, 'pi_id': 1, 'crc_id': 1,
         'avatar_initials': 1, 'subject_id': 1, 'status': 1,
         'brief': 1, 'brief_version': 1}).to_list(5000)
    memo: Dict[str, tuple] = {}
    await _set_study_status(patients, memo)

    staff_ids = {
        staff_id for patient in patients
        for staff_id in (patient.get('pi_id'), patient.get('crc_id'))
        if staff_id
    }
    staff_rows = await db.users.find(
        {'id': {'$in': list(staff_ids)}} if staff_ids else {'id': {'$in': []}},
        {'_id': 0, 'id': 1, 'full_name': 1, 'organization': 1,
         'role': 1}).to_list(2000)
    staff = {row['id']: row for row in staff_rows}

    masked_patients = []
    patient_ids = []
    for patient in patients:
        patient_ids.append(patient['id'])
        pi = staff.get(patient.get('pi_id')) or {}
        crc = staff.get(patient.get('crc_id')) or {}
        masked_patients.append({
            'id': patient['id'],
            'subject_id': patient.get('subject_id') or
                          f"SUBJ-{patient['id'][-3:].upper()}",
            'avatar_initials': patient.get('avatar_initials') or '',
            'trial_id': patient.get('trial_id'),
            'site': pi.get('organization') or crc.get('organization') or '',
            'pi_name': pi.get('full_name') or '',
            'status': patient.get('status') or 'active',
        })

    upcoming = []
    legacy_ids = [patient['id'] for patient in patients if patient.get('brief') is None]
    if legacy_ids:
        rows = await db.visit_instances.find({
            'patient_id': {'$in': legacy_ids},
            'status': {'$in': ['scheduled', 'upcoming', 'overdue']},
        }, {'_id': 0}).sort('scheduled_date', 1).to_list(100)
        patient_map = {patient['id']: patient for patient in masked_patients}
        for row in rows:
            patient = patient_map.get(row.get('patient_id')) or {}
            upcoming.append({
                'id': row.get('id'),
                'type': 'overdue_visit' if row.get('status') == 'overdue' else 'visit_today',
                'title': row.get('name') or 'Scheduled visit',
                'subtitle': ' · '.join(filter(None, [
                    patient.get('subject_id'), patient.get('site')])),
                'due': iso(row.get('scheduled_date')),
                'patient_id': row.get('patient_id'),
                'trial_id': row.get('trial_id') or patient.get('trial_id'),
                'priority': 'high' if row.get('status') == 'overdue' else 'medium',
                'status': row.get('status'),
            })
    # Protocol-brief patients: overdue visits and those due in the next 14 days,
    # from their worked-out schedules (de-identified like the rows above).
    upcoming.extend(await _brief_workload_rows(
        [patient for patient in patients if patient.get('brief') is not None],
        {patient['id']: patient for patient in masked_patients}, memo=memo))
    upcoming.sort(key=lambda row: str(row.get('due') or ''))
    upcoming = upcoming[:100]

    organization = await db.organizations.find_one(
        {'name': org_name}, {'_id': 0}) or {}
    network_sites = await db.org_sites.find(
        {'org_id': organization.get('id')},
        {'_id': 0}).sort('name', 1).to_list(500) if organization.get('id') else []
    site_names = {site.get('name') for site in network_sites if site.get('name')}
    site_names.update(patient.get('site') for patient in masked_patients
                      if patient.get('site'))

    sponsors = {trial.get('sponsor_name') for trial in trials
                if trial.get('sponsor_name') and trial.get('sponsor_name') != org_name}
    trial_cards = []
    counts: Dict[str, int] = {}
    for patient in masked_patients:
        counts[patient['trial_id']] = counts.get(patient['trial_id'], 0) + 1
    for trial in trials:
        trial_cards.append({
            **trial,
            'enrolled_count': counts.get(trial['id'], 0),
            'target_enrollment': trial.get('target_enrollment'),
        })

    return serialize({
        'organization': {
            'name': org_name,
            'type': organization.get('type')
                    or ('site' if user.get('role') == 'site' else 'smo'),
            'org_admin': bool(user.get('org_admin')),
        },
        'totals': {
            'trials': len(trials),
            'sites': len(site_names),
            'subjects': len(masked_patients),
            'sponsors': len(sponsors),
        },
        'trials': trial_cards,
        'subjects': masked_patients,
        'tasks': upcoming,
        'sites': network_sites,
    })

async def _brief_workload_rows(patients: list, masked: dict, ahead_days: int = 14, memo: Optional[dict] = None) -> list:
    """SMO/Site workload rows for protocol-brief patients: planned visits whose
    window (else date) has closed (``overdue_visit``) or that fall within the next
    ``ahead_days`` days (``visit_today``), in the legacy rows' shape plus
    ``source: 'brief'``. ``masked``: the de-identified patient rows by id."""
    if not patients:
        return []
    today = local_day.today()
    day, last = today.isoformat(), (today + timedelta(days=ahead_days)).isoformat()
    worked = await brief_routes.schedules_for(db, patients, day, memo)
    rows = []
    for patient in patients:
        _, result = worked.get(patient['id'], (None, {}))
        if result.get('error'):
            continue
        shown = masked.get(patient['id']) or {}
        for visit in result.get('visits') or []:
            date_ = str(visit.get('date') or '')[:10]
            if visit.get('status') != 'planned' or not date_:
                continue
            closes = str(visit.get('latest') or date_)[:10]
            overdue = closes < day
            if not overdue and date_ > last:
                continue
            rows.append({
                'id': f"brief:{patient['id']}:{visit['visit']}#{visit.get('n') or 1}",
                'type': 'overdue_visit' if overdue else 'visit_today',
                'title': visit.get('name') or visit['visit'],
                'subtitle': ' · '.join(filter(None, [shown.get('subject_id'), shown.get('site')])),
                'due': date_,
                'patient_id': patient['id'],
                'trial_id': patient.get('trial_id'),
                'priority': 'high' if overdue else 'medium',
                'status': 'overdue' if overdue else 'upcoming',
                'source': 'brief',
            })
    return rows


async def _persist_schedule_definition(
    trial_id: str,
    schedule: pe.ExtractedSchedule,
    user: dict,
    *,
    source_extraction_id: str,
) -> str:
    """Persist the immutable AI draft without replacing an approved schedule."""
    existing = await db.schedule_definitions.find_one({
        'trial_id': trial_id,
        'source_extraction_id': source_extraction_id,
    }, {'_id': 0, 'id': 1})
    if existing:
        return existing['id']
    definition_id = str(uuid.uuid4())
    document = {
        'id': definition_id,
        'trial_id': trial_id,
        'schema_version': '2.0',
        'status': 'draft_review',
        'classification': (
            schedule.classification.model_dump() if schedule.classification else None),
        'canonical_plan': (
            schedule.canonical_plan.model_dump() if schedule.canonical_plan else None),
        'evidence_facts': [item.model_dump() for item in schedule.evidence_facts],
        'canonical_validation': schedule.canonical_validation,
        'compatibility_visits': [item.model_dump() for item in schedule.visits],
        'verification': {
            'status': schedule.verification_status,
            'confidence': schedule.verification_confidence,
            'issues': schedule.verification_issues,
            'accuracy': schedule.verification_scores,
        },
        'source_extraction_id': source_extraction_id,
        'created_by': user['id'],
        'created_at': now(),
    }
    await db.schedule_definitions.insert_one(document)
    await db.trials.update_one(
        {'id': trial_id},
        {'$set': {'current_schedule_definition_id': definition_id}})
    return definition_id


async def _persist_native_schedule_definition(
    trial_id: str,
    draft: dict,
    user: dict,
    *,
    source_extraction_id: str,
) -> str:
    """Native-pipeline sibling of `_persist_schedule_definition`: the cached
    draft already carries a full `native_schedule` (a UniversalSchedule, not
    a legacy ExtractedSchedule to translate), so this just copies it onto the
    immutable Mongo record `build_canonical_schedule` will later read -
    no second AI call, same "immutable AI draft" discipline as the legacy path.
    """
    existing = await db.schedule_definitions.find_one({
        'trial_id': trial_id,
        'source_extraction_id': source_extraction_id,
    }, {'_id': 0, 'id': 1})
    if existing:
        return existing['id']
    definition_id = str(uuid.uuid4())
    document = {
        'id': definition_id,
        'trial_id': trial_id,
        'schema_version': 'uctsm.v1',
        'status': 'draft_review',
        'native_schedule': draft.get('native_schedule'),
        'native_issues': draft.get('native_issues') or [],
        'native_accountability': draft.get('native_accountability'),
        'pdf_storage_key': draft.get('pdf_storage_key'),
        'pdf_document_hash': draft.get('pdf_document_hash'),
        'file_name': draft.get('file_name') or 'protocol.pdf',
        'option_label': draft.get('option_label') or '',
        'option_description': draft.get('option_description') or '',
        'source_extraction_id': source_extraction_id,
        'created_by': user['id'],
        'created_at': now(),
    }
    await db.schedule_definitions.insert_one(document)
    await db.trials.update_one(
        {'id': trial_id},
        {'$set': {'current_schedule_definition_id': definition_id}})
    return definition_id


def _schedule_extraction_payload(
    schedule: pe.ExtractedSchedule,
    *,
    schedule_definition_id: str | None = None,
) -> dict:
    """Convert an extracted schedule to the existing editor response contract."""
    visits = []
    global_warning = schedule.verification_status == 'needs_review'
    for visit in schedule.visits:
        row = visit.model_dump()
        # Undated ET/Unscheduled visits remain visible but require review. An
        # explicitly absolute hour is independently calculable even when its
        # day offset is null (including Hour 0).
        warning = (
            global_warning
            or bool(row.get('extraction_warning'))
            or not _has_calculable_template_time(row)
        )
        # Never turn an unknown day into baseline. The editor can retain the
        # row as manual-review/undated and save that state explicitly.
        row['anchor_study_day'] = schedule.anchor_study_day
        row['includes_day_zero'] = schedule.includes_day_zero
        row['arm_label'] = row.get('arm') or ''
        # Assessments, paperwork and site logistics arrive in one protocol list.
        # Route them to the editor's two columns instead of copying everything
        # into Clinical Tasks and leaving Admin Tasks permanently empty.
        clinical_tasks, admin_tasks = classify_visit_activities(
            row.get('activities') or [])
        row['clinical_tasks'] = clinical_tasks
        row['admin_tasks'] = admin_tasks
        row['comments'] = ''
        row['extraction_warning'] = warning
        row['review_status'] = 'pending' if warning else row.get('review_status', 'ok')
        row['extracted_from_protocol'] = True
        visits.append(row)
    return {
        'schema_version': '2.0',
        'schedule_definition_id': schedule_definition_id,
        'visits': visits,
        'assumptions': schedule.assumptions,
        'schedule_kind': schedule.schedule_kind,
        'anchor_study_day': schedule.anchor_study_day,
        'includes_day_zero': schedule.includes_day_zero,
        'source_notes': schedule.source_notes,
        'classification': (
            schedule.classification.model_dump() if schedule.classification else None),
        'canonical_plan': (
            schedule.canonical_plan.model_dump() if schedule.canonical_plan else None),
        'evidence_facts': [item.model_dump() for item in schedule.evidence_facts],
        'canonical_validation': schedule.canonical_validation,
        'verification': {
            'status': schedule.verification_status,
            'confidence': schedule.verification_confidence,
            'refinement_count': schedule.verification_iterations,
            'issues': schedule.verification_issues,
            'accuracy': schedule.verification_scores,
        },
    }


@api.post('/trials/{trial_id}/extract-schedule',
          dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def extract_schedule(trial_id: str, file: UploadFile = File(...),
                           schedule_option_id: Optional[str] = Form(None),
                           expected_protocol_id: Optional[str] = Form(None),
                           user=Depends(current_user)):
    """Protocol upload for an existing trial. Trial-ownership scoped. Every
    schedule the protocol prints is compiled from cited facts and stored as a
    draft schedule definition for review (``POST /trials/{id}/uctsm-schedule``
    then builds the canonical draft); nothing is approved here."""
    await _require_uctsm_capability(user, authz_catalog.Capability.SCHEDULE_EXTRACT)
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if user['role'] in ('sponsor', 'cro'):
        owns = await _trial_in_caller_org(user, trial_id)
    else:  # pi
        owns = await _pi_owns_trial(user, trial)
    if not owns:
        raise HTTPException(403, 'You do not have access to this trial')

    ctype = (file.content_type or '').lower()
    if ctype not in ('application/pdf', 'application/octet-stream', ''):
        raise HTTPException(400, 'Upload a PDF protocol document')
    data = await _read_upload_capped(file, pe.MAX_PDF_BYTES, 'Protocol PDF is too large (max 25 MB)')
    if not data:
        raise HTTPException(400, 'The uploaded file is empty')
    if data[:5] != b'%PDF-':
        raise HTTPException(400, 'The uploaded file does not look like a PDF')

    # Expected identity comes from the authorized, persisted trial record; a
    # supplied identifier is validated against it, never trusted over it.
    recorded = [str(trial[key]).strip() for key in ('protocol_id', 'ctri_number')
                if str(trial.get(key) or '').strip()]
    if expected_protocol_id and recorded:
        supplied = identity_runtime.claim_from_text(
            expected_protocol_id, identity_runtime.ClaimSource.SUBMITTED)
        known = {identity_runtime.claim_from_text(
            value, identity_runtime.ClaimSource.TRIAL_RECORD).normalized for value in recorded}
        if supplied is not None and supplied.normalized not in known:
            raise HTTPException(422, detail={
                'code': 'EXPECTED_IDENTITY_CONFLICT',
                'message': 'The supplied protocol identifier does not match this trial\'s '
                           'recorded protocol identifier.'})
    _, entries, identity_view = await _run_protocol_extraction(
        data, file.filename or 'protocol.pdf', user, trial_id=trial_id,
        content_type=ctype or 'application/pdf', trial_record_ids=recorded,
        expected_protocol_id=expected_protocol_id)
    variants = []
    for entry in entries:
        document = entry['document']
        definition_id = await _persist_native_schedule_definition(
            trial_id, document, user, source_extraction_id=document['id'])
        variants.append({
            'schema_version': 'uctsm.v1',
            'schedule_definition_id': definition_id,
            'extraction_id': document['id'],
            'option_id': document['option_id'],
            'option_label': document['option_label'],
            'option_description': document['option_description'],
            'schedule_visit_count': entry['visit_count'],
            'verification': entry['verification'],
            'preview': entry['preview'],
        })
    if len(variants) > 1:
        # The trial's schedule pointer is a deliberate choice, not whichever
        # variant happened to be persisted last.
        await db.trials.update_one(
            {'id': trial_id},
            {'$set': {'current_schedule_definition_id': variants[0]['schedule_definition_id']}})
    await write_audit(
        user, 'trial.extract_schedule',
        f'Extracted {sum(item["schedule_visit_count"] for item in variants)} visit(s) across '
        f'{len(variants)} schedule(s) from protocol PDF for '
        f'{trial.get("protocol_id") or trial_id}', trial_id=trial_id)
    if len(variants) == 1 and entries[0]['option'] is None:
        return {**variants[0], 'needs_schedule_selection': False, 'identity': identity_view}
    return {'needs_schedule_selection': False, 'schedule_variants': variants,
            'identity': identity_view}


@api.post('/trials/{trial_id}/protocol-extractions/{extraction_id}/consume',
          dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def consume_protocol_extraction(
    trial_id: str,
    extraction_id: str,
    user=Depends(current_user),
):
    """Return the schedule produced during Add Trial without another AI call."""
    await _require_uctsm_capability(user, authz_catalog.Capability.SCHEDULE_EXTRACT)
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if user['role'] in ('sponsor', 'cro'):
        owns = await _trial_in_caller_org(user, trial_id)
    else:
        owns = await _pi_owns_trial(user, trial)
    if not owns:
        raise HTTPException(403, 'You do not have access to this trial')

    draft = await db.protocol_extractions.find_one({
        'id': extraction_id,
        'user_id': user['id'],
        'expires_at': {'$gt': now()},
    }, {'_id': 0})
    if not draft:
        raise HTTPException(
            404, 'The prepared protocol schedule expired or is unavailable. '
                 'Upload the PDF again to regenerate it.')
    linked_trial = draft.get('trial_id')
    if linked_trial and linked_trial != trial_id:
        raise HTTPException(409, 'This protocol extraction belongs to another trial')

    # Identity is rechecked at consumption: a draft that never passed the gate
    # (or whose identity is no longer permitted / belongs to another trial) is
    # never attached, whatever the client sends.
    await _require_verified_draft(draft, user, trial_id)

    if draft.get('native_schedule'):
        # Cut Add-Trial over (Phase 2): a native draft has no legacy
        # ExtractedSchedule to parse - build_canonical_schedule reads the
        # persisted native_schedule directly, with no second AI call here.
        await db.protocol_extractions.update_one(
            {'id': extraction_id},
            {'$set': {'trial_id': trial_id, 'consumed_at': now()}})
        definition_id = await _persist_native_schedule_definition(
            trial_id, draft, user, source_extraction_id=extraction_id)
        await write_audit(
            user, 'trial.consume_protocol_extraction',
            f'Reused prepared protocol schedule for '
            f'{trial.get("protocol_id") or trial_id} (native pipeline)',
            trial_id=trial_id, target_id=trial_id)
        return {
            'schema_version': 'uctsm.v1',
            'schedule_definition_id': definition_id,
            'option_id': draft.get('option_id') or '',
            'option_label': draft.get('option_label') or '',
            'option_description': draft.get('option_description') or '',
        }

    try:
        schedule = pe.ExtractedSchedule.model_validate(draft.get('schedule') or {})
    except ValueError as exc:
        raise HTTPException(500, 'The prepared schedule could not be read') from exc
    await db.protocol_extractions.update_one(
        {'id': extraction_id},
        {'$set': {'trial_id': trial_id, 'consumed_at': now()}})
    definition_id = await _persist_schedule_definition(
        trial_id, schedule, user, source_extraction_id=extraction_id)
    await write_audit(
        user, 'trial.consume_protocol_extraction',
        f'Reused prepared protocol schedule for '
        f'{trial.get("protocol_id") or trial_id}',
        trial_id=trial_id, target_id=trial_id)
    return {
        **_schedule_extraction_payload(schedule, schedule_definition_id=definition_id),
        'option_id': draft.get('option_id') or '',
        'option_label': draft.get('option_label') or '',
        'option_description': draft.get('option_description') or '',
    }


async def _require_verified_draft(draft: dict, user: dict, trial_id: str | None) -> None:
    """Consumption-time identity recheck (P2-02): the draft must carry an identity
    that is still permitted for this organization and trial."""
    from app.application.protocol_identity import IdentityBlockedError, IdentityStateError
    identity_id = draft.get('identity_id')
    unverified = {
        'code': 'PROTOCOL_IDENTITY_UNVERIFIED', 'workflow_state': 'UNVERIFIED',
        'message': 'This prepared schedule was not produced under protocol identity '
                   'verification. Upload the protocol again.'}
    if not identity_id:
        raise HTTPException(409, detail=unverified)
    organization = await find_organization_by_name(user.get('organization'))
    organization_id = _identity_org_uuid_for(organization)
    service = await run_in_threadpool(identity_runtime.service)
    try:
        await run_in_threadpool(
            service.require_permitted, organization_id, uuid.UUID(str(identity_id)),
            trial_id=trial_id)
    except IdentityBlockedError as exc:
        if exc.identity.owner_user_id == '':       # no such identity in this organization
            raise HTTPException(409, detail=unverified) from exc
        raise HTTPException(409, detail=identity_runtime.blocked_detail(exc.identity)) from exc
    except IdentityStateError as exc:
        raise HTTPException(409, detail={
            'code': 'PROTOCOL_IDENTITY_TRIAL_MISMATCH', 'workflow_state': 'QUARANTINED',
            'message': str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(409, detail=unverified) from exc


class IdentityResolveIn(BaseModel):
    action: Literal['CORRECT_EXPECTED_IDENTITY', 'CONFIRM_DOCUMENT_IDENTITY',
                    'REJECT', 'KEEP_QUARANTINED']
    reason: str = Field(min_length=1, max_length=2000)
    expected_revision: int = Field(ge=1)
    corrected_identifier: Optional[str] = Field(default=None, max_length=200)


async def _identity_scope(user: dict, identity_id: str):
    """Load an identity inside the caller's organization and trial scope. Anything
    outside it is a plain 404, so existence is never disclosed."""
    organization = await find_organization_by_name(user.get('organization'))
    organization_id = _identity_org_uuid_for(organization)
    try:
        parsed = uuid.UUID(identity_id)
    except ValueError as exc:
        raise HTTPException(404, 'Protocol identity not found') from exc
    service = await run_in_threadpool(identity_runtime.service)
    from app.application.errors import RecordNotFoundError
    try:
        identity, reviews = await run_in_threadpool(service.detail, organization_id, parsed)
    except RecordNotFoundError as exc:
        raise HTTPException(404, 'Protocol identity not found') from exc
    reviewer = await _identity_reviewer(user)
    if not (reviewer or identity.owner_user_id == user['id']):
        raise HTTPException(404, 'Protocol identity not found')
    if identity.trial_id:
        trial = await db.trials.find_one({'id': identity.trial_id}, {'_id': 0})
        if not trial or not await _can_work_on_trial(user, trial):
            raise HTTPException(404, 'Protocol identity not found')
    return service, organization_id, identity, reviews, reviewer


def _review_view(review) -> dict:
    return {
        'id': str(review.id), 'action': review.action.value, 'actor_id': review.actor_id,
        'reason': review.reason, 'expected_revision': review.expected_revision,
        'resulting_revision': review.resulting_revision,
        'classification_before': review.classification_before.value,
        'classification_after': (
            review.classification_after.value if review.classification_after else None),
        'review_status_after': review.review_status_after.value,
        'corrected_identifier': review.corrected_identifier,
        'created_at': review.created_at.isoformat(),
    }


@api.get('/protocol-identities',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def list_protocol_identities(
    review_status: str = Query('PENDING_REVIEW'), user=Depends(current_user),
):
    """The review queue. Reviewers see their organization's items (within trial
    scope); everyone else sees only their own uploads, read-only."""
    from app.application.protocol_identity import ReviewStatus
    organization = await find_organization_by_name(user.get('organization'))
    organization_id = _identity_org_uuid_for(organization)
    wanted = None if review_status.upper() == 'ALL' else review_status.upper()
    try:
        status_filter = ReviewStatus(wanted) if wanted else None
    except ValueError as exc:
        raise HTTPException(422, 'Unknown review status') from exc
    service = await run_in_threadpool(identity_runtime.service)
    rows = await run_in_threadpool(
        lambda: service.list_for_review(organization_id, review_status=status_filter))
    reviewer = await _identity_reviewer(user)
    visible, scope_cache = [], {}
    for row in rows:
        if not reviewer and row.owner_user_id != user['id']:
            continue
        if row.trial_id:
            if row.trial_id not in scope_cache:
                trial = await db.trials.find_one({'id': row.trial_id}, {'_id': 0})
                scope_cache[row.trial_id] = bool(trial and await _can_work_on_trial(user, trial))
            if not scope_cache[row.trial_id]:
                continue
        visible.append(identity_runtime.identity_view(row, reviewer=reviewer))
    return {'items': visible, 'can_review': reviewer}


@api.get('/protocol-identities/{identity_id}',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def get_protocol_identity(identity_id: str, user=Depends(current_user)):
    _, _, identity, reviews, reviewer = await _identity_scope(user, identity_id)
    view = identity_runtime.identity_view(identity, detail=True, reviewer=reviewer)
    view['reviews'] = [_review_view(item) for item in reviews]
    view['can_review'] = reviewer
    return view


async def _resume_identity(service, identity, user: dict) -> dict:
    """Execute the durable resume intent of an APPROVED identity, exactly once.

    The decision and its intent were already committed; this is the side effect
    (reading the stored bytes, one extraction) run outside any database
    transaction. A failure leaves the intent retryable."""
    job = await run_in_threadpool(
        service.claim_resume, identity.organization_id, identity.id)
    if job is None:
        return {'status': 'ALREADY_HANDLED'}
    try:
        if not identity.storage_key:
            raise HTTPException(409, 'The quarantined document is no longer stored')
        data, _content_type = await file_storage.get_storage().open(identity.storage_key)
        is_text = identity.storage_key.endswith('.txt')
        pages = await run_in_threadpool(_extraction_pages, data, is_text=is_text)
        _, entries, reused = await _extract_for_identity(
            data, pages, identity.filename, user, identity, is_text=is_text,
            trial_id=identity.trial_id, owner_user_id=identity.owner_user_id)
    except HTTPException as exc:
        await run_in_threadpool(lambda: service.finish_resume(job, error=str(exc.detail)[:900]))
        retryable = exc.status_code in (502, 503) or (
            isinstance(exc.detail, dict) and exc.detail.get('code') == 'EXTRACTION_IN_PROGRESS')
        return {'status': 'PROVIDER_UNAVAILABLE' if exc.status_code == 503 else 'FAILED',
                'retryable': retryable, 'message': (
                    exc.detail if isinstance(exc.detail, str) else exc.detail.get('message'))}
    except Exception as exc:  # noqa: BLE001
        await run_in_threadpool(lambda: service.finish_resume(job, error=f'{type(exc).__name__}: {exc}'))
        return {'status': 'FAILED', 'retryable': True, 'message': 'The extraction could not be resumed.'}
    await run_in_threadpool(service.finish_resume, job)
    return {'status': 'COMPLETED', 'reused': reused, 'schedule_count': len(entries)}


@api.post('/protocol-identities/{identity_id}/resolve',
          dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def resolve_protocol_identity(
    identity_id: str, body: IdentityResolveIn, user=Depends(current_user),
):
    """A reviewer's decision on a quarantined document. Needs the review
    permission, a reason and the revision the reviewer saw. Approval re-runs the
    deterministic classification and queues extraction once; rejection or an
    unresolved review never resumes it."""
    if not await _identity_reviewer(user):
        raise HTTPException(403, 'Protocol identity review permission is required')
    service, organization_id, identity, _, _ = await _identity_scope(user, identity_id)
    from app.application.errors import StaleRevisionError
    from app.application.protocol_identity import IdentityStateError, ReviewAction
    try:
        outcome = await run_in_threadpool(lambda: service.resolve(
            organization_id=organization_id, identity_id=identity.id, actor_id=user['id'],
            action=ReviewAction(body.action), reason=body.reason,
            expected_revision=body.expected_revision,
            corrected_identifier=body.corrected_identifier))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (StaleRevisionError, IdentityStateError) as exc:
        raise HTTPException(409, str(exc)) from exc
    if not outcome.replayed:
        await write_audit(
            user, 'protocol.identity_review',
            f'{body.action}: {body.reason[:200]}', target_id=str(identity.id),
            **({'trial_id': identity.trial_id} if identity.trial_id else {}))
    resume = None
    if outcome.identity.permitted and outcome.resume_intent_id is not None:
        resume = await _resume_identity(service, outcome.identity, user)
    view = identity_runtime.identity_view(outcome.identity, detail=True, reviewer=True)
    return {'identity': view, 'review': _review_view(outcome.review),
            'replayed': outcome.replayed, 'resume': resume}


@api.post('/protocol-identities/{identity_id}/resume',
          dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def resume_protocol_identity(identity_id: str, user=Depends(current_user)):
    """Retry the extraction of an APPROVED identity whose resume failed (for
    example the provider was down). Idempotent: a completed or running resume is
    reported, never repeated."""
    _, _, identity, _, _ = await _identity_scope(user, identity_id)
    service = await run_in_threadpool(identity_runtime.service)
    if not identity.permitted:
        raise HTTPException(409, detail=identity_runtime.blocked_detail(identity))
    return {'identity': identity_runtime.identity_view(identity),
            'resume': await _resume_identity(service, identity, user)}


@api.get('/protocol-identities/{identity_id}/extraction',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def get_identity_extraction(identity_id: str, user=Depends(current_user)):
    """The prepared schedule(s) of a resolved upload, for its uploader: fresh
    2-hour drafts built from the durable result - no model call."""
    service, organization_id, identity, _, _ = await _identity_scope(user, identity_id)
    if identity.owner_user_id != user['id']:
        raise HTTPException(404, 'Protocol identity not found')
    if identity.blocked:
        raise HTTPException(409, detail=identity_runtime.blocked_detail(identity))
    if identity.extraction_result_id is None:
        raise HTTPException(409, detail={
            'code': 'EXTRACTION_NOT_READY', 'workflow_state': 'RESUME_PENDING',
            'message': 'The reviewed protocol has not been extracted yet.',
            'identity': identity_runtime.identity_view(identity)})
    result = await run_in_threadpool(
        service.result, organization_id, identity.extraction_result_id)
    details, entries = await _materialize_drafts(
        result.payload, identity.filename, identity.owner_user_id, identity,
        trial_id=identity.trial_id)
    extractions = [{
        'extraction_id': entry['document']['id'],
        'option_id': entry['document']['option_id'],
        'option_label': entry['document']['option_label'],
        'option_description': entry['document']['option_description'],
        'schedule_visit_count': entry['visit_count'],
        'preview': entry['preview'], 'verification': entry['verification'],
    } for entry in entries]
    return {'details': details, 'extractions': extractions, 'needs_schedule_selection': False,
            'identity': identity_runtime.identity_view(identity, detail=True)}


@api.get('/trials/{trial_id}/schedule-definition',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc'))])
async def get_schedule_definition(trial_id: str, user=Depends(current_user)):
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    definition_id = trial.get('current_schedule_definition_id')
    if not definition_id:
        raise HTTPException(404, 'No canonical schedule definition exists for this trial')
    definition = await db.schedule_definitions.find_one(
        {'id': definition_id, 'trial_id': trial_id}, {'_id': 0})
    if not definition:
        raise HTTPException(404, 'Canonical schedule definition was not found')
    return serialize(definition)

# Doc 9 / Phase 4: the sponsor's manual visit-TEMPLATE editor
# (`sponsor/visit-schedule.tsx`) and the `POST/PUT/DELETE /visits`,
# `GET /trials/{id}/visits` endpoints that powered it are retired - schedules
# are built only from protocol extraction now (see `add-trial.tsx`), reviewed
# and corrected through the canonical engine (`ProtocolScheduleScreen`,
# `ProtocolReviewScreen`), never hand-typed from scratch. `db.visits` itself,
# and every OTHER endpoint that reads it (`/schedule-preview`, `/substudies`,
# `/arms`, `/visits/mine*`), are untouched - each has its own, still-live
# caller unrelated to the deleted editor.

@api.post('/trials/{trial_id}/schedule-preview')
async def preview_trial_schedule(trial_id: str, body: SchedulePreviewIn,
                                 user=Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))):
    """Calculate the selected trial's real protocol schedule before enrollment.

    This is intentionally read-only: staff must review the same template-based
    dates that will be copied to the patient only after invitation acceptance.
    """
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    try:
        baseline = datetime.fromisoformat(body.baseline_date)
    except ValueError:
        raise HTTPException(400, 'baseline_date must be an ISO 8601 date or datetime')
    if baseline.tzinfo is None:
        baseline = baseline.replace(tzinfo=timezone.utc)
    if trial.get('uctsm_trial_id'):
        organization = await find_organization_by_name(user.get('organization'))
        if not organization or not organization.get('id'):
            raise HTTPException(403, 'No organization context is available')
        try:
            return await run_in_threadpool(
                _preview_canonical_enrolment_sync, trial, body, organization['id'], baseline.date())
        except (KeyError, RuntimeError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from exc
    templates = await db.visits.find({'trial_id': trial_id}, {'_id': 0}) \
                               .sort('visit_number', 1).to_list(500)
    if not templates:
        raise HTTPException(409, 'This trial has no published visit schedule yet')
    preview = _build_schedule_preview(templates, baseline, body.arm_label, body.substudy_label)
    if not preview:
        raise HTTPException(409, 'No visit templates match the selected trial arm/substudy')
    return {
        'baseline_date': iso(baseline),
        'arm_label': body.arm_label or '',
        'substudy_label': body.substudy_label or '',
        'visits': preview,
    }


async def _require_schedule_owner(user: dict, trial: dict):
    """Trial-ownership gate shared by the schedule CRUD endpoints. sponsor/cro
    own via their org (_trial_in_caller_org); pi owns via _pi_owns_trial. Raises
    403 for a foreign trial (fail-closed)."""
    if user['role'] in ('sponsor', 'cro'):
        owns = await _trial_in_caller_org(user, trial['id'])
    else:  # pi
        owns = await _pi_owns_trial(user, trial)
    if not owns:
        raise HTTPException(403, 'You do not have access to this trial')


@api.get('/trials/{trial_id}/substudies',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def list_trial_substudies(trial_id: str, user=Depends(current_user)):
    """The distinct substudy_label values saved on this trial's visits, for
    the enrollment substudy picker. Empty for every ordinary,
    single-schedule trial — the picker only ever appears when there's
    something to actually choose between."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    labels = await db.visits.distinct('substudy_label', {'trial_id': trial_id})
    return sorted(label for label in labels if label)


@api.get('/trials/{trial_id}/arms',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def list_trial_arms(trial_id: str, user=Depends(current_user)):
    """The distinct arm_label values saved on this trial's visits, for the
    enrollment arm picker. Empty for every ordinary, single-arm/shared
    trial — the picker only ever appears when there's something to
    actually choose between."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    labels = await db.visits.distinct('arm_label', {'trial_id': trial_id})
    return sorted(label for label in labels if label)


async def _patient_care_context(patient) -> dict:
    """Site + PI contact for a patient, joined from their assigned PI user.

    Enriches GET /visits/mine so the mobile app renders the real site name and
    PI (name / phone / email for tel:+mailto: links) instead of hardcoding
    "AIIMS Delhi / Dr. Sharma". All keys are always present (empty string when
    the patient has no PI assigned) so the client can rely on the shape."""
    ids = [value for value in (patient.get('pi_id'), patient.get('crc_id')) if value]
    staff_rows = await db.users.find(
        {'id': {'$in': ids}}, {'_id': 0}).to_list(2) if ids else []
    staff = {row['id']: row for row in staff_rows}
    pi = staff.get(patient.get('pi_id')) or {}
    crc = staff.get(patient.get('crc_id')) or {}
    contact = crc or pi
    return {
        'pi_id': pi.get('id') or '',
        'site': pi.get('organization') or crc.get('organization') or '',
        'pi_name': pi.get('full_name') or '',
        'pi_phone': pi.get('phone') or '',
        'pi_email': pi.get('email') or '',
        'crc_id': crc.get('id') or '',
        'crc_name': crc.get('full_name') or '',
        'crc_phone': crc.get('phone') or '',
        'crc_email': crc.get('email') or '',
        'assigned_contact_id': contact.get('id') or '',
        'assigned_contact_name': contact.get('full_name') or '',
        'assigned_contact_role': contact.get('role') or '',
    }

async def _trial_checklist_map(trial_id) -> dict:
    """Map of visit-template id -> its `checklist` prep steps (empty list when
    the template carries none), used to enrich per-patient visit instances."""
    tpls = await db.visits.find({'trial_id': trial_id},
                                {'_id': 0, 'id': 1, 'checklist': 1}).to_list(500)
    return {t['id']: (t.get('checklist') or []) for t in tpls}


def _structured_visit_procedures(template: dict, instance: dict) -> list:
    """Return patient-safe structured procedure rows without inventing copy."""
    source = (
        template.get('procedures')
        or template.get('activities')
        or instance.get('procedures')
        or instance.get('activities')
        or []
    )
    rows = []
    for index, item in enumerate(source):
        if isinstance(item, dict):
            label = str(
                item.get('label') or item.get('name') or item.get('title') or ''
            ).strip()
            description = str(
                item.get('description') or item.get('detail') or ''
            ).strip()
        else:
            label = str(item).strip()
            description = ''
        if label:
            rows.append({
                'id': str(item.get('id') if isinstance(item, dict) and item.get('id')
                          else f'procedure-{index + 1}'),
                'label': label,
                'description': description,
            })
    return rows


async def _patient_visit_detail(patient: dict, visit: dict) -> dict:
    """Enrich an owned visit instance/template for the patient detail screen."""
    template_id = visit.get('visit_template_id') or visit.get('id')
    template = await db.visits.find_one({'id': template_id}, {'_id': 0}) or {}
    trial = await db.trials.find_one(
        {'id': visit.get('trial_id') or patient.get('trial_id')}, {'_id': 0}) or {}
    care = await _patient_care_context(patient)
    completed_by = {}
    if visit.get('completed_by'):
        completed_by = await db.users.find_one(
            {'id': visit['completed_by']}, {'_id': 0}) or {}
    scheduled = visit.get('scheduled_date')
    window_days = visit.get('window_days')
    if window_days is None:
        window_days = template.get('window_days')
    window_width = int(window_days or 0)
    window_start = visit.get('window_start')
    window_end = visit.get('window_end')
    if scheduled and (not window_start or not window_end):
        try:
            parsed = scheduled if isinstance(scheduled, datetime) else datetime.fromisoformat(
                str(scheduled).replace('Z', '+00:00'))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            window_start = window_start or parsed - timedelta(days=window_width)
            window_end = window_end or parsed + timedelta(days=window_width)
        except (TypeError, ValueError):
            pass
    preparation = template.get('checklist') or visit.get('checklist') or []
    return serialize({
        **template,
        **visit,
        **care,
        'protocol_id': trial.get('protocol_id') or '',
        'phase': trial.get('phase') or '',
        'indication': trial.get('condition') or trial.get('indication') or '',
        'visit_type': (
            visit.get('visit_type') or template.get('visit_type')
            or visit.get('type') or template.get('type') or ''
        ),
        'location': (
            visit.get('location') or template.get('location') or care.get('site') or ''
        ),
        'window_start': window_start,
        'window_end': window_end,
        'window_days': window_days,
        'completion_timestamp': visit.get('completed_at'),
        'clinician_id': completed_by.get('id') or '',
        'clinician_name': (
            completed_by.get('full_name') or visit.get('completed_by_name') or ''
        ),
        'clinician_role': completed_by.get('role') or '',
        'procedures': _structured_visit_procedures(template, visit),
        'preparation': preparation,
        'checklist': preparation,
    })

async def _apply_canonical_dates(patient: dict, rows: list) -> list:
    """Overlay the canonical engine's visit dates when this trial has cut over.

    Returns `rows` untouched unless the trial is explicitly in ENGINE read mode,
    which requires a recorded parity run that matched for every patient on the
    version they are pinned to. Any failure here also returns the rows untouched:
    a schedule read must not break because the canonical side is unavailable.

    Only dates move. The operational documents keep their identity, comments,
    tasks and workflow state, so reverting is instant and nothing is lost.
    """
    if not rows or not patient or not patient.get('trial_id'):
        return rows
    try:
        from sqlalchemy import select as _select
        from app.db import models as _db
        from app.db.base import get_session
        from app.services.operational_read import apply_engine_dates
        from app.services.parity_service import (
            READ_MODE_ENGINE, ParityService, read_mode_for_trial,
        )
        from app.services.schedule_service import PatientScheduleService
    except Exception:
        return rows

    def _read():
        for session in get_session():
            try:
                if read_mode_for_trial(session, str(patient['trial_id'])) != READ_MODE_ENGINE:
                    return None
                linked = session.scalar(_select(_db.Patient).where(
                    _db.Patient.external_patient_id == str(patient.get('id')),
                ))
                if linked is None or linked.current_schedule_version_id is None:
                    return None
                # AD-10: a GET must never move a patient's dates. This used to
                # call the persisting evaluate() and commit it on every read -
                # an unattributed, unaudited schedule write as a side effect of
                # someone viewing their own visits. current_events() only reads
                # whatever the last legitimate, gated evaluation (enrolment or
                # a confirmed impact proposal) already materialized.
                events = PatientScheduleService(session).current_events(
                    linked.id, linked.current_schedule_version_id,
                )
                return ParityService(session)._engine_rows(linked, events)
            finally:
                session.close()
        return None

    try:
        engine_rows = await asyncio.to_thread(_read)
    except Exception:
        logging.getLogger(__name__).exception(
            'canonical visit dates unavailable; serving operational dates')
        return rows
    if not engine_rows:
        return rows
    return apply_engine_dates(rows, engine_rows)


@api.get('/visits/mine')
async def my_visits(user=Depends(current_user)):
    """Return upcoming/completed visits for the logged-in patient.

    Served from the patient's own `visit_instances` (created at enrollment /
    startup migration). Falls back to on-the-fly template computation for
    legacy patient records that were never materialized, keeping the exact
    field names the mobile app already consumes. Each visit is additively
    enriched with site/pi_name/pi_phone/pi_email (joined from the patient's PI)
    and the visit template's `checklist`."""
    if user['role'] != 'patient':
        return []
    patient = next(iter(await _own_patient_records(user)), None)
    if not patient: return []
    care = await _patient_care_context(patient)
    checklists = await _trial_checklist_map(patient['trial_id'])
    instances = _order_visit_instances(
        await db.visit_instances.find({'patient_id': patient['id']}, {'_id': 0}).to_list(200))
    if instances:
        instances = await _apply_canonical_dates(patient, instances)
        return [{**(await _ensure_visit_instance_workflow(inst)), **care,
                 'checklist': checklists.get(inst.get('visit_template_id'), [])}
                for inst in instances]
    visits = await db.visits.find({'trial_id': patient['trial_id']}, {'_id': 0}).sort('visit_number', 1).to_list(200)
    completed = set(patient.get('completed_visit_ids', []))
    result = []
    try:
        base_date = _patient_visit_anchor(patient)
        anchor_error = None
    except ValueError as exc:
        base_date = None
        anchor_error = exc
    for v in visits:
        try:
            if anchor_error is not None:
                raise anchor_error
            scheduled = _calculate_template_datetime(base_date, v)
            scheduled_end = _calculate_template_end_datetime(base_date, v, scheduled)
            window_start, window_end = _schedule_window(v, scheduled)
            operational_status = 'completed' if v['id'] in completed else 'planned'
            manual_review_reason = ''
        except (TypeError, ValueError) as exc:
            scheduled = scheduled_end = window_start = window_end = None
            operational_status = (
                'completed' if v['id'] in completed else 'manual_review')
            manual_review_reason = str(exc)
        display_status = _effective_visit_status({
            'operational_status': operational_status,
            'scheduled_date': scheduled,
            'window_start': window_start,
            'window_end': window_end,
        })
        result.append({
            **v, **care,
            'patient_id': patient['id'],
            'scheduled_date': iso(scheduled),
            'scheduled_end': iso(scheduled_end),
            'window_start': iso(window_start),
            'window_end': iso(window_end),
            'checklist': v.get('checklist') or [],
            'status': display_status,
            'operational_status': operational_status,
            'manual_review_reason': manual_review_reason,
        })
    return result


@api.get('/visits/mine/{visit_id}')
async def my_visit_detail(visit_id: str, user=Depends(current_user)):
    """Return exactly one visit owned by the logged-in patient.

    A real but foreign visit is a 403; an unknown visit is a 404. This prevents
    the detail UI from downloading the whole schedule and selecting a fallback.
    """
    if user.get('role') != 'patient':
        raise HTTPException(403, 'Patient access required')
    patient = next(iter(await _own_patient_records(user)), None)
    if not patient:
        raise HTTPException(404, 'Patient record not found')
    visit = await db.visit_instances.find_one({'id': visit_id}, {'_id': 0})
    if visit:
        if visit.get('patient_id') != patient.get('id'):
            raise HTTPException(403, 'You do not have access to this visit')
        visit = await _ensure_visit_instance_workflow(visit)
        return await _patient_visit_detail(patient, visit)

    # Legacy patients may still render template IDs until instances are
    # materialized. Only allow a template from this patient's enrolled trial.
    template = await db.visits.find_one({'id': visit_id}, {'_id': 0})
    if not template:
        raise HTTPException(404, 'Visit not found')
    if template.get('trial_id') != patient.get('trial_id'):
        raise HTTPException(403, 'You do not have access to this visit')
    legacy_rows = await my_visits(user)
    legacy = next((row for row in legacy_rows if row.get('id') == visit_id), None)
    if not legacy:
        raise HTTPException(404, 'Visit not found')
    return await _patient_visit_detail(patient, legacy)

# ── Visit instances (per-patient copies of the trial's visit templates) ─────
# The shared `visits` docs are TEMPLATES. Mutating them per patient would leak
# one patient's completion into every other patient's schedule, so on enrollment
# each patient gets their own `visit_instances` rows, and all per-patient
# updates go through PATCH /visit-instances/{id}.

def _patient_visit_anchor(patient) -> datetime:
    """The date a patient's visit schedule anchors on: their baseline date when
    present, else the explicit enrolment date for legacy/seed patients.

    Never substitutes the current date. Missing or invalid clinical anchors must
    remain visibly unresolved so downstream materialization can require review.
    """
    if not patient:
        raise ValueError('Patient record is unavailable; visit anchor is unresolved')
    for cand in (patient.get('baseline_date'), patient.get('enrolled_date')):
        if cand:
            try:
                if isinstance(cand, datetime):
                    base = cand
                elif isinstance(cand, date):
                    base = datetime.combine(cand, datetime.min.time())
                else:
                    base = datetime.fromisoformat(str(cand).replace('Z', '+00:00'))
                if base.tzinfo is None:
                    base = base.replace(tzinfo=timezone.utc)
                return base
            except (TypeError, ValueError, OverflowError):
                continue
    raise ValueError(
        'Patient has no valid baseline_date or enrolled_date; visit dates require manual review')


def _schedule_window(template: dict, scheduled: datetime) -> tuple[datetime, datetime]:
    """Return a protocol visit window, preserving asymmetric windows when set."""
    symmetric = int(template.get('window_days') or 0)
    before = template.get('window_before')
    after = template.get('window_after')
    before_days = symmetric if before is None else int(before)
    after_days = symmetric if after is None else int(after)
    if before_days < 0 or after_days < 0:
        raise ValueError('Visit windows cannot be negative')
    return scheduled - timedelta(days=before_days), scheduled + timedelta(days=after_days)


def _normalized_template_timing(template: dict) -> tuple[dict, Optional[str]]:
    """Apply deterministic simple-Day conversion without mutating the caller.

    Historical rows have no complete numbering convention and pass through
    unchanged. Newly extracted rows with an exact ``Day N`` label are corrected
    from that evidence before persistence or date calculation.
    """
    normalized = dict(template)
    try:
        derived = pe.simple_day_label_offset(
            normalized.get('source_day_label'),
            anchor_study_day=normalized.get('anchor_study_day'),
            includes_day_zero=normalized.get('includes_day_zero'),
        )
        derived_range = pe.simple_day_label_range_offsets(
            normalized.get('source_day_label'),
            anchor_study_day=normalized.get('anchor_study_day'),
            includes_day_zero=normalized.get('includes_day_zero'),
        )
    except ValueError as exc:
        normalized['day_offset'] = None
        normalized['day_end'] = None
        return normalized, str(exc)
    if derived_range is not None:
        start, end = derived_range
        previous = (normalized.get('day_offset'), normalized.get('day_end'))
        normalized['day_offset'], normalized['day_end'] = start, end
        if previous[0] not in (None, start) or previous[1] not in (None, end):
            return normalized, (
                f"Corrected day range {previous} to ({start}, {end}) from "
                f"{normalized.get('source_day_label')}")
        return normalized, None
    if derived is None:
        return normalized, None
    previous = normalized.get('day_offset')
    normalized['day_offset'] = derived
    warning = None
    if previous is not None and previous != derived:
        warning = (
            f"Corrected day_offset {previous} to {derived} from "
            f"{normalized.get('source_day_label')}")
    return normalized, warning


def _has_calculable_template_time(template: dict) -> bool:
    """Whether a template can produce a date without guessing baseline."""
    if template.get('day_offset') is not None:
        return True
    hour = template.get('hour_offset')
    if hour is None:
        return False
    return template.get('hour_offset_basis') == 'absolute'


def _calculate_template_datetime(anchor: datetime, template: dict) -> datetime:
    """Calculate from the canonical offset and explicit hour interpretation."""
    normalized, numbering_warning = _normalized_template_timing(template)
    if numbering_warning and normalized.get('day_offset') is None:
        raise ValueError(numbering_warning)
    offset = normalized.get('day_offset')
    hour = normalized.get('hour_offset')
    basis = normalized.get('hour_offset_basis')
    if offset is None and basis != 'absolute':
        raise ValueError('Visit has no calculable day offset')
    # day_offset above is a 30-day/365-day approximation of a protocol
    # Month/Year label. Now that a real patient anchor date exists, exact
    # calendar math (true month lengths, leap years) beats that
    # approximation, so prefer it whenever the visit carries no separate
    # hour-level timing that the approximation path would otherwise apply.
    calendar_value = normalized.get('calendar_offset_value')
    calendar_unit = normalized.get('calendar_offset_unit')
    if calendar_value is not None and calendar_unit in ('month', 'year') and hour is None:
        return apply_temporal_amount(
            anchor, TemporalAmount(value=calendar_value, unit=calendar_unit))
    elapsed = pe.canonical_elapsed_time(
        int(offset) if offset is not None else None,
        normalized.get('hour_offset'),
        normalized.get('hour_offset_basis'),
    )
    return anchor + elapsed


def _calculate_template_end_datetime(
    anchor: datetime, template: dict, scheduled: Optional[datetime],
) -> Optional[datetime]:
    """Calculate an optional multi-day/hour-range end from the same anchor."""
    normalized, numbering_warning = _normalized_template_timing(template)
    if numbering_warning and normalized.get('day_offset') is None:
        raise ValueError(numbering_warning)
    if normalized.get('hour_end') is not None:
        end = anchor + pe.canonical_elapsed_time(
            normalized.get('day_offset'), normalized.get('hour_end'),
            normalized.get('hour_offset_basis'))
    elif normalized.get('day_end') is not None:
        end = anchor + timedelta(days=int(normalized['day_end']))
    else:
        return None
    if scheduled is not None and end < scheduled:
        raise ValueError('Visit end cannot be before its scheduled start')
    return end


def _template_matches_arm(template: dict, arm_label: Optional[str]) -> bool:
    template_arm = str(template.get('arm_label') or template.get('arm') or '').strip().lower()
    selected_arm = str(arm_label or '').strip().lower()
    return not template_arm or template_arm == selected_arm


def _template_matches_substudy(template: dict, substudy_label: Optional[str]) -> bool:
    """Same "blank matches everyone" shape as _template_matches_arm, scoped
    to which independent Schedule of Assessments (substudy) a template
    belongs to. A template with no substudy_label (every ordinary,
    single-schedule trial) matches every patient regardless of their own
    substudy_label."""
    template_substudy = str(template.get('substudy_label') or '').strip().lower()
    selected_substudy = str(substudy_label or '').strip().lower()
    return not template_substudy or template_substudy == selected_substudy


def _build_schedule_preview(
    templates: List[dict], baseline: datetime,
    arm_label: Optional[str] = '', substudy_label: Optional[str] = '',
) -> List[dict]:
    """Deterministically calculate a reviewable schedule without writing data."""
    rows = []
    for template in templates:
        if not _template_matches_arm(template, arm_label):
            continue
        if not _template_matches_substudy(template, substudy_label):
            continue
        try:
            scheduled = _calculate_template_datetime(baseline, template)
            scheduled_end = _calculate_template_end_datetime(
                baseline, template, scheduled)
            window_start, window_end = _schedule_window(template, scheduled)
            status = 'planned'
            warning = ''
        except (TypeError, ValueError) as exc:
            scheduled = scheduled_end = window_start = window_end = None
            status = 'manual_review'
            warning = str(exc)
        rows.append({
            'visit_template_id': template.get('id'),
            'visit_number': template.get('visit_number'),
            'name': template.get('name') or 'Visit',
            'source_day_label': template.get('source_day_label') or '',
            'day_offset': template.get('day_offset'),
            'day_end': template.get('day_end'),
            'calendar_offset_value': template.get('calendar_offset_value'),
            'calendar_offset_unit': template.get('calendar_offset_unit'),
            'hour_offset': template.get('hour_offset'),
            'hour_offset_basis': template.get('hour_offset_basis'),
            'hour_end': template.get('hour_end'),
            'relative_to': template.get('relative_to'),
            'relative_offset_days': template.get('relative_offset_days'),
            'period': template.get('period'),
            'arm_label': template.get('arm_label') or template.get('arm') or '',
            'substudy_label': template.get('substudy_label') or '',
            'scheduled_date': iso(scheduled),
            'scheduled_end': iso(scheduled_end),
            'window_start': iso(window_start),
            'window_end': iso(window_end),
            'status': status,
            'manual_review_reason': warning,
        })
    return rows


def _resolve_relative_template_offsets(templates: List[dict]) -> List[dict]:
    """Recompute persisted relative visits to a fixed point.

    A target edit or rename must never leave a dependent visit carrying a stale
    absolute offset. Resolution is arm/period scoped; ambiguous, missing, and
    circular targets become explicitly undated/manual-review rows.
    """
    rows = [dict(template) for template in templates]
    by_name: Dict[str, List[dict]] = {}
    for row in rows:
        by_name.setdefault(str(row.get('name') or '').strip().lower(), []).append(row)

    pending = []
    for row in rows:
        if row.get('relative_to') and row.get('relative_offset_days') is not None:
            row['_previous_day_offset'] = row.get('day_offset')
            row['_previous_day_end'] = row.get('day_end')
            row['day_offset'] = None
            row['day_end'] = None
            pending.append(row)
        else:
            normalized, _ = _normalized_template_timing(row)
            row.update({
                'day_offset': normalized.get('day_offset'),
                'day_end': normalized.get('day_end'),
            })

    for _ in range(len(pending) + 1):
        progressed = False
        for row in list(pending):
            matches = by_name.get(
                str(row.get('relative_to') or '').strip().lower(), [])
            scoped = [candidate for candidate in matches if
                      (candidate.get('arm_label') or candidate.get('arm') or '') ==
                      (row.get('arm_label') or row.get('arm') or '') and
                      (candidate.get('period') or '') == (row.get('period') or '')]
            target = scoped[0] if len(scoped) == 1 else (
                matches[0] if len(matches) == 1 else None)
            if target is None or target.get('day_offset') is None:
                continue
            new_start = int(target['day_offset']) + int(row['relative_offset_days'])
            old_start = row.pop('_previous_day_offset', None)
            old_end = row.pop('_previous_day_end', None)
            row['day_offset'] = new_start
            if old_start is not None and old_end is not None:
                row['day_end'] = new_start + int(old_end) - int(old_start)
            pending.remove(row)
            progressed = True
        if not pending or not progressed:
            break

    for row in rows:
        if row in pending:
            row['_relative_resolution_warning'] = (
                f"Relative target '{row.get('relative_to')}' is missing, ambiguous, "
                "or undated for this arm/period.")
        row.pop('_previous_day_offset', None)
        row.pop('_previous_day_end', None)
    return rows


async def _recompute_relative_templates(trial_id: str) -> int:
    """Persist and re-materialize relative visits affected by a template edit."""
    templates = await db.visits.find(
        {'trial_id': trial_id}, {'_id': 0}).sort('visit_number', 1).to_list(500)
    resolved = _resolve_relative_template_offsets(templates)
    changed = 0
    originals = {row.get('id'): row for row in templates}
    for row in resolved:
        original = originals.get(row.get('id')) or {}
        warning = row.pop('_relative_resolution_warning', None)
        updates = {}
        for field in ('day_offset', 'day_end'):
            if row.get(field) != original.get(field):
                updates[field] = row.get(field)
        if warning:
            updates.update({
                'extraction_warning': True,
                'review_status': 'pending',
            })
        if not updates:
            continue
        await db.visits.update_one({'id': row['id']}, {'$set': updates})
        fresh = {**original, **updates}
        await _rematerialize_template_change(fresh)
        changed += 1
    return changed


_VISIT_TIMING_FIELDS = (
    'day_offset', 'day_end', 'hour_offset', 'hour_offset_basis', 'hour_end',
    'source_day_label', 'anchor_study_day', 'includes_day_zero', 'relative_to',
    'relative_offset_days', 'period', 'arm_label', 'arm', 'window_before',
    'window_after',
)


def _visit_timing_snapshot(template: dict) -> dict:
    """Copy additive protocol timing evidence onto a patient visit instance."""
    return {field: template.get(field) for field in _VISIT_TIMING_FIELDS
            if field in template}


def _visit_task_snapshot(template: dict, kind: str, tasks: list) -> list:
    """Create deterministic task rows for a per-patient visit instance.

    IDs are derived from template + task kind + original position, so repeated
    materialization/migration produces the same identity while duplicate labels
    remain distinct.
    """
    template_id = str(template.get('id') or template.get('visit_template_id') or '')
    rows = []
    for index, item in enumerate(tasks or []):
        if isinstance(item, dict):
            label = str(item.get('label') or item.get('name') or item.get('title') or '').strip()
        else:
            label = str(item).strip()
        if not label:
            continue
        stable = str(uuid.uuid5(
            uuid.NAMESPACE_URL,
            f'mtb:visit-task:{template_id}:{kind}:{index}:{label}',
        ))
        rows.append({
            'id': stable,
            'label': label,
            'completed': False,
            'completed_by': None,
            'completed_by_name': None,
            'completed_at': None,
        })
    return rows


def _effective_visit_status(instance: dict) -> str:
    """Return the approved display status without overwriting explicit history."""
    status = instance.get('operational_status') or instance.get('status') or 'planned'
    if status not in ('scheduled', 'upcoming', 'planned'):
        return status
    due = instance.get('window_end') or instance.get('scheduled_date')
    if isinstance(due, str):
        try:
            due = datetime.fromisoformat(due.replace('Z', '+00:00'))
        except ValueError:
            due = None
    if isinstance(due, datetime):
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        if due < local_day.start_of_today():                  # the last day of the window still counts
            return 'overdue'
    window_start = instance.get('window_start') or instance.get('scheduled_date')
    if isinstance(window_start, str):
        try:
            window_start = datetime.fromisoformat(window_start.replace('Z', '+00:00'))
        except ValueError:
            window_start = None
    if isinstance(window_start, datetime):
        if window_start.tzinfo is None:
            window_start = window_start.replace(tzinfo=timezone.utc)
        if window_start < local_day.start_of_today() + timedelta(days=1):
            return 'due'
    return 'planned'


def _instance_scheduled_datetime(instance: dict):
    """The instance's scheduled date as an aware datetime, or None."""
    scheduled = instance.get('scheduled_date')
    if isinstance(scheduled, str):
        try:
            scheduled = datetime.fromisoformat(scheduled.replace('Z', '+00:00'))
        except ValueError:
            return None
    if not isinstance(scheduled, datetime):
        return None
    return scheduled if scheduled.tzinfo else scheduled.replace(tzinfo=timezone.utc)


def _instance_seq_value(instance: dict) -> float:
    """The instance's ordering number, tolerating the fractional seq an
    inserted visit carries so it can sit between two protocol visits."""
    raw = instance.get('seq')
    if raw is None:
        raw = instance.get('visit_number')
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def _visit_instance_order_key(instance: dict) -> tuple:
    """Order a patient's visit instances the way a calendar reads them.

    Dated visits come first in date order, so a visit added or re-dated
    mid-trial lands *between* its neighbours rather than being pushed to the
    top or the bottom of the timeline. Visits with no calculable date
    (manual review) sit at the end in protocol order, where they cannot be
    mistaken for the next thing due. `seq` is the tie-break, so an inserted
    visit's fractional seq still resolves a same-day tie against the protocol
    visit it was added beside.
    """
    scheduled = _instance_scheduled_datetime(instance)
    seq = _instance_seq_value(instance)
    if scheduled is None:
        return (1, datetime.max.replace(tzinfo=timezone.utc), seq)
    return (0, scheduled, seq)


def _order_visit_instances(rows: list) -> list:
    """Sort visit instances chronologically (see _visit_instance_order_key)."""
    return sorted(rows or [], key=_visit_instance_order_key)


def _insertion_seq(instances: list, scheduled: datetime) -> float:
    """The ordering number that drops a newly added visit BETWEEN the visits
    it falls between by date.

    Returns the midpoint of its two dated neighbours' seq values, so the added
    visit keeps its place for every consumer that still reads `seq` — and so
    the protocol visits either side keep the numbers the site already knows
    them by, instead of everything after the insertion point shifting up one.
    """
    dated = sorted(
        ((when, _instance_seq_value(item)) for item in instances or []
         if (when := _instance_scheduled_datetime(item)) is not None),
        key=lambda pair: pair,
    )
    before = [seq for when, seq in dated if when <= scheduled]
    after = [seq for when, seq in dated if when > scheduled]
    if before and after:
        low, high = max(before), min(after)
        return (low + high) / 2 if high > low else low + 0.5
    if before:
        return max(before) + 1
    if after:
        return min(after) - 1
    return 1.0


async def _ensure_visit_instance_workflow(instance: dict) -> dict:
    """Lazily migrate legacy instances to per-visit task/comment snapshots."""
    if not instance:
        return instance
    missing_tasks = 'clinical_tasks' not in instance or 'admin_tasks' not in instance
    missing_comments = 'comments' not in instance
    updates: Dict = {}
    if missing_tasks:
        template = await db.visits.find_one(
            {'id': instance.get('visit_template_id')}, {'_id': 0}) or {}
        if 'clinical_tasks' not in instance:
            updates['clinical_tasks'] = _visit_task_snapshot(
                template or instance, 'clinical', template.get('clinical_tasks') or [])
        if 'admin_tasks' not in instance:
            updates['admin_tasks'] = _visit_task_snapshot(
                template or instance, 'admin', template.get('admin_tasks') or [])
    if missing_comments:
        updates['comments'] = []
    if updates:
        await db.visit_instances.update_one({'id': instance['id']}, {'$set': updates})
        instance = {**instance, **updates}
    return {**instance, 'status': _effective_visit_status(instance)}


async def materialize_visit_instances(patient) -> int:
    """Create one visit_instance per trial visit template for `patient`.

    Idempotent per patient (no-op if any instances already exist). Honors the
    legacy `completed_visit_ids` list so migrated patients keep their history;
    otherwise status derives from the scheduled date vs. now (matching the old
    GET /visits/mine computation). Returns the number of instances created.
    """
    if not patient or not patient.get('id') or not patient.get('trial_id'):
        return 0
    if await db.visit_instances.count_documents({'patient_id': patient['id']}, limit=1):
        return 0
    templates = await db.visits.find({'trial_id': patient['trial_id']}, {'_id': 0}) \
                               .sort('visit_number', 1).to_list(500)
    # A patient enrolled under a specific substudy (a trial with more than
    # one independent Schedule of Assessments) only ever gets that
    # substudy's own visits materialized — never the other substudies'.
    # An untagged template (every ordinary, single-schedule trial) still
    # matches every patient, so this is a no-op everywhere else.
    # A patient enrolled under a specific arm/sequence (a trial whose visit
    # templates are arm-tagged) only ever gets that arm's own visits
    # materialized — never another arm's. An untagged template (every
    # ordinary, single-arm/shared trial) still matches every patient, so
    # this is a no-op everywhere else.
    templates = [t for t in templates
                 if _template_matches_substudy(t, patient.get('substudy_label'))
                 and _template_matches_arm(t, patient.get('arm_label'))]
    if not templates:
        return 0
    try:
        base = _patient_visit_anchor(patient)
        anchor_error = None
    except ValueError as exc:
        base = None
        anchor_error = exc
    completed = set(patient.get('completed_visit_ids') or [])
    docs = []
    for t in templates:
        try:
            if anchor_error is not None:
                raise anchor_error
            sched = _calculate_template_datetime(base, t)
            scheduled_end = _calculate_template_end_datetime(base, t, sched)
            window_start, window_end = _schedule_window(t, sched)
            operational_status = 'planned'
            manual_review_reason = ''
        except (TypeError, ValueError) as exc:
            sched = scheduled_end = window_start = window_end = None
            operational_status = 'manual_review'
            manual_review_reason = str(exc)
        wd = t.get('window_days')
        clinical_tasks = _visit_task_snapshot(t, 'clinical', t.get('clinical_tasks') or [])
        admin_tasks = _visit_task_snapshot(t, 'admin', t.get('admin_tasks') or [])
        docs.append({
            'id': str(uuid.uuid4()),
            'patient_id': patient['id'],
            'trial_id': patient['trial_id'],
            'visit_template_id': t['id'],
            'name': t.get('name', ''),
            'seq': t.get('visit_number'),
            # duplicated template fields the RN app reads from /visits/mine
            'visit_number': t.get('visit_number'),
            'activities': t.get('activities', []),
            'procedures': t.get('procedures', []),
            'visit_type': t.get('visit_type', ''),
            'location': t.get('location', ''),
            'window_days': wd,
            **_visit_timing_snapshot(t),
            'scheduled_date': sched,
            'scheduled_end': scheduled_end,
            'window_start': window_start,
            'window_end': window_end,
            # Never infer completion or a missed visit just because time passed.
            'status': 'completed' if t['id'] in completed else operational_status,
            'operational_status': 'completed' if t['id'] in completed else operational_status,
            'manual_review_reason': manual_review_reason,
            'note': '',
            # Immutable per-patient copies of the approved template tasks.
            # Completion metadata is subsequently updated only on this instance.
            'clinical_tasks': clinical_tasks,
            'admin_tasks': admin_tasks,
            'comments': [],
            'updated_by': None,
            'updated_at': now(),
            'created_at': now(),
        })
    await db.visit_instances.insert_many(docs)
    return len(docs)


async def _materialize_new_template_for_enrolled(template) -> int:
    """Create the single instance of a JUST-ADDED template for every patient
    already enrolled in its trial (Finding 2).

    `materialize_visit_instances` is a per-patient no-op once a patient has any
    instances, so a template added mid-trial would otherwise never reach enrolled
    patients. Here we create only THIS template's instance, future-dated off each
    patient's own baseline/enrolment anchor, with the same status/shape as normal
    materialization. Patients not yet materialized are skipped (they'll pick it up
    at enrollment); an existing instance for this template is never duplicated.
    Returns the number of instances created."""
    if not template or not template.get('id') or not template.get('trial_id'):
        return 0
    n = now()
    wd = template.get('window_days')
    created = 0
    async for patient in db.patients.find({'trial_id': template['trial_id']}, {'_id': 0}):
        # only patients who were already materialized need the retro-fit
        if not await db.visit_instances.count_documents({'patient_id': patient['id']}, limit=1):
            continue
        if await db.visit_instances.count_documents(
                {'patient_id': patient['id'], 'visit_template_id': template['id']}, limit=1):
            continue
        # A template belonging to a different substudy than this patient is
        # enrolled under is never materialized for them — same rule as the
        # initial materialize_visit_instances pass.
        if not _template_matches_substudy(template, patient.get('substudy_label')):
            continue
        # Same rule as the initial materialize_visit_instances pass: a
        # template tagged for a different arm than this patient's own is
        # never retro-fitted onto them.
        if not _template_matches_arm(template, patient.get('arm_label')):
            continue
        try:
            base = _patient_visit_anchor(patient)
            sched = _calculate_template_datetime(base, template)
            scheduled_end = _calculate_template_end_datetime(base, template, sched)
            window_start, window_end = _schedule_window(template, sched)
            operational_status = 'planned'
            manual_review_reason = ''
        except (TypeError, ValueError) as exc:
            sched = scheduled_end = window_start = window_end = None
            operational_status = 'manual_review'
            manual_review_reason = str(exc)
        await db.visit_instances.insert_one({
            'id': str(uuid.uuid4()),
            'patient_id': patient['id'],
            'trial_id': template['trial_id'],
            'visit_template_id': template['id'],
            'name': template.get('name', ''),
            'seq': template.get('visit_number'),
            'visit_number': template.get('visit_number'),
            'activities': template.get('activities', []),
            'procedures': template.get('procedures', []),
            'visit_type': template.get('visit_type', ''),
            'location': template.get('location', ''),
            'window_days': wd,
            **_visit_timing_snapshot(template),
            'scheduled_date': sched,
            'scheduled_end': scheduled_end,
            'window_start': window_start,
            'window_end': window_end,
            'status': operational_status,
            'operational_status': operational_status,
            'manual_review_reason': manual_review_reason,
            'note': '',
            'clinical_tasks': _visit_task_snapshot(
                template, 'clinical', template.get('clinical_tasks') or []),
            'admin_tasks': _visit_task_snapshot(
                template, 'admin', template.get('admin_tasks') or []),
            'comments': [],
            'updated_by': None,
            'updated_at': n,
            'created_at': n,
        })
        created += 1
    return created


def _instance_is_repointable(inst, n) -> bool:
    """Whether a visit_instance may be safely re-materialized when its template
    changes. FAIL-CLOSED: only FUTURE, still-pending instances that no one has
    touched are eligible. Completed / missed / rescheduled / past instances and
    any instance carrying patient activity (a note, or an explicit
    updated_by from a PATCH) are treated as history and left untouched."""
    if inst.get('updated_by'):        # someone patched it (reschedule/complete/…)
        return False
    if inst.get('note'):              # carries patient/staff activity
        return False
    if inst.get('status') not in ('upcoming', 'scheduled', 'planned', 'manual_review'):
        return False
    sched = inst.get('scheduled_date')
    if sched is None:
        return inst.get('status') == 'manual_review'
    if isinstance(sched, str):
        try:
            sched = datetime.fromisoformat(sched)
        except ValueError:
            return False
    if sched.tzinfo is None:
        sched = sched.replace(tzinfo=timezone.utc)
    return sched >= n                 # future only


async def _rematerialize_template_change(template) -> int:
    """Propagate a TEMPLATE edit to the trial's future-pending visit_instances.

    Recomputes name/activities/window/scheduled_date for every eligible instance
    (see `_instance_is_repointable`) off each patient's own visit anchor, so a
    schedule edit flows through to patients who haven't yet had the visit —
    without ever clobbering completed/missed/past/touched history. Returns the
    number of instances updated."""
    n = now()
    updated = 0
    anchors: Dict[str, Optional[datetime]] = {}
    anchor_errors: Dict[str, ValueError] = {}
    async for inst in db.visit_instances.find(
            {'visit_template_id': template['id']}, {'_id': 0}):
        if not _instance_is_repointable(inst, n):
            continue
        pid = inst['patient_id']
        if pid not in anchors:
            patient = await db.patients.find_one({'id': pid}, {'_id': 0})
            try:
                anchors[pid] = _patient_visit_anchor(patient)
            except ValueError as exc:
                anchors[pid] = None
                anchor_errors[pid] = exc
        try:
            if pid in anchor_errors:
                raise anchor_errors[pid]
            sched = _calculate_template_datetime(anchors[pid], template)
            scheduled_end = _calculate_template_end_datetime(
                anchors[pid], template, sched)
            window_start, window_end = _schedule_window(template, sched)
            operational_status = 'planned'
            manual_review_reason = ''
        except (TypeError, ValueError) as exc:
            sched = scheduled_end = window_start = window_end = None
            operational_status = 'manual_review'
            manual_review_reason = str(exc)
        wd = template.get('window_days')
        await db.visit_instances.update_one({'id': inst['id']}, {'$set': {
            'name': template.get('name', ''),
            # keep the instance's ordinal consistent with the template when the
            # editor re-numbers a row (Finding 1) — only ever for eligible
            # future/pending instances (completed/past keep their original seq).
            'seq': template.get('visit_number'),
            'visit_number': template.get('visit_number'),
            'activities': template.get('activities', []),
            'procedures': template.get('procedures', []),
            'visit_type': template.get('visit_type', ''),
            'location': template.get('location', ''),
            'window_days': wd,
            **_visit_timing_snapshot(template),
            'scheduled_date': sched,
            'scheduled_end': scheduled_end,
            'window_start': window_start,
            'window_end': window_end,
            'status': operational_status,
            'operational_status': operational_status,
            'manual_review_reason': manual_review_reason,
            'updated_at': n,
        }})
        updated += 1
    return updated


async def _rematerialize_template_delete(template) -> int:
    """Remove the future-pending visit_instances of a DELETED template. Completed
    / missed / past / patient-touched instances are kept as history. Returns the
    number of instances removed."""
    n = now()
    removed = 0
    async for inst in db.visit_instances.find(
            {'visit_template_id': template['id']}, {'_id': 0}):
        if _instance_is_repointable(inst, n):
            await db.visit_instances.delete_one({'id': inst['id']})
            removed += 1
    return removed


async def _migrate_visit_instances():
    """Startup backfill: materialize instances for patients enrolled before the
    visit_instances collection existed. Idempotent + cheap (skips patients that
    already have instances); failures only log so the API still boots."""
    try:
        have = await db.visit_instances.distinct('patient_id')
        total = 0
        async for p in db.patients.find({'id': {'$nin': have}}, {'_id': 0}):
            total += await materialize_visit_instances(p)
        if total:
            logging.info('Visit-instance migration: materialized %d instance(s)', total)
    except Exception as e:
        logging.warning('Visit-instance migration deferred (DB unreachable?): %s', e)

# ── Patients ────────────────────────────────────────────────────────────────
# The non-terminal display statuses _effective_visit_status can return (as
# opposed to 'completed' / 'missed' / 'screen_fail' / etc., which are
# terminal for a given visit instance).
_ACTIONABLE_VISIT_STATUSES = ('overdue', 'due', 'planned')


def _derive_patient_status(instances, start_today):
    """Reduce a patient's visit instances to a single list-level status plus
    the soonest actionable visit (`next_visit`), both computed on read.

    - no instances                       → 'no_visits'
    - a pending visit already past-due    → 'overdue'
    - a pending visit still ahead         → 'active'
    - every instance completed            → 'completed'
    - otherwise (only missed remain)      → 'active'
    `next_visit` is the soonest actionable instance (past-due first, else the
    next upcoming), or None when nothing is actionable. A stored instance
    only ever carries a static 'planned'/'completed' status — its real
    overdue/due/planned state is derived here via _effective_visit_status,
    the same derivation GET /patients/{id}/visits and GET /tasks apply.
    """
    if not instances:
        return 'no_visits', None
    instances = [{**i, 'status': _effective_visit_status(i)} for i in instances]
    actionable = [i for i in instances
                  if i.get('status') in _ACTIONABLE_VISIT_STATUSES
                  and isinstance(i.get('scheduled_date'), datetime)]
    actionable.sort(key=lambda i: i['scheduled_date'])
    next_visit = None
    if actionable:
        nv = actionable[0]
        next_visit = {
            'id': nv['id'],
            'name': nv.get('name', ''),
            'seq': nv.get('seq'),
            'scheduled_date': iso(nv.get('scheduled_date')),
            'status': nv.get('status'),
        }
    overdue = any(i['scheduled_date'] < start_today or i.get('status') == 'overdue'
                  for i in actionable)
    if overdue:
        status = 'overdue'
    elif actionable:
        status = 'active'
    elif all(i.get('status') == 'completed' for i in instances):
        status = 'completed'
    else:
        status = 'active'
    return status, next_visit


# ── Ownership scoping (Task 3.75) ────────────────────────────────────────────
# Single source of truth for "may this caller reach this patient / trial?",
# shared by GET /patients/{id}, GET /patients/{id}/visits,
# PATCH /visit-instances/{id} and POST /schedules/{trial_id}/approve|flag.
# Mirrors the GET /patients list rule (site staff scoped to their own site;
# sponsors to their own org's trials) so a crafted id cannot leak a foreign
# patient. NOTE: the medications/calendar `_staff_scoped_patient` helper is a
# deliberately STRICTER pi_id/crc_id-only check and is intentionally left
# unchanged; here the brief calls for "patients whose site/org matches theirs",
# so same-site colleagues are allowed while cross-site is blocked.

async def _org_of(user_id: Optional[str]) -> str:
    """The organization string of a user id (empty when unknown/unset)."""
    if not user_id:
        return ''
    u = await db.users.find_one({'id': user_id}, {'_id': 0, 'organization': 1})
    return (u.get('organization') or '').strip() if u else ''

async def _default_trial_staff(role: str, trial_id: str, near: dict) -> Optional[str]:
    """The PI or CRC a new patient gets when nobody was chosen: someone who still works in the organization (for an
    SMO, at the hospital) of ``near``. The one of its latest patient in this trial, else the first who joined; None
    when it has none. Staff of the other hospitals in the trial are never taken."""
    org = trial_access.org_name(near)
    if not org:
        return None
    here, elsewhere = await trial_access.smo_colleagues(db, near)
    ids = [row['id'] for row in await db.users.find(
        {'role': role, 'organization': org, 'status': {'$nin': NOT_WORKING}, 'id': {'$nin': list(elsewhere)}},
        {'_id': 0, 'id': 1}).sort('created_at', 1).to_list(5000)]
    ids = [i for i in ids if i in here] or ids
    field = f'{role}_id'
    latest = await db.patients.find_one({'trial_id': trial_id, field: {'$in': ids}}, {'_id': 0, field: 1},
                                        sort=[('created_at', -1)])
    return latest[field] if latest else next(iter(ids), None)


async def _patient_site_org(patient: dict) -> str:
    """The site a patient belongs to: the org of its assigned PI, else its CRC,
    else whoever enrolled it (created_by)."""
    for key in ('pi_id', 'crc_id', 'created_by'):
        org = await _org_of(patient.get(key))
        if org:
            return org
    return ''

async def _trial_in_caller_org(user: dict, trial_id: Optional[str]) -> bool:
    """True when a trial belongs to the sponsor/cro caller's organization — they
    created it, or its sponsor_name matches their org."""
    if not trial_id:
        return False
    trial = await db.trials.find_one(
        {'id': trial_id}, {'_id': 0, 'sponsor_name': 1, 'sponsor_unconfirmed': 1, 'created_by': 1})
    if not trial:
        return False
    if trial.get('created_by') == user['id']:
        return True
    org = (user.get('organization') or '').strip()
    return trial_access.is_sponsor(org, trial)


async def _can_access_trial(user: dict, trial: dict) -> bool:
    """May open the trial: works on it, or it was shared with them (view only, trial_access.py)."""
    return await _can_work_on_trial(user, trial) \
        or await trial_access.shared_by(db, user, trial.get('id')) is not None


async def _can_work_on_trial(user: dict, trial: dict) -> bool:
    """Relationship-scoped full access; every change to a trial or its patients requires it.

    Sponsor/CRO: owned by their organization.
    PI/CRC who administers the organization: its trials (sponsor, or added by a member).
    PI: creator, assigned to an enrolled subject, or an accepted invitation.
    CRC: creator or assigned to an enrolled subject.
    Patient: enrolled in the trial through their own account.
    """
    role = user.get('role')
    if role in ('sponsor', 'cro'):
        return await _trial_in_caller_org(user, trial.get('id'))
    if role in ('pi', 'crc') and user.get('org_admin') and await _in_admins_org(user, trial):
        return True
    if role == 'pi':
        if await _pi_owns_trial(user, trial):
            return True
        return await _has_accepted_trial_invitation(user, trial.get('id'))
    if role == 'crc':
        if trial.get('created_by') == user.get('id'):
            return True
        assigned = await db.patients.find_one(
            {'trial_id': trial.get('id'), 'crc_id': user.get('id')},
            {'_id': 0, 'id': 1})
        if assigned:
            return True
        return await _has_accepted_trial_invitation(user, trial.get('id'))
    if role == 'patient':
        enrolled = await db.patients.find_one(
            {'trial_id': trial.get('id'), 'user_id': user.get('id')},
            {'_id': 0, 'id': 1})
        return enrolled is not None
    if role in ('smo', 'site'):
        org = (user.get('organization') or '').strip()
        if not org:
            return False
        if trial.get('created_by') == user.get('id'):
            return True
        member_ids = await db.users.distinct('id', {'organization': org})
        if trial.get('created_by') in member_ids:
            return True
        linked = await db.patients.find_one({
            'trial_id': trial.get('id'),
            '$or': [
                {'pi_id': {'$in': member_ids}},
                {'crc_id': {'$in': member_ids}},
                {'created_by': {'$in': member_ids}},
            ],
        }, {'_id': 0, 'id': 1})
        return linked is not None
    return False


async def _in_admins_org(user: dict, trial: dict) -> bool:
    org = (user.get('organization') or '').strip()
    if not org:
        return False
    return trial_access.is_sponsor(org, trial) or await db.users.find_one(
        {'id': trial.get('created_by'), 'organization': org}, {'_id': 0, 'id': 1}) is not None


def _accepted_by(user: dict, contacts: List[dict]) -> dict:
    """Invitations this account accepted; older ones carry no account and are matched by email or phone."""
    return {'status': 'accepted', '$or': [
        {'accepted_user_id': user['id']}, {'accepted_user_id': None, '$or': contacts}]}


async def _has_accepted_trial_invitation(user: dict, trial_id: Optional[str]) -> bool:
    """Match an accepted invite only on a real contact identifier.

    Empty phone values are common for email registrations and must never make
    unrelated users equivalent.
    """
    contacts = []
    email = (user.get('email') or '').strip().lower()
    phone = (user.get('phone') or '').strip()
    if email:
        contacts.append({'email': email})
    if phone:
        contacts.append({'phone': phone})
    if not trial_id or not contacts:
        return False
    invitation = await db.invitations.find_one({
        'trial_id': trial_id, **_accepted_by(user, contacts)}, {'_id': 0, 'id': 1})
    return invitation is not None

async def _can_access_patient(user: dict, patient: dict) -> bool:
    """Ownership predicate shared by every single-patient staff endpoint.

    pi/crc: only the patient's own PI and CRC (owner, 2026-12-25), not their colleagues at the
    same hospital. While nobody has that place, the PI or CRC who added the patient has it.
    sponsor/cro: the patient must be enrolled in a trial belonging to their org.
    Any other role: no access.
    """
    role = user['role']
    if role in ('pi', 'crc'):
        return user['id'] == (patient.get(f'{role}_id') or patient.get('created_by'))
    if role in ('sponsor', 'cro'):
        return await _trial_in_caller_org(user, patient.get('trial_id'))
    return False

async def _same_hospital(user: dict, patient: dict) -> bool:
    """A PI or CRC of the hospital that treats this patient. It opens no record (``_can_access_patient``); it only
    lets colleagues share a group chat with their patients."""
    org = trial_access.org_name(user)
    return bool(org) and await _patient_site_org(patient) == org \
        and not await trial_access.at_another_hospital(db, user, patient)


async def _require_patient(user: dict, patient_id: Optional[str]) -> dict:
    """Load a patient and enforce the caller's ownership scope. 404 when it does
    not exist at all; 403 when it exists but lies outside the caller's scope."""
    p = await db.patients.find_one({'id': patient_id}, {'_id': 0}) if patient_id else None
    if not p:
        raise HTTPException(404, 'Patient not found')
    if not await _can_access_patient(user, p):
        raise HTTPException(403, "Only this patient's own PI and coordinator can open this record"
                            if user['role'] in ('pi', 'crc') else 'You do not have access to this patient')
    return p

async def _pi_owns_trial(user: dict, trial: dict) -> bool:
    """Whether a PI may review a trial's visit schedule. FAIL-CLOSED: the PI must
    belong to the trial via one of three legitimate ties —
      1. they created it (`created_by`), or
      2. they administer the trial's org (`sponsor_name`) — this is the
         pre-enrollment approval path (valid even for an unclaimed trial). Other
         PIs of that org open the trial only once it is shared with them, or
      3. they are a listed PI on it (own a patient enrolled in it).
    A PI whose org differs from the trial's org, who is not the creator, and who
    has no enrolled patient gets no access — even on an 'unclaimed' trial (no
    prior 'unclaimed -> any PI' allow-path)."""
    if trial.get('created_by') == user['id']:
        return True
    org = (user.get('organization') or '').strip()
    if user.get('org_admin') and trial_access.is_sponsor(org, trial):
        return True
    mine = await db.patients.find_one(
        {'trial_id': trial['id'], 'pi_id': user['id']}, {'_id': 0, 'id': 1})
    return mine is not None


_operational_session_factory = None


def _canonical_uuid(value: Any, label: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(f'{label} must be a UUID') from exc


def _operational_factory():
    global _operational_session_factory
    if _operational_session_factory is None:
        _operational_session_factory = build_session_factory()
    return _operational_session_factory


REMINDER_WORKER_INTERVAL_SEC = int(os.getenv('REMINDER_WORKER_INTERVAL_SEC', '900'))


def _compute_patient_projection_sync(uctsm_patient_id: str, today_value):
    """Runs on the threadpool: open a SQL session, evaluate, project.

    Doc s15: the schedule engine could already calculate reminders
    (app.services.schedule_projection.project); nothing ever consumed them.
    This is that consumer's SQL half - the Mongo half (who to notify, what
    was already sent) stays in the async caller, which is the only place
    that can touch both databases.
    """
    from app.db import models as _sql_db
    from app.services.reminder_delivery import compute_patient_projection

    with _operational_factory()() as session:
        patient = session.get(_sql_db.Patient, uuid.UUID(str(uctsm_patient_id)))
        if patient is None:
            return None
        return compute_patient_projection(session, patient, today=today_value)


async def _sync_reminders_for_one_patient(patient_doc: dict) -> None:
    """One patient's worker pass: compute, diff against what was sent, write."""
    from app.services.reminder_delivery import sync_patient_reminders

    uctsm_patient_id = patient_doc.get('uctsm_patient_id')
    if not uctsm_patient_id:
        return  # not yet linked to a canonical, evaluated schedule.

    # A reminder needs a login account to notify - a patient who has not yet
    # accepted their invite has nowhere for it to land. Mirrors the same
    # user_id-or-email resolution _patient_chat_assignment already uses.
    target_user_id = patient_doc.get('user_id')
    if not target_user_id and patient_doc.get('email'):
        matched = await db.users.find_one(
            {'email': patient_doc['email'], 'role': 'patient'}, {'_id': 0, 'id': 1})
        target_user_id = matched['id'] if matched else None
    if not target_user_id:
        return

    projection = await run_in_threadpool(
        _compute_patient_projection_sync, uctsm_patient_id, now().date())
    if projection is None:
        return

    existing = await db.notifications.find(
        {'patient_id': patient_doc['id'], 'type': 'visit_reminder',
         'withdrawn': {'$ne': True}},
        {'_id': 0, 'reminder_key': 1},
    ).to_list(500)
    existing_keys = [item['reminder_key'] for item in existing if item.get('reminder_key')]

    outcome = sync_patient_reminders(
        user_id=target_user_id, patient_id=patient_doc['id'],
        trial_id=patient_doc['trial_id'], projection=projection,
        existing_keys=existing_keys, now=now(),
    )
    if outcome.to_create:
        await db.notifications.insert_many(outcome.to_create)
    if outcome.to_withdraw_keys:
        await db.notifications.update_many(
            {'patient_id': patient_doc['id'], 'reminder_key': {'$in': outcome.to_withdraw_keys}},
            {'$set': {'withdrawn': True, 'read': True}},
        )


#: AD-12: bounds one worker pass. Kept as a name (not a bare literal) so the
#: truncation check below and the query below it can never silently drift
#: apart.
REMINDER_WORKER_PATIENT_CAP = 5000


async def sync_all_patient_reminders() -> None:
    """One pass over every canonically-linked patient. Never raises past a
    single patient's own failure - one bad record must not stop everyone
    else's reminders from being recalculated.

    AD-12: a per-patient failure used to be a log line only - invisible to
    the CRC/PI responsible for that patient's delivery. It is now also
    persisted onto the patient's own document (`uctsm_reminder_sync`) so
    `GET /api/patients/reminder-sync-status` can surface it, and clears
    itself the next time that patient's sync succeeds.
    """
    patients = await db.patients.find(
        {'uctsm_patient_id': {'$exists': True, '$ne': None}}, {'_id': 0},
    ).to_list(REMINDER_WORKER_PATIENT_CAP)
    truncated = len(patients) >= REMINDER_WORKER_PATIENT_CAP
    for patient_doc in patients:
        try:
            await _sync_reminders_for_one_patient(patient_doc)
        except Exception as error:
            logging.exception(
                'Reminder sync failed for patient %s', patient_doc.get('id'))
            await db.patients.update_one(
                {'id': patient_doc['id']},
                {'$set': {'uctsm_reminder_sync': {
                    'status': 'FAILED', 'last_error': str(error)[:500],
                    'last_attempt_at': now(),
                }}},
            )
        else:
            await db.patients.update_one(
                {'id': patient_doc['id']},
                {'$set': {'uctsm_reminder_sync': {
                    'status': 'OK', 'last_attempt_at': now(),
                }}},
            )
    await db.worker_status.update_one(
        {'id': 'reminder_worker'},
        {'$set': {
            'last_run_at': now(), 'patients_processed': len(patients),
            'truncated': truncated,
        }},
        upsert=True,
    )
    if truncated:
        logging.getLogger(__name__).warning(
            'Reminder worker pass truncated at %d patients - some patients '
            'were not processed this pass', REMINDER_WORKER_PATIENT_CAP)


#: AD-10 Step 1a's disclosed follow-up: reads no longer silently extend a
#: patient's materialized horizon (see _apply_canonical_dates), so this is
#: the deliberate, rate-limited, audited replacement. A patient whose
#: furthest materialized date is within this many days of today gets
#: re-evaluated out to HORIZON_REFRESH_EXTEND_DAYS.
HORIZON_REFRESH_THRESHOLD_DAYS = int(os.getenv('UCTSM_HORIZON_REFRESH_THRESHOLD_DAYS', '60'))
HORIZON_REFRESH_EXTEND_DAYS = int(os.getenv('UCTSM_HORIZON_REFRESH_EXTEND_DAYS', '730'))


def _extend_stale_horizons_sync(threshold_days: int, extend_days: int) -> list[dict]:
    """Runs on the threadpool: one SQL session, one pass over every patient
    pinned to an approved schedule. A patient with no dated events yet
    (everything still WAITING_FOR_ANCHOR/WAITING_FOR_CONDITION) is skipped -
    extending the horizon cannot resolve a blocked input.
    """
    from datetime import timedelta as _timedelta
    from sqlalchemy import select as _select
    from app.db import models as _db
    from app.db.base import get_session
    from app.services.schedule_service import PatientScheduleService

    results: list[dict] = []
    today = now().date()
    threshold = today + _timedelta(days=threshold_days)
    for session in get_session():
        try:
            patients = session.scalars(_select(_db.Patient).where(
                _db.Patient.current_schedule_version_id.is_not(None),
            )).all()
            service = PatientScheduleService(session)
            for patient in patients:
                try:
                    events = service.current_events(
                        patient.id, patient.current_schedule_version_id)
                    dated = [
                        item.latest_date or item.nominal_start_date for item in events
                        if item.latest_date or item.nominal_start_date
                    ]
                    if not dated or max(dated) >= threshold:
                        continue
                    service.evaluate(
                        patient.id, organization_id=patient.organization_id,
                        horizon=today + _timedelta(days=extend_days),
                        schedule_version_id=patient.current_schedule_version_id,
                        idempotency_key=f"horizon-refresh:{patient.id}:{today.isoformat()}",
                        actor_id=None, reason="Scheduled rolling-horizon extension",
                    )
                    session.commit()
                    results.append({
                        'external_patient_id': patient.external_patient_id,
                        'status': 'EXTENDED',
                    })
                except Exception as error:  # noqa: BLE001 - one patient must not sink the pass
                    session.rollback()
                    results.append({
                        'external_patient_id': patient.external_patient_id,
                        'status': 'FAILED', 'error': str(error)[:500],
                    })
        finally:
            session.close()
        break
    return results


async def extend_stale_horizons() -> None:
    """AD-12's same discipline applied to this job: a per-patient failure is
    patient-visible delivery state (mirrored onto the linked patient's own
    Mongo document as `uctsm_horizon_refresh`), not only a log line. A
    canonical-only patient with no `external_patient_id` has no Mongo
    document to record it on and is logged only - there is nowhere else for
    that visibility to live today.
    """
    results = await run_in_threadpool(
        _extend_stale_horizons_sync, HORIZON_REFRESH_THRESHOLD_DAYS, HORIZON_REFRESH_EXTEND_DAYS)
    for item in results:
        external_id = item.get('external_patient_id')
        if item['status'] == 'FAILED':
            logging.getLogger(__name__).warning(
                'Horizon refresh failed for patient %s: %s', external_id, item.get('error'))
        if not external_id:
            continue
        state = (
            {'status': 'FAILED', 'last_error': item.get('error'), 'last_attempt_at': now()}
            if item['status'] == 'FAILED'
            else {'status': 'OK', 'last_attempt_at': now()}
        )
        await db.patients.update_one(
            {'id': external_id}, {'$set': {'uctsm_horizon_refresh': state}})


async def _sync_brief_reminders_for_one_patient(patient_doc: dict, worked: tuple) -> None:
    """One protocol-brief patient's reminder pass: the same keyed diff as the
    UCTSM path (``reminder_delivery.sync_patient_reminders``), fed from the
    patient's worked-out schedule. Only planned, dated visits from 7 days back
    to 14 days ahead are reminded about (``brief_service.reminder_visits``); the
    wording follows the brief visit's mode, and a visit with no stated mode gets
    the neutral "study activity" wording, never a request to travel."""
    import brief_service as _bs
    from app.application.schedule_projection import ProjectedEvent, project
    from app.services.reminder_delivery import sync_patient_reminders

    target_user_id = patient_doc.get('user_id')
    if not target_user_id and patient_doc.get('email'):
        matched = await db.users.find_one(
            {'email': patient_doc['email'], 'role': 'patient'}, {'_id': 0, 'id': 1})
        target_user_id = matched['id'] if matched else None
    if not target_user_id:
        return
    doc, result = worked
    if doc is None or result.get('error'):
        return
    today = date.fromisoformat(str(result['asOf'])[:10])
    events = [ProjectedEvent(
        logical_key=v['key'], event_code=v['visit'], event_type='OTHER', visit_mode=v['mode'],
        display_name=v['name'], status='RESOLVED', nominal_date=date.fromisoformat(v['date']),
        earliest_date=date.fromisoformat(v['earliest']) if v['earliest'] else None,
        latest_date=date.fromisoformat(v['latest']) if v['latest'] else None,
    ) for v in _bs.reminder_visits(doc['brief'], result)]
    projection = project(events, today=today)

    existing = await db.notifications.find(
        {'patient_id': patient_doc['id'], 'type': 'visit_reminder',
         'withdrawn': {'$ne': True}},
        {'_id': 0, 'reminder_key': 1},
    ).to_list(500)
    outcome = sync_patient_reminders(
        user_id=target_user_id, patient_id=patient_doc['id'],
        trial_id=patient_doc['trial_id'], projection=projection,
        existing_keys=[item['reminder_key'] for item in existing if item.get('reminder_key')],
        now=now(),
    )
    for item in outcome.to_create:
        item['source'] = 'brief'
    if outcome.to_create:
        await db.notifications.insert_many(outcome.to_create)
    if outcome.to_withdraw_keys:
        await db.notifications.update_many(
            {'patient_id': patient_doc['id'], 'reminder_key': {'$in': outcome.to_withdraw_keys}},
            {'$set': {'withdrawn': True, 'read': True}},
        )


async def sync_all_brief_reminders() -> None:
    """One pass over every protocol-brief patient (the UCTSM pass above only
    sees patients linked to the canonical engine). A patient's failure is
    recorded on ``brief_reminder_sync`` and never stops the others."""
    patients = await db.patients.find(
        {'brief': {'$ne': None}, 'uctsm_patient_id': {'$in': [None, '']}}, {'_id': 0},
    ).to_list(REMINDER_WORKER_PATIENT_CAP)
    day = now().date().isoformat()
    for offset in range(0, len(patients), 50):
        batch = patients[offset:offset + 50]
        try:
            worked = await brief_routes.schedules_for(db, batch, day)
        except Exception:
            logging.exception('Brief schedules for reminders failed')
            continue
        for patient_doc in batch:
            try:
                if patient_doc['id'] in worked:
                    await _sync_brief_reminders_for_one_patient(patient_doc, worked[patient_doc['id']])
            except Exception as error:
                logging.exception('Brief reminder sync failed for patient %s', patient_doc.get('id'))
                await db.patients.update_one({'id': patient_doc['id']}, {'$set': {'brief_reminder_sync': {
                    'status': 'FAILED', 'last_error': str(error)[:500], 'last_attempt_at': now()}}})
            else:
                await db.patients.update_one({'id': patient_doc['id']}, {'$set': {'brief_reminder_sync': {
                    'status': 'OK', 'last_attempt_at': now()}}})


def _aware(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value:
        try:
            return _aware(datetime.fromisoformat(value.replace('Z', '+00:00')))
        except ValueError:
            return None
    return None


async def brief_notification_pass(at: Optional[datetime] = None) -> dict:
    """Every scheduled notice about protocol-brief patients (docs/notifications-plan-2026-12-21.md): patient visit
    notices (P2-P11, P14, P16), staff alerts (S2-S4, S6, S7, S12) and the staff digests (S1 daily, S5 tomorrow,
    S21 weekly). Each patient's schedule is worked out for the patient's own local date; each notice has a dedupe key,
    so running the pass again (every REMINDER_WORKER_INTERVAL_SEC) never repeats one. A patient's failure is recorded
    on ``brief_reminder_sync`` and never stops the others."""
    at = at or now()
    bn = brief_notices
    # The 14-day in-app reminders of the old brief pass are replaced by this pass's notices.
    await db.notifications.update_many(
        {'type': 'visit_reminder', 'source': 'brief', 'withdrawn': {'$ne': True}},
        {'$set': {'withdrawn': True, 'read': True}})
    patients = await db.patients.find(
        {'brief': {'$ne': None}, 'uctsm_patient_id': {'$in': [None, '']}}, {'_id': 0},
    ).to_list(REMINDER_WORKER_PATIENT_CAP)
    ids = bn.unique(x for p in patients for x in (p.get('user_id'), p.get('pi_id'), p.get('crc_id')))
    users = {u['id']: u for u in await db.users.find(
        {'id': {'$in': ids}}, {'_id': 0, 'id': 1, 'timezone': 1, 'role': 1}).to_list(None)}
    # Someone in two studies can have the same visit on the same day in both: the later study's keys name it, or its
    # notice would count as already sent.
    first: Dict[str, str] = {}
    for p in sorted(patients, key=lambda p: (str(p.get('created_at') or ''), p['id'])):
        first.setdefault(p.get('user_id') or p['id'], p['id'])
    groups: Dict[str, list] = {}
    for p in patients:
        local = notify_service.local_now(users.get(p.get('user_id')) or users.get(p.get('pi_id')), at)
        groups.setdefault(local.date().isoformat(), []).append((p, local.hour))
    totals: Dict[str, dict] = {}
    tomorrow: Dict[str, int] = {}
    delivered = 0
    for day, group in groups.items():
        today = date.fromisoformat(day)
        for offset in range(0, len(group), 50):
            batch = group[offset:offset + 50]
            try:
                worked = await brief_routes.schedules_for(db, [p for p, _ in batch], day)
            except Exception:
                logging.exception('Brief schedules for notifications failed')
                continue
            for patient_doc, hour in batch:
                pid = patient_doc['id']
                try:
                    doc, result = worked.get(pid, (None, {}))
                    if doc is None:
                        continue
                    state = await db.notify_state.find_one({'_id': pid}, {'_id': 0})
                    prefs = (await db.preferences.find_one({'user_id': patient_doc.get('user_id')},
                                                           {'_id': 0, 'visit_remind_days': 1})
                             if patient_doc.get('user_id') else None) or {}
                    notices, new_state, counts = bn.plan_patient(
                        doc['brief'], result, patient_doc, today=today, patient_hour=hour, state=state,
                        remind_days=prefs.get('visit_remind_days'))
                    old = bn.outdated(result, await db.notifications.find(
                        {'user_id': patient_doc.get('user_id'), 'patient_id': pid, 'code': {'$in': list(bn.DATED)},
                         'withdrawn': {'$ne': True}}, {'_id': 0, 'id': 1, 'code': 1, 'dedupe_key': 1}).to_list(500)
                        if patient_doc.get('user_id') else [])
                    if old:
                        # Without its key, so the notice comes again if the visit moves back to that day.
                        await db.notifications.update_many({'id': {'$in': old}}, {
                            '$set': {'withdrawn': True, 'read': True, 'push_pending': False}, '$unset': {'dedupe_key': ''}})
                    for n in notices:
                        if n['to'] == 'patient':
                            n['params'] = {**n['params'], 'patient': pid}     # the app shows this study first
                            if first.get(patient_doc.get('user_id') or pid) != pid:
                                code, _, rest = n['key'].partition(':')
                                n['key'] = f'{code}@{pid}:{rest}'
                        for uid in bn.recipients(patient_doc, n['to']):
                            if await notify_service.deliver_notice(db, n, uid, at=at,
                                                                   extra={'patient_id': pid,
                                                                          'trial_id': patient_doc.get('trial_id')}):
                                delivered += 1
                    await db.notify_state.update_one({'_id': pid}, {'$set': new_state}, upsert=True)
                    created = _aware(patient_doc.get('created_at'))
                    counts = {**counts, 'enrolled': int(bool(created and at - created <= timedelta(days=7)))}
                    for uid in bn.unique([patient_doc.get('pi_id'), patient_doc.get('crc_id')]):
                        bn.add_counts(totals.setdefault(uid, {}), counts)
                    for uid in bn.recipients(patient_doc, 'crc'):
                        tomorrow[uid] = tomorrow.get(uid, 0) + counts['tomorrow']
                except Exception as error:
                    logging.exception('Brief notifications failed for patient %s', pid)
                    await db.patients.update_one({'id': pid}, {'$set': {'brief_reminder_sync': {
                        'status': 'FAILED', 'last_error': str(error)[:500], 'last_attempt_at': now()}}})
                else:
                    await db.patients.update_one({'id': pid}, {'$set': {'brief_reminder_sync': {
                        'status': 'OK', 'last_attempt_at': now()}}})
    # Digests, in each staff member's own time.
    for uid, total in totals.items():
        user = users.get(uid) or {}
        local = notify_service.local_now(user, at)
        picks = []
        if local.hour >= 7:
            picks.append(bn.daily_summary(uid, total, local.date()))
        if local.hour >= 16 and uid in tomorrow:
            picks.append(bn.tomorrow_summary(uid, {'tomorrow': tomorrow[uid]}, local.date()))
        if local.weekday() == 0 and local.hour >= 8 and user.get('role') == 'pi':
            picks.append(bn.weekly_summary(uid, total, local.date()))
        for n in picks:
            if n and await notify_service.deliver_notice(db, n, uid, at=at):
                delivered += 1
    return {'patients': len(patients), 'delivered': delivered}


async def invitation_reminder_pass(at: Optional[datetime] = None) -> int:
    """S9: a patient invitation not accepted after 3 days, and one expiring within a day, to whoever sent it."""
    at = at or now()
    sent = 0
    for inv in await db.invitations.find({'role': 'patient', 'status': 'pending'}, {'_id': 0}).to_list(2000):
        created, expires = _aware(inv.get('created_at')), _aware(inv.get('expires_at'))
        if not created or (expires and expires < at) or not inv.get('invited_by'):
            continue
        sid = str((inv.get('patient_data') or {}).get('subject_id') or '').strip()
        who = f'Subject {sid}' if sid else 'An invited patient'
        name = f" ({inv.get('full_name')})" if inv.get('full_name') else ''
        expiry = f" Expires {brief_notices.day_label(expires.date())}." if expires else ''
        picks = []
        if at - created >= timedelta(days=brief_notices.INVITE_REMIND_DAYS):
            picks.append(('pending', 'Invitation pending'))
        if expires and expires - at <= timedelta(days=1):
            picks.append(('expiring', 'Invitation expiring'))
        for tag, title in picks:
            if await notify_service.deliver(
                    db, inv['invited_by'], code='S9', title=title, body=f"{who}{name} hasn't accepted yet.{expiry}",
                    push_body=f"{who} hasn't accepted the invitation yet.", key=f"S9:{inv['id']}:{tag}",
                    push=tag == 'expiring', route='/(app)/clinical/patients', at=at):
                sent += 1
    return sent


async def notify_enrolled(patient_doc: dict, trial: dict) -> None:
    """P1 to the patient and S8 to their PI and CRC when an invitation is accepted."""
    protocol = trial.get('protocol_id') or trial.get('title') or 'the trial'
    sid = str(patient_doc.get('subject_id') or '').strip()
    who = f'Subject {sid}' if sid else 'A patient'
    name = f" ({patient_doc.get('full_name')})" if patient_doc.get('full_name') else ''
    await notify_service.deliver(
        db, patient_doc.get('user_id'), code='P1', title='Welcome to the study',
        body="You're enrolled. Your visit schedule is in the app.", key=f"P1:{patient_doc['id']}",
        route='/(app)/patient/my-trial', params={'patient': patient_doc['id']}, kind='reminder')
    for uid in brief_notices.unique([patient_doc.get('pi_id'), patient_doc.get('crc_id')]):
        await notify_service.deliver(
            db, uid, code='S8', title='Patient enrolled', body=f"{who}{name} accepted and is enrolled in {protocol}.",
            push_body=f"{who} accepted the invitation and is enrolled.", key=f"S8:{patient_doc['id']}",
            route='/(app)/clinical/brief-patient' if patient_doc.get('brief') else '/(app)/clinical/patients',
            params={'id': patient_doc['id']} if patient_doc.get('brief') else {})


async def push_chat_message(conv: dict, msg: dict) -> None:
    """P13 / S16: a phone push to every other member of the conversation (not muted). The chat keeps its own unread
    badge, so no in-app notification row is shown. The lock screen never shows the message text or a patient's name."""
    sender = await db.users.find_one({'id': msg['sender_id']}, {'_id': 0, 'full_name': 1, 'role': 1}) or {}
    muted = set(conv.get('muted_by') or [])
    members = [u for u in conv.get('participant_ids') or [] if u != msg['sender_id'] and u not in muted]
    if not members:
        return
    roles_of = {u['id']: u.get('role') for u in await db.users.find(
        {'id': {'$in': members}}, {'_id': 0, 'id': 1, 'role': 1}).to_list(None)}
    for uid in members:
        if roles_of.get(uid) == 'patient':
            title, body, code = 'New message', 'You have a new message from your study team.', 'P13'
        elif sender.get('role') == 'patient':
            title, body, code = 'New message', 'You have a new message from a patient.', 'S16'
        else:
            title, body, code = 'New message', f"New message from {sender.get('full_name') or 'your team'}.", 'S16'
        await notify_service.deliver(
            db, uid, code=code, title=title, body=body, key=f"chat:{msg['id']}", in_app=False, kind='message',
            respect_quiet=False, route='/(app)/chat', params={'conversationId': conv['id']})


def _spawn(coro) -> None:
    """Run a notification in the background: a failure is logged and never fails the request that caused it."""
    async def run():
        try:
            await coro
        except Exception:
            logging.exception('Notification failed')
    asyncio.create_task(run())


async def reminder_worker_loop():
    """Long-running startup task: keep in-app reminders current (doc s15),
    and keep every patient's materialized horizon from running dry (AD-10's
    Step 1a follow-up) - one loop, two periodic jobs, same cadence."""
    while True:
        try:
            await sync_all_patient_reminders()
        except Exception:
            logging.exception('Reminder worker pass failed')
        try:
            # Replaced the 14-day brief visit reminders (sync_all_brief_reminders) on 2026-12-21: every visit
            # notice (7 days, day before, same day, moved, cancelled, missed) now comes from this pass.
            await brief_notification_pass()
        except Exception:
            logging.exception('Brief notification pass failed')
        try:
            await invitation_reminder_pass()
        except Exception:
            logging.exception('Invitation reminder pass failed')
        try:
            await notify_service.flush_pending(db)
        except Exception:
            logging.exception('Held push pass failed')
        try:
            await extend_stale_horizons()
        except Exception:
            logging.exception('Horizon refresh pass failed')
        await asyncio.sleep(REMINDER_WORKER_INTERVAL_SEC)


def _link_operational_trial_sync(
    organization_id: str, external_trial_id: str, body: UctsmTrialLinkIn,
) -> dict:
    with _operational_factory()() as session:
        result = OperationalBridgeService(session).validate_trial_link(
            organization_id=_canonical_uuid(organization_id, 'organization_id'),
            external_trial_id=external_trial_id,
            external_schedule_definition_id=(
                body.external_schedule_definition_id or external_trial_id
            ),
            trial_id=_canonical_uuid(body.canonical_trial_id, 'canonical_trial_id'),
            schedule_definition_id=_canonical_uuid(
                body.schedule_definition_id, 'schedule_definition_id'),
        )
        session.commit()
        return result


def _preview_canonical_enrolment_sync(trial, body, organization_id, baseline):
    from app.services.enrolment_preview import preview_enrolment
    with _operational_factory()() as session:
        return preview_enrolment(
            session, organization_id=_canonical_uuid(organization_id, 'organization_id'),
            trial_id=_canonical_uuid(trial.get('uctsm_trial_id'), 'uctsm_trial_id'),
            definition_id=_canonical_uuid(
                body.schedule_definition_id or trial.get('uctsm_schedule_definition_id'),
                'schedule_definition_id'),
            expected_version_id=(_canonical_uuid(body.schedule_version_id, 'schedule_version_id')
                                 if body.schedule_version_id else None),
            baseline=baseline, horizon=max(baseline, local_day.today()) + timedelta(days=366),
            anchor_dates={key: _parse_baseline_date(value) for key, value in body.anchor_dates.items()},
            anchor_date_sources=getattr(body, 'anchor_date_sources', None) or {},
            arm_label=body.arm_label,
            cohort_label=body.cohort_label, population_label=body.population_label,
            dimension_values=body.dimension_values,
        )


async def _validate_enrolment_schedule(trial, body, user):
    organization = await find_organization_by_name(user.get('organization'))
    if not organization or not organization.get('id'):
        raise HTTPException(403, 'No organization context is available')
    try:
        await run_in_threadpool(
            _preview_canonical_enrolment_sync, trial, body, organization['id'],
            _parse_baseline_date(body.baseline_date))
    except (KeyError, RuntimeError, ValueError) as exc:
        raise HTTPException(409, f'Schedule is not ready for enrollment: {exc}') from exc


def _enroll_operational_patient_sync(
    *, organization_id: str, actor_id: str, trial: dict, patient: dict,
    baseline: date, horizon: date,
):
    with _operational_factory()() as session:
        enrollment = OperationalBridgeService(session).enroll_patient(
            organization_id=_canonical_uuid(organization_id, 'organization_id'),
            actor_id=_canonical_uuid(actor_id, 'actor_id'),
            canonical_trial_id=_canonical_uuid(
                trial.get('uctsm_trial_id'), 'uctsm_trial_id'),
            schedule_definition_id=_canonical_uuid(
                patient.get('schedule_definition_id') or trial.get('uctsm_schedule_definition_id'),
                'uctsm_schedule_definition_id',
            ),
            external_patient_id=patient['id'],
            patient_code=(patient.get('subject_id') or patient['id']),
            baseline_date=baseline,
            horizon=horizon,
            arm_label=patient.get('arm_label'),
            cohort_label=patient.get('cohort_label'),
            population_label=patient.get('population_label'),
            dimension_values=patient.get('dimension_values') or {},
            anchor_dates={key: _parse_baseline_date(value) for key, value in
                          (patient.get('anchor_dates') or {}).items()},
            anchor_date_sources=patient.get('anchor_date_sources') or {},
            expected_version_id=(_canonical_uuid(patient['schedule_version_id'], 'schedule_version_id')
                                 if patient.get('schedule_version_id') else None),
        )
        session.commit()
        return enrollment


def _parse_baseline_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not value:
        raise ValueError('baseline_date is required for a canonical schedule')
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).date()
    except (TypeError, ValueError) as exc:
        raise ValueError('baseline_date must be an ISO 8601 date') from exc


async def _project_operational_enrollment(
    patient: dict, trial: dict, user: dict,
) -> int:
    """Assign and evaluate one linked patient, then refresh the Mongo read model."""
    if not trial.get('uctsm_trial_id'):
        if os.getenv('UCTSM_AUTHORITATIVE', '').strip().lower() in {'1', 'true', 'yes'}:
            raise HTTPException(
                409,
                'This trial is not linked to an approved canonical schedule. '
                'Link it before enrolling patients.',
            )
        return -1
    if not trial.get('uctsm_schedule_definition_id'):
        raise HTTPException(409, 'The canonical trial link has no schedule definition')
    organization = await find_organization_by_name(user.get('organization'))
    if not organization or not organization.get('id'):
        raise HTTPException(403, 'No organization context is available')
    try:
        baseline = _parse_baseline_date(patient.get('baseline_date'))
        horizon = max(baseline, local_day.today()) + timedelta(days=366)
        enrollment = await run_in_threadpool(
            _enroll_operational_patient_sync,
            organization_id=organization['id'], actor_id=user['id'],
            trial=trial, patient=patient, baseline=baseline, horizon=horizon,
        )
    except HTTPException:
        raise
    except (KeyError, RuntimeError, ValueError) as exc:
        await db.patients.update_one({'id': patient['id']}, {'$set': {
            'schedule_assignment_status': 'error',
            'schedule_assignment_error': str(exc),
            'schedule_assignment_updated_at': now(),
        }})
        raise HTTPException(
            409,
            f'Canonical schedule assignment failed: {exc}. '
            'No legacy schedule was materialized; correct the link/input and retry.',
        ) from exc

    generated_at = now()
    documents = bridge_visit_documents(
        patient_id=patient['id'], trial_id=trial['id'],
        schedule_version_id=str(enrollment.schedule_version_id),
        evaluation_id=str(enrollment.evaluation_id), events=enrollment.events,
        generated_at=generated_at,
    )
    active_ids = []
    for row in documents:
        event_id = row['uctsm_patient_event_id']
        active_ids.append(event_id)
        created_at = row.pop('created_at')
        await db.visit_instances.update_one(
            {'patient_id': patient['id'], 'uctsm_patient_event_id': event_id},
            {
                '$set': row,
                '$setOnInsert': {'id': event_id, 'created_at': created_at},
            },
            upsert=True,
        )
    obsolete_filter = {
        'patient_id': patient['id'],
        'uctsm_source_of_truth': True,
        'uctsm_patient_event_id': {'$nin': active_ids},
        'operational_status': {'$nin': ['completed', 'cancelled']},
    }
    await db.visit_instances.update_many(obsolete_filter, {'$set': {
        'status': 'cancelled', 'operational_status': 'cancelled',
        'canonical_status': 'CANCELLED',
        'manual_review_reason': 'Removed by canonical schedule reconciliation',
        'updated_at': generated_at,
    }})
    await db.patients.update_one({'id': patient['id']}, {'$set': {
        'uctsm_patient_id': str(enrollment.patient_id),
        'assigned_schedule_version_id': str(enrollment.schedule_version_id),
        'uctsm_evaluation_id': str(enrollment.evaluation_id),
        'schedule_assignment_status': 'assigned',
        'schedule_assignment_error': '',
        'schedule_assignment_updated_at': generated_at,
    }})
    patient.update({
        'uctsm_patient_id': str(enrollment.patient_id),
        'assigned_schedule_version_id': str(enrollment.schedule_version_id),
        'uctsm_evaluation_id': str(enrollment.evaluation_id),
        'schedule_assignment_status': 'assigned',
        'schedule_assignment_error': '',
        'schedule_assignment_updated_at': generated_at,
    })
    return len(documents)


def _list_canonical_schedules_sync(organization_id: str, external_trial_id: str):
    from app.services.canonical_bridge import list_schedule_versions

    with _operational_factory()() as session:
        return [
            {
                'schedule_definition_id': str(row.schedule_definition_id),
                'schedule_version_id': str(row.schedule_version_id),
                'name': row.name,
                'schedule_type': row.schedule_type,
                'version_number': row.version_number,
                'status': row.status,
                'protocol_version_label': row.protocol_version_label,
                'effective_from': row.effective_from,
                'approved_at': row.approved_at,
                'is_current_protocol_version': row.is_current_protocol_version,
                'patients': row.patients,
            }
            for row in list_schedule_versions(
                session,
                organization_id=_canonical_uuid(organization_id, 'organization_id'),
                external_trial_id=external_trial_id,
            )
        ]


@api.get('/trials/{trial_id}/uctsm-schedule',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc'))])
async def get_canonical_schedules(trial_id: str, user=Depends(current_user)):
    """Protocol/schedule versions for this trial, newest first (doc 9, Case 10).

    Superseded versions are included on purpose: patients enrolled under one stay
    on it, so a site has to be able to see which schedule each patient is on.
    """
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    organization = await find_organization_by_name(user.get('organization'))
    if not organization or not organization.get('id'):
        raise HTTPException(403, 'No organization context is available')
    try:
        schedules = await run_in_threadpool(
            _list_canonical_schedules_sync, organization['id'], trial_id)
    except (KeyError, RuntimeError, ValueError) as exc:
        raise HTTPException(409, f'Canonical schedule lookup failed: {exc}') from exc
    return serialize({
        'trial_id': trial_id,
        'uctsm_trial_id': trial.get('uctsm_trial_id'),
        'approved_schedule_version_id': trial.get('uctsm_approved_schedule_version_id'),
        'draft_schedule_version_id': trial.get('uctsm_draft_schedule_version_id'),
        'schedules': schedules,
    })


@api.post('/trials/{trial_id}/uctsm-link',
          dependencies=[Depends(require_roles('sponsor', 'cro'))])
async def link_trial_to_uctsm(
    trial_id: str, body: UctsmTrialLinkIn, user=Depends(current_user),
):
    """Explicitly bind an operational trial to one approved canonical schedule."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    organization = await find_organization_by_name(user.get('organization'))
    if not organization or not organization.get('id'):
        raise HTTPException(403, 'No organization context is available')
    try:
        linked = await run_in_threadpool(
            _link_operational_trial_sync,
            organization['id'], trial_id, body,
        )
    except (KeyError, RuntimeError, ValueError) as exc:
        raise HTTPException(409, f'Canonical trial link failed: {exc}') from exc
    link_fields = {
        'uctsm_trial_id': linked['trial_id'],
        'uctsm_schedule_definition_id': linked['schedule_definition_id'],
        'uctsm_approved_schedule_version_id': linked['schedule_version_id'],
        'uctsm_link_status': 'active',
        'uctsm_linked_at': now(),
        'uctsm_linked_by': user['id'],
    }
    await db.trials.update_one({'id': trial_id}, {'$set': link_fields})
    await write_audit(
        user, 'trial.uctsm_link',
        f'Linked trial {trial_id} to approved canonical schedule '
        f'{linked["schedule_version_id"]}',
        target_id=trial_id, trial_id=trial_id,
    )
    return serialize({'trial_id': trial_id, **link_fields})


def _import_canonical_schedules_sync(
    organization_id: str, actor_id: str, trial: dict, definitions: list[dict],
):
    with _operational_factory()() as session:
        if any(item.get('native_schedule') for item in definitions):
            # Cut Add-Trial over (Phase 2): every definition from one Add
            # Trial submission comes from the same upload, so if any of them
            # is native the whole batch is - branch once, not per-definition.
            from app.services.native_import import import_native_schedules

            native = next(item for item in reversed(definitions) if item.get('native_schedule'))
            # One uploaded document owns this draft batch. Older extraction
            # definitions must not attach an amendment to the first PDF's hash.
            definitions = [item for item in definitions
                           if item.get('native_schedule') and
                           item.get('pdf_storage_key') == native.get('pdf_storage_key')]
            canonical_trial, imported = import_native_schedules(
                session,
                organization_id=_canonical_uuid(organization_id, 'organization_id'),
                actor_id=_canonical_uuid(actor_id, 'actor_id'),
                external_trial_id=trial['id'],
                protocol_number=(trial.get('protocol_id') or trial['id']),
                study_title=trial.get('title'),
                document_uri=f"private://{native.get('pdf_storage_key')}",
                document_name=native.get('file_name') or 'protocol.pdf',
                document_hash=native.get('pdf_document_hash') or '',
                definitions=definitions,
            )
        else:
            from app.services.canonical_bridge import import_schedule_definitions

            canonical_trial, imported = import_schedule_definitions(
                session,
                organization_id=_canonical_uuid(organization_id, 'organization_id'),
                actor_id=_canonical_uuid(actor_id, 'actor_id'),
                external_trial_id=trial['id'],
                protocol_number=(trial.get('protocol_id') or trial['id']),
                study_title=trial.get('title'),
                definitions=definitions,
            )
        session.commit()
        return str(canonical_trial.id), [
            {
                'external_schedule_definition_id': item.external_schedule_definition_id,
                'schedule_definition_id': str(item.schedule_definition_id),
                'schedule_version_id': str(item.schedule_version_id),
                'version_number': item.version_number,
                'status': item.status,
                'name': item.name,
                'created': item.created,
            }
            for item in imported
        ]


@api.post('/trials/{trial_id}/uctsm-schedule',
          dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def build_canonical_schedule(trial_id: str, user=Depends(current_user)):
    """Turn this trial's extracted schedule into canonical draft versions.

    This is the join that makes UCTSM the scheduling system for a newly created
    trial: Add Trial extracts once, and the same plan becomes the canonical
    schedule the Sponsor/PI reviews, approves and enrols patients onto. It never
    approves anything - the draft lands in VALIDATION_REQUIRED for human review.
    """
    await _require_uctsm_capability(user, authz_catalog.Capability.SCHEDULE_EXTRACT)
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    organization = await find_organization_by_name(user.get('organization'))
    if not organization or not organization.get('id'):
        raise HTTPException(403, 'No organization context is available')

    definitions = await db.schedule_definitions.find(
        {'trial_id': trial_id}, {'_id': 0}).sort('created_at', 1).to_list(50)
    if not definitions:
        raise HTTPException(
            409,
            'This trial has no extracted protocol schedule yet. Upload the '
            'protocol and complete extraction before building the schedule.',
        )
    for definition in definitions:
        source_id = definition.get('source_extraction_id')
        if not source_id:
            continue
        extraction = await db.protocol_extractions.find_one(
            {'id': source_id}, {'_id': 0, 'option_label': 1, 'option_description': 1,
                                'file_name': 1})
        if extraction:
            definition.update({
                'option_label': extraction.get('option_label') or '',
                'option_description': extraction.get('option_description') or '',
                'file_name': extraction.get('file_name') or 'protocol.pdf',
            })

    try:
        canonical_trial_id, imported = await run_in_threadpool(
            _import_canonical_schedules_sync,
            organization['id'], user['id'], trial, definitions,
        )
    except (KeyError, RuntimeError, ValueError) as exc:
        raise HTTPException(409, f'Canonical schedule import failed: {exc}') from exc

    if not imported:
        raise HTTPException(
            409,
            'The extracted schedule has no visits to build a canonical schedule '
            'from. Review the extraction before continuing.',
        )
    primary = imported[0]
    await db.trials.update_one({'id': trial_id}, {'$set': {
        'uctsm_trial_id': canonical_trial_id,
        'uctsm_schedule_definition_id': primary['schedule_definition_id'],
        'uctsm_draft_schedule_version_id': primary['schedule_version_id'],
        'uctsm_link_status': trial.get('uctsm_link_status') or 'draft',
        'uctsm_schedule_built_at': now(),
    }})
    if any(item['created'] for item in imported):
        await write_audit(
            user, 'trial.uctsm_schedule_build',
            f'Built {len(imported)} canonical schedule draft(s) for '
            f'{trial.get("protocol_id") or trial_id}',
            target_id=trial_id, trial_id=trial_id,
        )
    return serialize({
        'trial_id': trial_id,
        'uctsm_trial_id': canonical_trial_id,
        'schedules': imported,
    })


@api.get('/trials/{trial_id}/uctsm-link',
         dependencies=[Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))])
async def get_trial_uctsm_link(trial_id: str, user=Depends(current_user)):
    """Expose linkage/readiness and patient migration counts without changing data."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    total = await db.patients.count_documents({'trial_id': trial_id})
    assigned = await db.patients.count_documents({
        'trial_id': trial_id, 'schedule_assignment_status': 'assigned',
    })
    assignment_errors = await db.patients.count_documents({
        'trial_id': trial_id, 'schedule_assignment_status': 'error',
    })
    legacy_instances = await db.visit_instances.count_documents({
        'trial_id': trial_id, 'uctsm_source_of_truth': {'$ne': True},
    })
    return serialize({
        'trial_id': trial_id,
        'status': trial.get('uctsm_link_status') or 'unlinked',
        'uctsm_trial_id': trial.get('uctsm_trial_id'),
        'schedule_definition_id': trial.get('uctsm_schedule_definition_id'),
        'approved_schedule_version_id': trial.get('uctsm_approved_schedule_version_id'),
        'patients': {
            'total': total, 'assigned': assigned,
            'unassigned': max(0, total - assigned - assignment_errors),
            'errors': assignment_errors,
        },
        'legacy_visit_instances_requiring_explicit_migration': legacy_instances,
        'ready_for_authoritative_enrollment': bool(
            trial.get('uctsm_trial_id') and trial.get('uctsm_schedule_definition_id')
        ),
    })


# Who the patient is, and what the study team wrote about reaching them. A sponsor or CRO sees the subject only.
PATIENT_IDENTITY = ('full_name', 'email', 'phone', 'dob', 'user_id', 'address', 'emergency_contact', 'notes',
                    'avatar_file_id', 'medical_record_number', 'mrn')


def _without_identity(patient: dict) -> dict:
    subject = str(patient.get('subject_id') or '').strip() or f"SUBJ-{str(patient.get('id') or '')[-4:]}"
    return {**{k: v for k, v in patient.items() if k not in PATIENT_IDENTITY},
            'full_name': subject, 'email': '', 'phone': ''}


@api.get('/patients')
async def list_patients(user=Depends(require_roles('sponsor', 'cro', 'pi', 'crc', 'smo', 'site'))):
    """A hospital's or SMO's administrative staff get their own patients by study ID only, like a sponsor."""
    if user['role'] == 'pi':
        q = {'pi_id': user['id']}
    elif user['role'] == 'crc':
        q = {'crc_id': user['id']}
    elif user['role'] in ('smo', 'site'):
        q = await trial_access.own_patients(db, user) if (user.get('organization') or '').strip() else {'id': None}
    else:
        # sponsor/cro: FAIL-CLOSED — only patients enrolled in a trial owned by
        # the caller's org (created by them, or sponsor_name == their org), the
        # same tie the detail endpoint enforces via _trial_in_caller_org. An
        # empty org / no org trials yields an empty list, never every patient.
        org = (user.get('organization') or '').strip()
        trial_or = [{'created_by': user['id']}]
        if org:
            trial_or.append(trial_access.sponsored_by(org))
        trials = await db.trials.find({'$or': trial_or}, {'_id': 0, 'id': 1}).to_list(2000)
        q = {'trial_id': {'$in': [t['id'] for t in trials]}}
    patients = await db.patients.find(q, {'_id': 0}).to_list(None)
    if patients:
        pids = [p['id'] for p in patients]
        insts = await db.visit_instances.find(
            {'patient_id': {'$in': pids}}, {'_id': 0}).sort('seq', 1).to_list(None)
        by_patient: Dict[str, list] = {}
        for i in insts:
            by_patient.setdefault(i['patient_id'], []).append(i)
        start_today = local_day.start_of_today()
        for p in patients:
            status, next_visit = _derive_patient_status(by_patient.get(p['id'], []), start_today)
            p['status'] = status
            p['next_visit'] = next_visit
        # Protocol-brief patients have no visit rows: their trial's checked template works
        # their status and next visit out (brief_routes.py).
        from brief_routes import summarize_patients as summarize_brief_patients
        await summarize_brief_patients(db, patients)
        if user['role'] not in ('pi', 'crc'):
            for p in patients:
                for field in tuple(p):
                    if field == 'brief' or (field.startswith('brief_') and field != 'brief_schedule'):
                        p.pop(field)
            patients = [_without_identity(p) for p in patients]
    return patients


@api.get('/patients/reminder-sync-status')
async def reminder_sync_status(user=Depends(require_roles('sponsor', 'cro', 'pi', 'crc'))):
    """AD-12: patients whose reminder/calendar sync failed, visible to the
    CRC/PI/sponsor responsible for them - the worker already isolates one
    patient's failure from the rest, but used to only log it. Same
    trial/PI/CRC access scoping as `GET /patients`.
    """
    if user['role'] == 'pi':
        q: dict = {'pi_id': user['id']}
    elif user['role'] == 'crc':
        q = {'crc_id': user['id']}
    else:
        org = (user.get('organization') or '').strip()
        trial_or = [{'created_by': user['id']}]
        if org:
            trial_or.append(trial_access.sponsored_by(org))
        trials = await db.trials.find({'$or': trial_or}, {'_id': 0, 'id': 1}).to_list(2000)
        q = {'trial_id': {'$in': [t['id'] for t in trials]}}
    q['$or'] = [{'uctsm_reminder_sync.status': 'FAILED'},
                {'brief_reminder_sync.status': 'FAILED'}]
    failed = await db.patients.find(q, {
        '_id': 0, 'id': 1, 'full_name': 1, 'trial_id': 1, 'uctsm_reminder_sync': 1,
        'brief_reminder_sync': 1,
    }).to_list(500)
    if user['role'] in ('sponsor', 'cro'):
        failed = [_without_identity(p) for p in failed]
    worker = await db.worker_status.find_one({'id': 'reminder_worker'}, {'_id': 0})
    return {
        'patients': failed,
        'worker_last_run_at': worker.get('last_run_at') if worker else None,
        'worker_truncated_last_run': bool(worker.get('truncated')) if worker else False,
    }

@api.post('/patients', dependencies=[Depends(require_roles('pi', 'crc', 'smo', 'site'))])
async def add_patient(body: PatientIn, user=Depends(current_user)):
    _check_patient_details(body)
    trial = await db.trials.find_one({'id': body.trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to enroll patients in this trial')
    await _open_trial(trial['id'])
    authoritative = os.getenv('UCTSM_AUTHORITATIVE', '').strip().lower() in {'1', 'true', 'yes'}
    if authoritative and not trial.get('uctsm_trial_id'):
        raise HTTPException(
            409,
            'This trial is not linked to an approved canonical schedule. '
            'Link it before enrolling patients.',
        )
    if trial.get('uctsm_trial_id'):
        await _validate_enrolment_schedule(trial, body, user)

    caller_org = (user.get('organization') or '').strip()
    if user['role'] in ('smo', 'site'):
        if not user.get('org_admin'):
            raise HTTPException(403, 'Organization-admin access is required to enroll patients')
    pi_id = user['id'] if user['role'] == 'pi' else body.pi_id
    crc_id = user['id'] if user['role'] == 'crc' else body.crc_id

    # An SMO/site organisation admin is not a clinician and enrols on someone
    # else's behalf, so the PI who carries responsibility for this patient has
    # to be named deliberately. Defaulting first made the guard below
    # unreachable: a colleague was silently assigned a patient they had never
    # accepted, and the enroller saw a 200 as though they had chosen one.
    enroller_is_org_admin = user['role'] in ('smo', 'site')
    if not pi_id and not enroller_is_org_admin:
        pi_id = await _default_trial_staff('pi', body.trial_id, user)
    if not crc_id:
        # Beside the PI when an administrator enrols: a coordinator of that PI's hospital.
        chosen = await db.users.find_one({'id': pi_id}, PUBLIC_USER) if enroller_is_org_admin and pi_id else None
        crc_id = await _default_trial_staff('crc', body.trial_id, chosen or user)
    if enroller_is_org_admin and not pi_id:
        raise HTTPException(400, 'Select the PI responsible for this patient')
    for staff_id, expected_role, label in (
        (pi_id, 'pi', 'PI'), (crc_id, 'crc', 'CRC'),
    ):
        if not staff_id:
            continue
        staff = await db.users.find_one(
            {'id': staff_id}, {'_id': 0, 'role': 1, 'organization': 1})
        if not staff or staff.get('role') != expected_role:
            raise HTTPException(400, f'Selected {label} is invalid')
        if caller_org and (staff.get('organization') or '').strip() != caller_org:
            raise HTTPException(403, f'Selected {label} must belong to your site')

    # Server-side duplicate subject-ID guard (scoped to the trial) — the client
    # warns optimistically, but the DB is the source of truth.
    if body.subject_id:
        dup = await db.patients.find_one(
            {'trial_id': body.trial_id, 'subject_id': body.subject_id},
            {'_id': 0, 'id': 1})
        if dup:
            raise HTTPException(409, f'Subject ID {body.subject_id} already exists in this trial')
    pid = str(uuid.uuid4())
    values = body.dict()
    values['pi_id'] = pi_id
    values['crc_id'] = crc_id
    doc = {
        'id': pid, **values,
        'created_by': user['id'],
        'created_at': now(),
        'enrolled_date': body.enrolled_date or local_day.today().isoformat(),
        'completed_visit_ids': [],
        'avatar_initials': patient_initials(body.avatar_initials, body.full_name),
    }
    await db.patients.insert_one(doc)
    created = await _project_operational_enrollment(doc, trial, user)
    schedule_source = 'canonical UCTSM'
    if created < 0:
        created = await materialize_visit_instances(doc)
        schedule_source = 'legacy templates'
    await write_audit(user, 'patient.enroll',
                      f"Enrolled a patient in trial {doc['trial_id']} "
                      f"({created} visit instance(s) materialized from {schedule_source})",
                      target_id=pid, patient_id=pid, trial_id=doc['trial_id'])
    return serialize(doc)


def _usable_invitation() -> dict:
    """Query: invitations that can still be used. An expired one no longer blocks a new one."""
    return {'$or': [{'status': 'accepting'}, {'status': 'pending', 'expires_at': {'$gt': now()}}]}


def _check_patient_details(body: 'PatientIn') -> None:
    """Name, date of birth and phone are real before a patient is added or invited; the phone is stored as +<code>."""
    body.full_name = ' '.join((body.full_name or '').split())
    if not any(ch.isalpha() for ch in body.full_name) or len(body.full_name) > 120:
        raise HTTPException(400, "Enter the patient's full name")
    if body.dob:
        body.dob = normalize_registration_profile('patient', {'dob': body.dob})['dob']
    if (body.phone or '').strip():
        body.phone = normalize_phone(body.phone)


INVITE_SMS_PER_DAY = 3   # to one phone, whoever invites it


def _invitation_sms_configured() -> bool:
    return bool(os.environ.get('MSG91_AUTHKEY') and os.environ.get('MSG91_INVITE_TEMPLATE_ID'))


async def _text_patient_invitation(invitation: dict) -> bool:
    """Text a patient their invitation code. True only when the provider took it. It never stops the invitation: the
    person who invites also has the code, and is told when no SMS went out. Staff always have an email, so they get it
    there and never by SMS (owner, 2026-12-24)."""
    phone = invitation.get('phone')
    if invitation.get('role') != 'patient' or not phone or not _invitation_sms_configured():
        return False
    key, at = f'invite-sms:{phone}', now()
    await db.otp_throttle.delete_one({'_id': key, 'expires_at': {'$lte': at}})
    row = await db.otp_throttle.find_one_and_update(
        {'_id': key}, {'$inc': {'count': 1}, '$setOnInsert': {'expires_at': at + timedelta(days=1)}},
        upsert=True, return_document=ReturnDocument.AFTER)
    if row['count'] > INVITE_SMS_PER_DAY:
        logging.warning('No invitation SMS: this phone already got %s today', INVITE_SMS_PER_DAY)
        return False
    try:
        await run_in_threadpool(otp_service.send_invitation_sms, phone, normalize_invite_code(invitation['token']),
                                invitation.get('inviter_organization') or invitation.get('org') or '')
    except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
        return False
    return True


@api.get('/patients/invite/check-availability',
         dependencies=[Depends(require_roles('pi', 'crc', 'smo', 'site'))])
async def check_patient_invitation_availability(
    trial_id: str,
    subject_id: Optional[str] = None,
    email: Optional[str] = None,
    user=Depends(current_user),
):
    """Validate patient invite identifiers before the staff member submits."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to enroll patients in this trial')
    await _open_trial(trial['id'])

    result = {'subject_id': None, 'email': None, 'sms': _invitation_sms_configured()}
    if subject_id and subject_id.strip():
        normalized_subject = subject_id.strip()
        patient_exists = await db.patients.find_one(
            {'trial_id': trial_id, 'subject_id': normalized_subject}, {'_id': 0, 'id': 1})
        invite_exists = await db.invitations.find_one(
            {'trial_id': trial_id, **_usable_invitation(),
             'patient_data.subject_id': normalized_subject},
            {'_id': 0, 'id': 1})
        result['subject_id'] = {
            'available': not bool(patient_exists or invite_exists),
            'message': (
                f'{normalized_subject} is already enrolled or has a pending invitation for this trial.'
                if patient_exists or invite_exists else ''
            ),
        }
    if email and email.strip():
        normalized_email = email.strip().lower()
        # Someone who already is a patient in the app can join another trial.
        user_exists = await db.users.find_one(
            {'email': normalized_email, 'role': {'$ne': 'patient'}}, {'_id': 0, 'id': 1})
        invite_exists = await db.invitations.find_one(
            {'email': normalized_email, 'trial_id': trial_id, **_usable_invitation()},
            {'_id': 0, 'id': 1})
        result['email'] = {
            'available': not bool(user_exists or invite_exists),
            'message': (
                'This email already belongs to an account or has a pending patient invitation.'
                if user_exists or invite_exists else ''
            ),
        }
    return result


@api.post('/patients/invite', dependencies=[Depends(require_roles('pi', 'crc', 'smo', 'site'))])
async def invite_patient_for_enrollment(body: PatientInvitationIn, user=Depends(current_user)):
    """Invite a patient to register, then enrol them only after acceptance."""
    _check_patient_details(body)
    email = _real_email(body.email) if body.email else None
    phone = body.phone
    if not phone:
        raise HTTPException(400, 'Phone number is required')

    trial = await db.trials.find_one({'id': body.trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to enroll patients in this trial')
    await _open_trial(trial['id'])
    authoritative = os.getenv('UCTSM_AUTHORITATIVE', '').strip().lower() in {'1', 'true', 'yes'}
    if authoritative and not trial.get('uctsm_trial_id'):
        raise HTTPException(
            409,
            'This trial is not linked to an approved canonical schedule. '
            'Link it before inviting patients.',
        )
    # A trial whose schedule comes from its protocol brief: the record is checked against the
    # brief and stored with the invitation (brief_routes.enrolment_fields).
    from brief_routes import enrolment_fields as brief_enrolment_fields
    brief_fields = await brief_enrolment_fields(db, body.trial_id, body.brief, body.brief_version, user)
    if not brief_fields and trial.get('uctsm_trial_id'):
        await _validate_enrolment_schedule(trial, body, user)

    caller_org = (user.get('organization') or '').strip()
    if user['role'] in ('smo', 'site') and not user.get('org_admin'):
        raise HTTPException(403, 'Organization-admin access is required to enroll patients')
    pi_id = user['id'] if user['role'] == 'pi' else body.pi_id
    crc_id = user['id'] if user['role'] == 'crc' else body.crc_id

    # An SMO/site organisation admin is not a clinician and enrols on someone
    # else's behalf, so the PI who carries responsibility for this patient has
    # to be named deliberately. Defaulting first made the guard below
    # unreachable: a colleague was silently assigned a patient they had never
    # accepted, and the enroller saw a 200 as though they had chosen one.
    enroller_is_org_admin = user['role'] in ('smo', 'site')
    if not pi_id and not enroller_is_org_admin:
        pi_id = await _default_trial_staff('pi', body.trial_id, user)
    if not crc_id:
        # Beside the PI when an administrator enrols: a coordinator of that PI's hospital.
        chosen = await db.users.find_one({'id': pi_id}, PUBLIC_USER) if enroller_is_org_admin and pi_id else None
        crc_id = await _default_trial_staff('crc', body.trial_id, chosen or user)
    if enroller_is_org_admin and not pi_id:
        raise HTTPException(400, 'Select the PI responsible for this patient')
    for staff_id, expected_role, label in (
        (pi_id, 'pi', 'PI'),
        (crc_id, 'crc', 'CRC'),
    ):
        if not staff_id:
            continue
        staff = await db.users.find_one(
            {'id': staff_id}, {'_id': 0, 'role': 1, 'organization': 1})
        if not staff or staff.get('role') != expected_role:
            raise HTTPException(400, f'Selected {label} is invalid')
        if caller_org and (staff.get('organization') or '').strip() != caller_org:
            raise HTTPException(403, f'Selected {label} must belong to your site')

    if body.subject_id:
        duplicate_patient = await db.patients.find_one(
            {'trial_id': body.trial_id, 'subject_id': body.subject_id},
            {'_id': 0, 'id': 1})
        duplicate_invite = await db.invitations.find_one(
            {'trial_id': body.trial_id, **_usable_invitation(),
             'patient_data.subject_id': body.subject_id},
            {'_id': 0, 'id': 1})
        if duplicate_patient or duplicate_invite:
            raise HTTPException(409, f'Subject ID {body.subject_id} already exists or is awaiting registration in this trial')
    contact_matches = [{'phone': phone}]
    if email:
        contact_matches.append({'email': email})
    for match in contact_matches:
        holder = await db.users.find_one(match, {'_id': 0, 'id': 1, 'role': 1})
        if holder and holder.get('role') != 'patient':
            raise HTTPException(409, 'This phone number or email belongs to a staff account, so a patient cannot join with it')
        enrolled = await db.patients.find_one({'trial_id': body.trial_id, '$or': [match] + (
            [{'user_id': holder['id']}] if holder else [])}, {'_id': 0, 'id': 1})
        if enrolled:
            raise HTTPException(409, 'This person is already enrolled in this trial')
    existing_invite = await db.invitations.find_one(
        {'$and': [{'$or': contact_matches}, _usable_invitation()], 'trial_id': body.trial_id, 'role': 'patient'},
        {'_id': 0, 'id': 1})
    if existing_invite:
        raise HTTPException(
            409,
            'A pending patient invitation already exists for this phone number or email and trial',
        )

    patient_data = body.dict()
    patient_data['email'] = email or ''
    patient_data['phone'] = phone
    patient_data['pi_id'] = pi_id
    patient_data['crc_id'] = crc_id
    patient_data.pop('brief', None)
    patient_data.pop('brief_version', None)
    if brief_fields:
        # The protocol-brief version this patient follows; a later save never moves them.
        patient_data.update(brief_fields)
    token = new_invite_code()
    invitation = {
        'id': str(uuid.uuid4()), 'token': token,
        'email': email or '', 'phone': phone,
        'full_name': body.full_name, 'designation': '', 'role': 'patient',
        'trial_id': body.trial_id, 'invited_by': user['id'],
        'org': caller_org, 'site': '',
        'inviter_name': user.get('full_name') or '',
        'inviter_organization': caller_org,
        'status': 'pending', 'created_at': now(),
        'expires_at': now() + timedelta(days=INVITE_TTL_DAYS),
        'resend_count': 0, 'patient_data': patient_data,
    }
    await db.invitations.insert_one(invitation)
    if email:
        try:
            await run_in_threadpool(
                otp_service.send_invitation_email,
                email,
                _invite_link(token),
                invitation['full_name'],
                invitation['inviter_name'],
                invitation['inviter_organization'],
            )
        except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
            await db.invitations.delete_one({'id': invitation['id']})
            raise HTTPException(502, 'The patient invitation email could not be delivered.')
    sms_sent = await _text_patient_invitation(invitation)
    account = await _patient_account_for(invitation)
    if account:
        await notify_service.deliver(
            db, account['id'], code='S17', title='Invited to another study',
            body=f"{invitation['inviter_name'] or 'Your study team'} invited you to another study. Open Home to read about it and join.",
            push_body='You are invited to another study.', key=f"S17:{invitation['id']}", route='/(app)/patient/dashboard')
    await write_audit(user, 'patient.invite',
                      f"Invited a patient to register for trial {body.trial_id}",
                      target_id=invitation['id'], trial_id=body.trial_id)
    return {
        **serialize(invitation),
        'invite_link': _invite_link(token),
        'sms_sent': sms_sent,
        'message': (
            'Patient invitation sent by SMS and email.' if email and sms_sent
            else 'Patient invitation sent by SMS.' if sms_sent
            else 'Patient invitation sent by email.' if email
            else 'Patient invitation created. Share the invitation code with the patient.'
        ),
    }


@api.get('/patients/{patient_id}')
async def get_patient(patient_id: str, user=Depends(require_roles('sponsor', 'cro', 'pi', 'crc'))):
    """Patient detail: the patient record + its trial + its visit instances."""
    p = await _require_patient(user, patient_id)
    if user['role'] in ('sponsor', 'cro'):
        p = _without_identity(
            {key: value for key, value in p.items() if key != 'brief' and not key.startswith('brief_')})
    trial = await db.trials.find_one({'id': p.get('trial_id')}, {'_id': 0})
    raw_instances = _order_visit_instances(
        await db.visit_instances.find({'patient_id': patient_id}, {'_id': 0}).to_list(500))
    instances = [await _ensure_visit_instance_workflow(row) for row in raw_instances]
    return {**p, 'trial': trial, 'instances': instances}


def _audit_trail_canonical_sync(mongo_patient_id: str) -> list[dict]:
    """The canonical (SQL) half of one patient's audit trail.

    Runs on the threadpool - a fresh SQL session, resolves the linked
    canonical patient via `external_patient_id` (the same lookup
    `_apply_canonical_dates` already uses), then reads every AuditEvent whose
    entity is that patient or something that belongs to them. Built by
    enumerating every `entity_type=`/`entity_id=` an AuditEvent construction
    site in app/ actually uses for a patient-owned row (grep, not guesswork):
    PATIENT (patient.id itself - activity records, state changes, schedule
    version assignment), PATIENT_EVENT (current_events()'s own ids - occurrence
    recording), PATIENT_ANCHOR (candidate ids, including ones derived from a
    recorded occurrence), PATIENT_CONDITION (condition ids), and
    SCHEDULE_IMPACT_PROPOSAL (proposal ids - impact_service.py's preview/
    confirm/cancel audit trail keys on the PROPOSAL's own id, not the
    patient's, so it would otherwise be invisible here). This is the concrete,
    boundable set of canonical rows one patient can have today - not a
    generic cross-table join engine, and not exhaustive against every entity
    type that could ever exist, only every one that exists now.
    """
    from sqlalchemy import select as _select
    from app.db import models as _db
    from app.db.base import get_session
    from app.services.schedule_service import PatientScheduleService

    for session in get_session():
        try:
            linked = session.scalar(_select(_db.Patient).where(
                _db.Patient.external_patient_id == mongo_patient_id,
            ))
            if linked is None:
                return []
            entity_ids = {linked.id}
            if linked.current_schedule_version_id is not None:
                entity_ids.update(
                    item.id for item in PatientScheduleService(session).current_events(
                        linked.id, linked.current_schedule_version_id)
                )
            entity_ids.update(session.scalars(_select(_db.PatientAnchor.id).where(
                _db.PatientAnchor.patient_id == linked.id)))
            entity_ids.update(session.scalars(_select(_db.PatientCondition.id).where(
                _db.PatientCondition.patient_id == linked.id)))
            entity_ids.update(session.scalars(_select(_db.ScheduleImpactProposal.id).where(
                _db.ScheduleImpactProposal.patient_id == linked.id)))
            rows = session.scalars(_select(_db.AuditEvent).where(
                _db.AuditEvent.entity_id.in_(entity_ids),
            ).order_by(_db.AuditEvent.created_at))
            return [
                {
                    'source': 'canonical', 'action': item.action,
                    'entity_type': item.entity_type,
                    'actor_id': str(item.actor_id) if item.actor_id else None,
                    'before': item.before, 'after': item.after, 'reason': item.reason,
                    'created_at': item.created_at,
                }
                for item in rows
            ]
        finally:
            session.close()
    return []


def _as_aware(value) -> datetime:
    """SQLite (the test/dev backend) can return a naive datetime even for a
    timezone(True) column; Mongo's own `now()` never is. Comparing the two
    logs by timestamp must not crash on that difference."""
    if not isinstance(value, datetime):
        return datetime.min.replace(tzinfo=timezone.utc)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


@api.get('/patients/{patient_id}/audit-trail')
async def patient_audit_trail(
    patient_id: str, user=Depends(require_roles('sponsor', 'cro', 'pi', 'crc')),
):
    """Both audit logs, for one patient, merged and time-ordered.

    Doc's Consistency Conventions: two audit logs exist by design for as long
    as AD-1 runs - canonical schedule meaning/evaluation writes
    `uctsm_audit_events`, operational workflow state writes Mongo
    `audit_logs` - and "neither log may be read alone and presented as
    complete." This is that combined view.
    """
    await _require_patient(user, patient_id)

    operational = await db.audit_logs.find(
        {'$or': [{'target_id': patient_id}, {'patient_id': patient_id}]}, {'_id': 0},
    ).to_list(1000)
    if user['role'] in ('sponsor', 'cro'):
        subject = await db.patients.find_one({'id': patient_id}, {'_id': 0})
        operational = [_deidentify_audit_row(item, subject) for item in operational]
    operational_entries = [
        {
            'source': 'operational', 'action': item.get('action'),
            'entity_type': item.get('category'),
            'actor_id': item.get('user_id'), 'reason': item.get('detail'),
            'before': None, 'after': item.get('changes'),
            'created_at': item.get('created_at'),
        }
        for item in operational
    ]
    canonical_entries = await run_in_threadpool(_audit_trail_canonical_sync, patient_id)

    combined = sorted(
        [*operational_entries, *canonical_entries],
        key=lambda item: _as_aware(item.get('created_at')),
    )
    for item in combined:
        item['created_at'] = iso(item.get('created_at'))
    return {'patient_id': patient_id, 'entries': combined}


@api.post('/patients/{patient_id}/uctsm-reconcile',
          dependencies=[Depends(require_roles('pi', 'crc', 'smo', 'site'))])
async def reconcile_patient_uctsm(patient_id: str, user=Depends(current_user)):
    """Retry a failed/idempotent canonical projection; never migrates legacy rows silently."""
    patient = await db.patients.find_one({'id': patient_id}, {'_id': 0})
    if not patient:
        raise HTTPException(404, 'Patient not found')
    trial = await db.trials.find_one({'id': patient.get('trial_id')}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this patient')
    await refuse_if_migrated(patient_id, route='/api/patients/{patient_id}/uctsm-reconcile')
    legacy_count = await db.visit_instances.count_documents({
        'patient_id': patient_id, 'uctsm_source_of_truth': {'$ne': True},
    })
    if legacy_count and not patient.get('uctsm_patient_id'):
        raise HTTPException(
            409,
            f'{legacy_count} legacy visit instance(s) require an explicit migration '
            'impact preview; automatic reconciliation is blocked.',
        )
    created = await _project_operational_enrollment(patient, trial, user)
    if created < 0:
        raise HTTPException(409, 'Trial is not linked to a canonical schedule')
    await write_audit(
        user, 'patient.uctsm_reconcile',
        f'Reconciled {created} canonical schedule event(s)',
        target_id=patient_id, trial_id=patient['trial_id'],
    )
    return {
        'patient_id': patient_id, 'status': 'assigned',
        'projected_events': created,
        'uctsm_patient_id': patient.get('uctsm_patient_id'),
        'schedule_version_id': patient.get('assigned_schedule_version_id'),
    }

@api.get('/patients/{patient_id}/visits')
async def get_patient_visits(patient_id: str, user=Depends(require_roles('sponsor', 'cro', 'pi', 'crc'))):
    await _require_patient(user, patient_id)
    rows = _order_visit_instances(
        await db.visit_instances.find({'patient_id': patient_id}, {'_id': 0}).to_list(500))
    patient = await db.patients.find_one({'id': patient_id}, {'_id': 0})
    rows = await _apply_canonical_dates(patient, rows)
    return [await _ensure_visit_instance_workflow(row) for row in rows]


class PatientVisitIn(BaseModel):
    """An extra, one-off visit added to a single patient's own schedule.

    This is the unscheduled/ad-hoc case — an unplanned safety check, a repeat
    lab, a re-consent — not a protocol amendment. It is added against a
    calendar date the site already knows, so it slots into the timeline
    between the protocol visits it falls between rather than at either end.
    """
    name: str = Field(min_length=1, max_length=200)
    scheduled_date: str
    visit_type: Literal['Hospital', 'Phone', 'Remote', 'Home'] = 'Hospital'
    window_days: int = Field(default=0, ge=0, le=365)
    note: Optional[str] = Field(default=None, max_length=2000)
    activities: List[str] = Field(default_factory=list)
    reason: Optional[str] = Field(default=None, max_length=500)


@api.post('/patients/{patient_id}/visits', status_code=201)
async def add_patient_visit(patient_id: str, body: PatientVisitIn,
                            user=Depends(require_roles('pi', 'crc'))):
    """Add one extra dated visit to THIS patient's schedule.

    Never touches the trial's visit templates, so no other patient is
    affected. The visit is placed by its date: `_insertion_seq` gives it an
    ordering number between its two dated neighbours, so it reads as an
    insertion into the middle of the schedule and every protocol visit keeps
    the number the site already knows it by.
    """
    patient = await _require_patient(user, patient_id)
    await refuse_if_migrated(patient_id, route='/api/patients/{patient_id}/visits')
    try:
        scheduled = datetime.fromisoformat(body.scheduled_date.replace('Z', '+00:00'))
    except ValueError:
        raise HTTPException(400, 'scheduled_date must be an ISO 8601 date/datetime')
    if scheduled.tzinfo is None:
        scheduled = scheduled.replace(tzinfo=timezone.utc)
    existing = await db.visit_instances.find(
        {'patient_id': patient_id}, {'_id': 0}).to_list(500)
    window_start, window_end = _schedule_window({'window_days': body.window_days}, scheduled)
    activities = [item.strip() for item in body.activities if item and item.strip()]
    n = now()
    visit_id = str(uuid.uuid4())
    doc = {
        'id': visit_id,
        'patient_id': patient_id,
        'trial_id': patient.get('trial_id'),
        # No template: this visit exists for this patient only.
        'visit_template_id': None,
        'name': body.name.strip(),
        'seq': _insertion_seq(existing, scheduled),
        'visit_number': None,
        'unscheduled': True,
        'unscheduled_reason': (body.reason or '').strip(),
        'activities': activities,
        'procedures': [],
        'visit_type': body.visit_type,
        'location': '',
        'window_days': body.window_days,
        'scheduled_date': scheduled,
        'scheduled_end': None,
        'window_start': window_start,
        'window_end': window_end,
        'status': 'planned',
        'operational_status': 'planned',
        'manual_review_reason': '',
        'note': (body.note or '').strip(),
        # No template to derive stable task ids from — the instance's own id
        # is the stable namespace for this one-off visit's tasks.
        'clinical_tasks': _visit_task_snapshot(
            {'id': visit_id}, 'clinical', activities),
        'admin_tasks': [],
        'comments': [],
        'created_by': user['id'],
        'updated_by': user['id'],
        'updated_at': n,
        'created_at': n,
    }
    await db.visit_instances.insert_one(doc)
    await write_audit(
        user, 'visit_instance.add_unscheduled',
        f"Added unscheduled visit '{doc['name']}' on {iso(scheduled)} for patient {patient_id}",
        target_id=doc['id'], patient_id=patient_id, trial_id=patient.get('trial_id'),
        changes={'name': doc['name'], 'scheduled_date': iso(scheduled),
                 'seq': doc['seq'], 'reason': doc['unscheduled_reason']})
    return await _ensure_visit_instance_workflow(
        await db.visit_instances.find_one({'id': doc['id']}, {'_id': 0}))


@api.delete('/patients/{patient_id}/visits/{instance_id}')
async def delete_patient_visit(patient_id: str, instance_id: str,
                               user=Depends(require_roles('pi', 'crc'))):
    """Remove an extra visit that was added by mistake.

    Only ever an added (`unscheduled`) visit — a protocol visit belongs to the
    approved schedule and is cancelled through its status, never deleted."""
    await _require_patient(user, patient_id)
    await refuse_if_migrated(patient_id, route='/api/patients/{patient_id}/visits/{instance_id}')
    inst = await db.visit_instances.find_one(
        {'id': instance_id, 'patient_id': patient_id}, {'_id': 0})
    if not inst:
        raise HTTPException(404, 'Visit instance not found')
    if not inst.get('unscheduled'):
        raise HTTPException(409, 'Protocol visits cannot be deleted; cancel the visit instead')
    await db.visit_instances.delete_one({'id': instance_id})
    await write_audit(
        user, 'visit_instance.delete_unscheduled',
        f"Removed unscheduled visit '{inst.get('name', '')}' for patient {patient_id}",
        target_id=instance_id, patient_id=patient_id, trial_id=inst.get('trial_id'))
    return {'ok': True}


# ── Organizations directory ─────────────────────────────────────────────────
@api.get('/organizations')
async def list_organizations(type: Optional[str] = None, search: Optional[str] = None,
                             include_platform_contact: bool = False,
                             user=Depends(optional_current_user)):
    """Directory of known organizations. Sign-up (no account yet) gets the names that
    match what was typed and nothing else about them.

    Directory searches never include staff contact data. The deprecated
    ``include_platform_contact`` parameter is accepted for client compatibility
    but intentionally ignored; callers must use the exact organization contact
    endpoint after selecting a specific organization.
    """
    q: Dict = {}
    if (user or {}).get('role') == 'patient':
        user = None   # a patient needs no directory: the same short answer as before signing in
    if not user and len((search or '').strip()) < 2:
        return []
    if type:
        q['type'] = type
    if search and search.strip():
        q['name'] = {'$regex': re.escape(search.strip()), '$options': 'i'}
    if not user:
        return await db.organizations.find(
            q, {'_id': 0, 'id': 1, 'name': 1, 'type': 1}).sort('name', 1).to_list(20)
    # Contact details are given one organization at a time (/organizations/{id}/contact), to those who may have them.
    return await db.organizations.find(q, {'_id': 0, **{key: 1 for key in (
        'id', 'name', 'type', 'status', 'address', 'city', 'state', 'hospital_type')}}).sort('name', 1).to_list(200)


def _client_key(request: Request) -> str:
    """The caller's address, kept only as a hash."""
    peer = request.client.host if request.client else ''
    raw_client = audit_trail._ip(dict(request.headers), peer) or peer or 'unknown'
    return hashlib.sha256(raw_client.encode("utf-8")).hexdigest()[:24]


async def _enforce_client_rate(request: Request, kind: str, limit: int, detail: str):
    """Limit public lookups per caller and minute without keeping raw IPs."""
    key = f"{kind}:{_client_key(request)}"
    n = now()
    window_seconds = 60
    try:
        doc = await db.public_api_throttle.find_one({"_id": key})
        if doc and (n - doc["window_start"]).total_seconds() < window_seconds:
            if doc["count"] >= limit:
                raise HTTPException(429, detail)
            await db.public_api_throttle.update_one({"_id": key}, {"$inc": {"count": 1}})
        else:
            await db.public_api_throttle.replace_one(
                {"_id": key},
                {"_id": key, "count": 1, "window_start": n,
                 "expires_at": n + timedelta(seconds=window_seconds)},
                upsert=True,
            )
    except HTTPException:
        raise
    except Exception as exc:
        # Sign-up should keep working during a transient throttle-store issue;
        # Google Cloud's quota remains the hard spending backstop for places.
        logging.warning("Rate-limit store unavailable: %s", exc)


async def _enforce_places_rate_limit(request: Request):
    await _enforce_client_rate(
        request, 'places', max(10, int(os.environ.get("GOOGLE_PLACES_REQUESTS_PER_MINUTE", "60"))),
        "Too many address searches. Please wait a moment and try again.")


async def _enforce_signup_rate_limit(request: Request, kind: str):
    """These answers say whether an email or phone has an account, so they cannot be asked in bulk."""
    await _enforce_client_rate(request, kind, 60, 'Too many requests. Please wait a minute and try again.')


@api.get('/public/places/hospitals/autocomplete')
async def hospital_place_autocomplete(
    request: Request,
    input: str = Query(min_length=2, max_length=120),
    session_token: str = Query(min_length=1, max_length=36),
):
    await _enforce_places_rate_limit(request)
    try:
        predictions = await run_in_threadpool(
            google_places.autocomplete_hospitals, input, session_token)
        return {"predictions": predictions}
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except google_places.PlacesNotConfigured:
        raise HTTPException(503, "Hospital address search is not configured")
    except google_places.PlacesUpstreamError:
        raise HTTPException(502, "Hospital address search is temporarily unavailable")


@api.get('/public/places/hospitals/{place_id}')
async def hospital_place_details(
    place_id: str,
    request: Request,
    session_token: str = Query(min_length=1, max_length=36),
):
    await _enforce_places_rate_limit(request)
    try:
        return await run_in_threadpool(
            google_places.place_address, place_id, session_token)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except google_places.PlacesNotConfigured:
        raise HTTPException(503, "Hospital address search is not configured")
    except google_places.PlacesUpstreamError:
        raise HTTPException(502, "Hospital address search is temporarily unavailable")


@api.get('/public/places/organizations/autocomplete')
async def organization_place_autocomplete(
    request: Request,
    input: str = Query(min_length=2, max_length=120),
    session_token: str = Query(min_length=1, max_length=36),
):
    await _enforce_places_rate_limit(request)
    try:
        predictions = await run_in_threadpool(
            google_places.autocomplete_organizations, input, session_token)
        return {"predictions": predictions}
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except google_places.PlacesNotConfigured:
        raise HTTPException(503, "Organization search is not configured")
    except google_places.PlacesUpstreamError:
        raise HTTPException(502, "Organization search is temporarily unavailable")


@api.get('/public/places/organizations/{place_id}')
async def organization_place_details(
    place_id: str,
    request: Request,
    session_token: str = Query(min_length=1, max_length=36),
):
    await _enforce_places_rate_limit(request)
    try:
        return await run_in_threadpool(
            google_places.place_address, place_id, session_token)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except google_places.PlacesNotConfigured:
        raise HTTPException(503, "Organization search is not configured")
    except google_places.PlacesUpstreamError:
        raise HTTPException(502, "Organization search is temporarily unavailable")


async def _public_platform_admin_contact() -> Optional[dict]:
    """Return the configured MTB Platform Administrator contact only.

    Registration duplicate warnings must never disclose PI, CRC, investigator,
    or organization-member details, even when that member is an org admin.
    """
    config = await app_config()
    email = config.get('support_email') or ''
    phone = config.get('support_phone') or ''
    if not email and not phone:
        return None
    return {
        'name': 'MTB Platform Support',
        'designation': 'Platform Administrator',
        'email': email,
        'phone': phone,
    }


@api.get('/organizations/registration-check')
async def organization_registration_check(
    name: str,
    google_place_id: Optional[str] = Query(default=None, max_length=255),
):
    """Authoritative duplicate check used at the end of org registration.

    A Google Place ID is authoritative when supplied; exact normalized name is
    the fallback for manual entry and older organizations. Contact information
    is always the configured MTB Platform Administrator, never organization
    members such as PIs, CRCs, investigators, or organization admins.
    """
    place_id = str(google_place_id or '').strip()
    if place_id and not google_places.PLACE_ID_RE.fullmatch(place_id):
        raise HTTPException(400, 'Invalid Google Place ID')
    organization = await find_existing_organization(name, place_id)
    if not organization:
        return {'exists': False, 'organization': None, 'platform_contact': None}
    public_organization = {
        'id': organization.get('id') or '',
        'name': organization.get('name') or '',
        'type': organization.get('type') or '',
    }
    return {
        'exists': True,
        'organization': public_organization,
        'platform_contact': await _public_platform_admin_contact(),
    }


@api.get('/organizations/{org_id}/platform-contact')
async def organization_platform_contact(org_id: str):
    """Exact-match registration confirmation contract for an existing org."""
    organization = await db.organizations.find_one(
        {'id': org_id, 'status': {'$ne': 'merged'}},
        {'_id': 0, 'id': 1, 'name': 1, 'type': 1, 'status': 1,
         'email': 1, 'contact': 1, 'contact_name': 1},
    )
    if not organization:
        raise HTTPException(404, 'Organization not found')
    return {
        'organization': {
            'id': organization['id'],
            'name': organization.get('name') or '',
            'type': organization.get('type') or '',
        },
        'platform_contact': await _public_platform_admin_contact(),
    }

# ── Notifications ───────────────────────────────────────────────────────────
@api.get('/notifications')
async def my_notifications(user=Depends(current_user)):
    # 'withdrawn' only exists on schedule-reminder documents (doc s15): a
    # moved or cancelled visit withdraws its old reminder rather than leaving
    # it visible as if still due. Absent for every other notification type,
    # so $ne True includes them unchanged.
    # 'in_app': False marks push-only rows (chat messages: the chat has its own unread badge).
    items = await db.notifications.find(
        {'user_id': user['id'], 'withdrawn': {'$ne': True}, 'in_app': {'$ne': False}}, {'_id': 0},
    ).sort('created_at', -1).to_list(100)
    return items

@api.get('/notifications/unread-count')
async def unread_notification_count(user=Depends(current_user)):
    count = await db.notifications.count_documents(
        {'user_id': user['id'], 'read': {'$ne': True}, 'withdrawn': {'$ne': True}, 'in_app': {'$ne': False}})
    return {'count': count}

@api.post('/notifications/read-all')
async def mark_all_notifications_read(user=Depends(current_user)):
    r = await db.notifications.update_many(
        {'user_id': user['id'], 'read': {'$ne': True}}, {'$set': {'read': True}})
    await write_audit(user, 'notifications.read_all',
                      f'Marked {r.modified_count} notification(s) as read')
    return {'ok': True, 'count': r.modified_count}

@api.post('/notifications/{nid}/read')
async def mark_read(nid: str, user=Depends(current_user)):
    await db.notifications.update_one({'id': nid, 'user_id': user['id']}, {'$set': {'read': True}})
    return {'ok': True}

# ── Conversations & Messages ────────────────────────────────────────────────
async def _require_conversation_member(cid: str, user_id: str) -> dict:
    """Load a conversation and fail closed unless the caller participates."""
    conv = await db.conversations.find_one({'id': cid}, {'_id': 0})
    if not conv:
        raise HTTPException(404, 'Conversation not found')
    if user_id not in conv.get('participant_ids', []):
        raise HTTPException(403, 'You are not a participant in this conversation')
    return conv


async def _patient_chat_assignment(patient_user_id: str, staff_user_id: str) -> bool:
    """Patients may chat only with the PI/CRC assigned to their enrollment."""
    patient_user = await db.users.find_one(
        {'id': patient_user_id}, {'_id': 0, 'email': 1})
    if not patient_user:
        return False
    patient = await db.patients.find_one({
        '$and': [
            {'$or': [
                {'user_id': patient_user_id},
                {'user_id': {'$exists': False}, 'email': patient_user.get('email')},
                {'user_id': None, 'email': patient_user.get('email')},
            ]},
            {'$or': [{'pi_id': staff_user_id}, {'crc_id': staff_user_id}]},
        ],
    }, {'_id': 0, 'id': 1})
    return patient is not None


async def _chat_trial_ids(user: dict) -> set:
    """Trials that establish a clinical working relationship for a staff user."""
    ids = set()
    uid = user['id']
    role = user.get('role')
    org = (user.get('organization') or '').strip()

    if role in ('pi', 'crc'):
        key = 'pi_id' if role == 'pi' else 'crc_id'
        ids.update(await db.patients.distinct('trial_id', {key: uid}))

    ids.update(await db.trials.distinct('id', {'created_by': uid}))

    if role in ('sponsor', 'cro') and org:
        ids.update(await db.trials.distinct('id', trial_access.sponsored_by(org)))

    if role in ('smo', 'site') and org:
        member_ids = await db.users.distinct('id', {'organization': org})
        ids.update(await db.trials.distinct('id', {'created_by': {'$in': member_ids}}))
        ids.update(await db.patients.distinct('trial_id', {
            '$or': [
                {'pi_id': {'$in': member_ids}},
                {'crc_id': {'$in': member_ids}},
                {'created_by': {'$in': member_ids}},
            ],
        }))

    invitation_contacts = []
    if (user.get('email') or '').strip():
        invitation_contacts.append({'email': user['email'].strip().lower()})
    if (user.get('phone') or '').strip():
        invitation_contacts.append({'phone': user['phone'].strip()})
    if invitation_contacts:
        invitation_ids = await db.invitations.distinct('trial_id', _accepted_by(user, invitation_contacts))
        ids.update(tid for tid in invitation_ids if tid)

    if org:
        organization = await db.organizations.find_one(
            {'name': org}, {'_id': 0, 'id': 1})
        if organization:
            if role not in ('pi', 'crc') or user.get('org_admin'):
                ids.update(await db.org_trial_access.distinct('trial_id', {
                    'org_id': organization['id'], 'granted': True,
                }))
    return {tid for tid in ids if tid}


async def _can_chat_with(user: dict, other: dict, own_trials: Optional[set] = None) -> bool:
    """Allow chat only inside an organization or an assigned trial relationship. ``own_trials``: ``_chat_trial_ids`` of
    ``user``, when many people are asked about at once."""
    if user['id'] == other['id'] or _account_closed(other):
        return False

    user_org = (user.get('organization') or '').strip().casefold()
    other_org = (other.get('organization') or '').strip().casefold()
    # A patient carries the hospital's name too, but talks only to their own study team, never to other patients.
    if user.get('role') == 'patient':
        return await _patient_chat_assignment(user['id'], other['id'])
    if other.get('role') == 'patient':
        return await _patient_chat_assignment(other['id'], user['id'])
    if user_org and user_org == other_org:
        return True

    own_trials = await _chat_trial_ids(user) if own_trials is None else own_trials
    return bool(own_trials) and bool(own_trials & await _chat_trial_ids(other))


def _cleared_at(conv: dict, uid: str):
    return (conv.get('cleared_at') or {}).get(uid)


def _visible_messages_filter(cid: str, conv: dict, uid: str) -> dict:
    """Message query filter honoring this caller's per-user 'clear messages'
    boundary — messages sent before their last clear stay hidden for them
    only; everyone else's history is untouched."""
    flt: dict = {'conversation_id': cid}
    cleared = _cleared_at(conv, uid)
    if cleared:
        flt['created_at'] = {'$gt': cleared}
    return flt


async def _create_chat_message(cid: str, content: str, sender_id: str,
                               conv: Optional[dict] = None,
                               msg_type: str = 'text',
                               attachment: Optional[dict] = None,
                               client_id: Optional[str] = None) -> dict:
    conv = conv or await _require_conversation_member(cid, sender_id)
    clean_content = content.strip()
    if not clean_content and not attachment:
        raise HTTPException(422, 'Message content cannot be blank')
    if len(clean_content) > 5000:
        raise HTTPException(422, 'Messages can contain up to 5000 characters')
    message_id = str(uuid.uuid4())
    if client_id:
        message_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'mtb-chat/{cid}/{sender_id}/{client_id}'))
    created_at = now()
    msg = {
        'id': message_id, 'conversation_id': cid,
        'sender_id': sender_id, 'content': clean_content,
        'type': msg_type, 'attachment': attachment,
        'created_at': created_at, 'read_by': {sender_id: created_at},
    }
    if client_id:
        msg['_id'] = message_id
        msg['client_id'] = client_id
    fresh = True
    try:
        await db.messages.insert_one(msg)
    except DuplicateKeyError:
        if not client_id:
            raise
        stored = await db.messages.find_one({'_id': message_id}, {'_id': 0})
        if not stored or any(msg[key] != stored.get(key) for key in ('content', 'type', 'attachment')):
            raise HTTPException(409, 'This message retry key already belongs to a different message')
        msg = stored
        fresh = False
    if fresh:
        _spawn(push_chat_message(conv, msg))     # P13 / S16: a retry of the same message is not pushed again
    preview = clean_content or {
        'image': '📷 Photo', 'document': f"📄 {(attachment or {}).get('name', 'Document')}",
        'voice': '🎤 Voice message',
    }.get(msg_type, clean_content)
    await db.conversations.update_one(
        {'id': cid, '$or': [{'last_message_at': {'$exists': False}},
                           {'last_message_at': {'$lt': msg['created_at']}},
                           {'last_message_at': msg['created_at'], 'last_message_id': {'$lt': message_id}}]},
        {'$set': {'last_message': preview, 'last_message_at': msg['created_at'], 'last_message_id': message_id},
         '$max': {'updated_at': msg['created_at']}})
    return msg


def _chat_message_event(msg):
    return {**serialize(msg), 'type': 'message', 'message_type': msg.get('type', 'text')}


def _chat_before(before, date_field):
    try:
        stamp, row_id = before.split('|', 1)
        stamp = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if not stamp.tzinfo or not row_id or len(row_id) > 80:
            raise ValueError
    except ValueError:
        raise HTTPException(422, 'Invalid chat cursor')
    return {'$or': [{date_field: {'$lt': stamp}}, {date_field: stamp, 'id': {'$lt': row_id}}]}


async def _conversation_media_count(cid: str) -> int:
    return await db.messages.count_documents(
        {'conversation_id': cid, 'attachment': {'$ne': None}})


async def _hydrate_conversation_trial(conv: dict) -> dict:
    """Attach {protocol_id, title} for a conversation's linked trial, if any."""
    trial_id = conv.get('trial_id')
    if not trial_id:
        return {}
    trial = await db.trials.find_one(
        {'id': trial_id}, {'_id': 0, 'protocol_id': 1, 'title': 1})
    if not trial:
        return {}
    return {'protocol_id': trial.get('protocol_id'), 'trial_title': trial.get('title')}


CHAT_PARTICIPANT_FIELDS = {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1,
                           'organization': 1, 'avatar_initials': 1, 'is_online': 1, 'last_seen': 1}


@api.get('/conversations')
async def list_conversations(user=Depends(current_user),
                             limit: int = Query(200, ge=1, le=200),
                             before: Optional[str] = Query(None, max_length=140)):
    uid = user['id']
    query = {'participant_ids': uid, **(_chat_before(before, 'updated_at') if before else {})}
    convs = await db.conversations.find(query, {'_id': 0, 'invite_token': 0}).sort(
        [('updated_at', -1), ('id', -1)]).to_list(limit)
    ids = list({pid for conv in convs for pid in conv['participant_ids']})
    users = {row['id']: row async for row in db.users.find({'id': {'$in': ids}}, CHAT_PARTICIPANT_FIELDS)}
    queries = asyncio.Semaphore(8)
    # enrich with other participant info + unread count + caller pin/mute flags
    async def enrich(c):
        visible = _visible_messages_filter(c['id'], c, uid)
        # last-message attribution for the inbox preview line: who sent it,
        # and whether every other member has read it (drives the ✓✓ tick).
        async with queries:
            unread = await db.messages.count_documents({
                **visible, 'sender_id': {'$ne': uid}, f'read_by.{uid}': {'$exists': False},
            })
            last = await db.messages.find_one(
                visible, {'_id': 0, 'id': 1, 'sender_id': 1, 'read_by': 1},
                sort=[('created_at', -1), ('id', -1)])
        last_sender_id = (last or {}).get('sender_id')
        last_recipients = [pid for pid in c.get('participant_ids', []) if pid != last_sender_id]
        last_read = bool(last) and bool(last_recipients) and all(
            pid in ((last or {}).get('read_by') or {}) for pid in last_recipients)
        # other participant for 1-1
        other = None
        participants = None
        if not c.get('is_group'):
            other_id = next((p for p in c['participant_ids'] if p != user['id']), None)
            if other_id:
                other = users.get(other_id)
        else:
            participants = [users[pid] for pid in c['participant_ids'] if pid in users]
        return {
            **c, 'unread_count': unread, 'other_participant': other,
            'participants': participants,
            'last_message': c.get('last_message', '') if last else '',
            'last_message_id': (last or {}).get('id'),
            'last_sender_id': last_sender_id, 'last_read': last_read,
            'pinned': user['id'] in (c.get('pinned_by') or []),
            'muted': user['id'] in (c.get('muted_by') or []),
            'archived': user['id'] in (c.get('archived_by') or []),
            'is_admin': c.get('created_by') == user['id'],
        }
    return await asyncio.gather(*(enrich(conv) for conv in convs))


class ConversationFlagsIn(BaseModel):
    pinned: Optional[bool] = None
    muted: Optional[bool] = None
    archived: Optional[bool] = None


@api.post('/conversations/{cid}/flags')
async def set_conversation_flags(cid: str, body: ConversationFlagsIn,
                                 user=Depends(current_user)):
    """Per-user pin/mute/archive stored on the conversation (member-gated)."""
    await _require_conversation_member(cid, user['id'])
    if body.pinned is None and body.muted is None and body.archived is None:
        raise HTTPException(400, 'Provide pinned, muted and/or archived')
    for field, value in (('pinned_by', body.pinned), ('muted_by', body.muted), ('archived_by', body.archived)):
        if value is None:
            continue
        op = {'$addToSet' if value else '$pull': {field: user['id']}}
        await db.conversations.update_one({'id': cid}, op)
    fresh = await db.conversations.find_one({'id': cid}, {'_id': 0})
    return {'ok': True,
            'pinned': user['id'] in (fresh.get('pinned_by') or []),
            'muted': user['id'] in (fresh.get('muted_by') or []),
            'archived': user['id'] in (fresh.get('archived_by') or [])}

PATIENT_GROUP_TEAM = 'Only the PI and coordinator of these patients can be in a group with them.'
GROUPS_ARE_FOR_STAFF = 'Only the study team can make groups and add people. To ask something, write to your doctor or coordinator.'


async def _check_patient_group_team(staff: list, patients: list) -> None:
    """People in a group see its patients' names and messages, so its staff are only a PI or CRC who treats one of them
    and works at the hospital of every one (owner, 2026-12-25): no sponsor, CRO, administrator or other hospital."""
    staff = [u for u in staff if u.get('role') != 'patient' and not _account_closed(u)]
    if not staff or not patients:
        return
    records = [await db.patients.find({'$or': [
        {'user_id': u['id']}, *([{'user_id': None, 'email': u['email']}] if u.get('email') else [])]}, {'_id': 0}).to_list(50)
        for u in patients]
    for person in staff:
        key = f"{person.get('role')}_id"
        treats = key in ('pi_id', 'crc_id') and any(row.get(key) == person['id'] for rows in records for row in rows)
        if not treats or not all([any([await _same_hospital(person, row) for row in rows]) for rows in records]):
            raise HTTPException(403, PATIENT_GROUP_TEAM)


async def _check_patients_in_group(new: list, present: list, patients_ok: bool) -> int:
    """Owner, 2026-12-24: staff may put several patients in one group, but only patients of one trial, and only after
    confirming that they will see each other. Returns how many patients the group then has."""
    patients = [u for u in [*present, *new] if u.get('role') == 'patient']
    await _check_patient_group_team([*present, *new] if any(u.get('role') == 'patient' for u in new) else new, patients)
    if len(patients) < 2 or not any(u.get('role') == 'patient' for u in new):
        return len(patients)
    shared = None
    for u in patients:
        trials = set(await db.patients.distinct('trial_id', {'$or': [
            {'user_id': u['id']}, *([{'user_id': None, 'email': u['email']}] if u.get('email') else [])]}))
        shared = trials if shared is None else shared & trials
    if not {t for t in shared if t}:
        raise HTTPException(422, 'Patients in one group must all be in the same trial.')
    if not patients_ok:
        raise HTTPException(409, "Patients in this group will see each other's names and messages. Update the app to confirm this.")
    return len(patients)


@api.post('/conversations')
async def create_conversation(body: ConversationIn, user=Depends(current_user)):
    if body.is_group and user.get('role') == 'patient':
        raise HTTPException(403, GROUPS_ARE_FOR_STAFF)
    pids = sorted(set(body.participant_ids + [user['id']]))
    if len(pids) < 2:
        raise HTTPException(400, 'A conversation requires another participant')
    if not body.is_group and len(pids) != 2:
        raise HTTPException(400, 'A direct conversation must have exactly two participants')
    if len(pids) > 100:
        raise HTTPException(422, 'Group chats can have up to 100 members')
    participants = await db.users.find(
        {'id': {'$in': pids}},
        PUBLIC_USER
    ).to_list(len(pids))
    if len(participants) != len(pids):
        raise HTTPException(404, 'One or more participants were not found')
    for participant in participants:
        if participant['id'] != user['id'] and not await _can_chat_with(user, participant):
            raise HTTPException(
                403,
                'You may only message members of your organization or assigned clinical team')
    if not body.is_group:
        return serialize(await _direct_conversation(user['id'], next(p for p in pids if p != user['id'])))
    patients = await _check_patients_in_group([p for p in participants if p['id'] != user['id']], [user], body.patients_ok)
    cid = str(uuid.uuid4())
    # The chat shows its trial's number and title, so only a trial this person has can be named (a copied group
    # whose trial they left goes on without it).
    trial = await db.trials.find_one({'id': body.trial_id}, {'_id': 0}) if body.trial_id else None
    doc = {'id': cid, 'participant_ids': pids, 'title': body.title or '', 'is_group': body.is_group,
           'description': body.description or '',
           'trial_id': body.trial_id if trial and await _can_access_trial(user, trial) else None,
           'created_by': user['id'],
           'last_message': '', 'created_at': now(), 'updated_at': now()}
    await db.conversations.insert_one(doc)
    if patients > 1:
        await write_audit(user, 'conversation.patient_group', f'Made a group chat with {patients} patients', target_id=cid)
    return serialize(doc)


async def _direct_conversation(uid: str, other_id: str) -> dict:
    """The private chat of two people, made when they have none. Who may talk to whom is checked by the caller."""
    pids = sorted([uid, other_id])
    existing = await db.conversations.find_one({'participant_ids': pids, 'is_group': False}, {'_id': 0})
    if existing:
        return existing
    doc = {'_id': 'direct:' + ':'.join(pids), 'id': str(uuid.uuid4()), 'participant_ids': pids, 'title': '',
           'is_group': False, 'description': '', 'trial_id': None, 'created_by': uid,
           'last_message': '', 'created_at': now(), 'updated_at': now()}
    try:
        await db.conversations.insert_one(dict(doc))
    except DuplicateKeyError:
        return await db.conversations.find_one({'_id': doc['_id']}, {'_id': 0})
    doc.pop('_id')
    return doc


_LEFT_STUDY: Dict[tuple, bool] = {}     # worked out once a day for each saved patient record: the list, then the sending


async def _my_trial_patients(user: dict, trial_id: Optional[str] = None) -> dict:
    """{trial id: {'ids': accounts, 'no_app': n, 'left': n}} of this PI's or CRC's own patients. Someone who has not
    joined the app, or left the study and has no visit to come, does not get a message meant for the whole trial."""
    import brief_service
    key = {'pi': 'pi_id', 'crc': 'crc_id'}.get(user.get('role'))
    if not key:
        return {}
    rows = await db.patients.find({key: user['id'], 'trial_id': trial_id or {'$nin': [None, '']}}, {'_id': 0}).to_list(5000)
    accounts = await db.users.find(
        {'role': 'patient', 'status': {'$nin': NOT_WORKING}, '$or': [
            {'id': {'$in': [r['user_id'] for r in rows if r.get('user_id')]}},
            {'email': {'$in': [r['email'] for r in rows if r.get('email') and not r.get('user_id')]}}]},
        {'_id': 0, 'id': 1, 'email': 1}).to_list(5000)
    known, by_email = {a['id'] for a in accounts}, {a['email']: a['id'] for a in accounts if a.get('email')}
    day = local_day.today().isoformat()
    record = lambda r: (r['id'], r.get('brief_version'), r.get('brief_revision'), day)  # noqa: E731
    if len(_LEFT_STUDY) > 5000:
        _LEFT_STUDY.clear()
    unknown = [r for r in rows if r.get('brief') and record(r) not in _LEFT_STUDY]
    worked = await brief_routes.schedules_for(db, unknown, day)
    for r in unknown:
        result = (worked.get(r['id']) or (None, {}))[1]
        _LEFT_STUDY[record(r)] = bool(result.get('ended')) and not brief_service.summary(result).get('next_visit')
    out: dict = {}
    for r in rows:
        trial = out.setdefault(r['trial_id'], {'ids': [], 'no_app': 0, 'left': 0})
        account = r['user_id'] if r.get('user_id') in known else None if r.get('user_id') else by_email.get(r.get('email'))
        if (_recruitment_bucket(r.get('status')) in ('withdrawn', 'dropout', 'screen_fail')
                or _LEFT_STUDY.get(record(r))):
            trial['left'] += 1
        elif not account:
            trial['no_app'] += 1
        elif account not in trial['ids']:
            trial['ids'].append(account)
    # Invited and not joined: there is no patient record yet.
    async for row in db.invitations.find({'role': 'patient', 'status': 'pending', f'patient_data.{key}': user['id'],
                                          'trial_id': trial_id or {'$nin': [None, '']}}, {'_id': 0, 'trial_id': 1}):
        out.setdefault(row['trial_id'], {'ids': [], 'no_app': 0, 'left': 0})['no_app'] += 1
    return out


@api.get('/messaging/patient-trials')
async def list_patient_trials_to_message(user=Depends(current_user)):
    """The trials whose patients this PI or CRC can write to all at once, and how many of them it reaches."""
    mine = await _my_trial_patients(user)
    trials = await db.trials.find({'id': {'$in': list(mine)}},
                                  {'_id': 0, 'id': 1, 'protocol_id': 1, 'title': 1, 'condition': 1}).to_list(5000)
    return sorted(({'trial_id': t['id'], 'protocol_id': t.get('protocol_id') or '',
                    'name': t.get('condition') or t.get('title') or '', 'patients': len(mine[t['id']]['ids']),
                    'no_app': mine[t['id']]['no_app'], 'left': mine[t['id']]['left']} for t in trials),
                  key=lambda t: (not t['patients'], t['protocol_id'].lower()))


@api.post('/messaging/patients')
async def message_patients(body: MessagePatientsIn, user=Depends(current_user)):
    """One text to many patients. Each gets it in their private chat with the sender, so nobody sees who else got it
    and a reply reaches only the sender. The same ``client_id`` again never sends it twice."""
    if user.get('role') not in ('pi', 'crc'):
        raise HTTPException(403, 'Only the PI or coordinator of these patients can write to them')
    if bool(body.trial_id) == bool(body.patient_user_ids):
        raise HTTPException(422, 'Choose a trial or the patients')
    if not body.content.strip():
        raise HTTPException(422, 'Message content cannot be blank')
    if body.trial_id:
        ids = (await _my_trial_patients(user, body.trial_id)).get(body.trial_id, {}).get('ids') or []
        if not ids:
            raise HTTPException(404, 'No patient of this trial uses the app yet')
    else:
        ids = sorted(set(body.patient_user_ids))
        people = await db.users.find({'id': {'$in': ids}, 'role': 'patient'}, PUBLIC_USER).to_list(len(ids))
        if len(people) != len(ids) or not all([await _can_chat_with(user, p) for p in people]):
            raise HTTPException(403, 'You can write only to your own patients')
    lanes = asyncio.Semaphore(8)

    async def send(pid: str) -> bool:
        async with lanes:
            try:
                conv = await _direct_conversation(user['id'], pid)
                msg = await _create_chat_message(conv['id'], body.content, user['id'], conv, client_id=body.client_id)
                await manager.broadcast(conv['participant_ids'], _chat_message_event(msg))
                return True
            except HTTPException:
                raise
            except Exception:
                logging.exception('A message to many patients did not reach one of them')
                return False
    results = await asyncio.gather(*(send(pid) for pid in ids))
    sent = sum(results)
    trial = await db.trials.find_one({'id': body.trial_id}, {'_id': 0, 'protocol_id': 1}) if body.trial_id else None
    await write_audit(user, 'conversation.message_patients', f"Sent one message to {sent} patients"
                      + (f" of {trial['protocol_id']}" if trial and trial.get('protocol_id') else ''),
                      target_id=body.trial_id)
    return {'sent': sent, 'failed': len(ids) - sent}


async def _chat_candidates(user: dict, own_trials: set) -> dict:
    """Query: everyone `_can_chat_with` could allow for this person, from their patients, trials and organization."""
    uid, org = user['id'], (user.get('organization') or '').strip()
    if user.get('role') == 'patient':
        rows = await db.patients.find({'$or': [{'user_id': uid}, *([{'user_id': None, 'email': user['email']}]
                                                                   if user.get('email') else [])]},
                                      {'_id': 0, 'pi_id': 1, 'crc_id': 1}).to_list(50)
        return {'id': {'$in': list({row[key] for row in rows for key in ('pi_id', 'crc_id') if row.get(key)})}}
    own = await db.patients.find({'$or': [{'pi_id': uid}, {'crc_id': uid}]},
                                 {'_id': 0, 'user_id': 1, 'email': 1}).to_list(5000)
    trial_ids = list(own_trials)
    trials = await db.trials.find({'id': {'$in': trial_ids}}, {'_id': 0, 'created_by': 1, 'sponsor_name': 1}).to_list(5000)
    shared = await db.patients.find({'trial_id': {'$in': trial_ids}},
                                    {'_id': 0, 'pi_id': 1, 'crc_id': 1, 'created_by': 1}).to_list(5000)
    invited = await db.invitations.find({'trial_id': {'$in': trial_ids}, 'status': 'accepted'},
                                        {'_id': 0, 'email': 1, 'phone': 1}).to_list(5000)
    staff = {row[key] for row in [*trials, *shared] for key in ('pi_id', 'crc_id', 'created_by') if row.get(key)}
    # A sponsor, SMO or site joins through its organization: the trial's sponsor, the staff's hospital, or shared access.
    orgs = {org, *(row.get('sponsor_name') or '' for row in trials),
            *await db.users.distinct('organization', {'id': {'$in': list(staff)}}),
            *await db.organizations.distinct('name', {'id': {'$in': await db.org_trial_access.distinct(
                'org_id', {'trial_id': {'$in': trial_ids}, 'granted': True})}})}
    return {'$or': [
        {'id': {'$in': [*staff, *(row['user_id'] for row in own if row.get('user_id'))]}},
        {'role': 'patient', 'email': {'$in': [row['email'] for row in own if row.get('email') and not row.get('user_id')]}},
        {'role': {'$ne': 'patient'}, 'organization': {'$in': [name for name in orgs if (name or '').strip()]}},
        *([{'role': {'$ne': 'patient'}, 'organization': {'$regex': f'^\\s*{re.escape(org)}\\s*$', '$options': 'i'}}] if org else []),
        {'role': {'$ne': 'patient'}, 'email': {'$in': [row['email'].strip().lower() for row in invited if row.get('email')]}},
        {'role': {'$ne': 'patient'}, 'phone': {'$in': [row['phone'] for row in invited if row.get('phone')]}},
    ]}


@api.get('/messaging/recipients')
async def list_messaging_recipients(user=Depends(current_user)):
    """Only return people the caller may legally start a conversation with."""
    # Who it could be is asked first: looking at the first 500 accounts of the whole platform left out a patient's
    # own coordinator (2026-12-24). `_can_chat_with` still decides about each one.
    own_trials = await _chat_trial_ids(user) if user.get('role') != 'patient' else set()
    candidates = await db.users.find(
        {'$and': [{'id': {'$ne': user['id']}, 'status': {'$nin': NOT_WORKING}}, await _chat_candidates(user, own_trials)]},
        {**CHAT_PARTICIPANT_FIELDS, 'email': 1, 'phone': 1, 'org_admin': 1, 'org_suspended': 1},
    ).sort('full_name', 1).to_list(2000)
    return [
        {key: value for key, value in candidate.items() if key in CHAT_PARTICIPANT_FIELDS}
        for candidate in candidates
        if await _can_chat_with(user, candidate, own_trials)
    ]


@api.get('/messaging/unread-count')
async def messaging_unread_count(user=Depends(current_user)):
    """Total unread messages across every non-archived conversation the caller
    is a member of — powers the Messages tab badge."""
    uid = user['id']
    convs = db.conversations.find({'participant_ids': uid, 'archived_by': {'$ne': uid}},
                                 {'_id': 0, 'id': 1, f'cleared_at.{uid}': 1})
    total = 0
    visible = []
    unread = {'sender_id': {'$ne': uid}, f'read_by.{uid}': {'$exists': False}}
    async for c in convs:
        visible.append(_visible_messages_filter(c['id'], c, uid))
        if len(visible) == 100:
            total += await db.messages.count_documents({**unread, '$or': visible})
            visible.clear()
    if visible:
        total += await db.messages.count_documents({**unread, '$or': visible})
    return {'count': total}


@api.get('/conversations/{cid}')
async def get_conversation_detail(cid: str, user=Depends(current_user)):
    """Full dossier for the channel-info screen: roster with role/org/online/
    admin flag, description, linked trial, shared-media count, and this
    caller's notification/archive state."""
    conv = await _require_conversation_member(cid, user['id'])
    rows = await db.users.find(
        {'id': {'$in': conv.get('participant_ids', [])}},
        {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1,
         'organization': 1, 'avatar_initials': 1, 'is_online': 1},
    ).to_list(100)
    for row in rows:
        row['admin'] = row['id'] == conv.get('created_by')
    trial_info = await _hydrate_conversation_trial(conv)
    return {
        **conv, 'participants': rows,
        'media_count': await _conversation_media_count(cid),
        'pinned': user['id'] in (conv.get('pinned_by') or []),
        'muted': user['id'] in (conv.get('muted_by') or []),
        'archived': user['id'] in (conv.get('archived_by') or []),
        'is_admin': conv.get('created_by') == user['id'],
        **trial_info,
    }


@api.post('/conversations/{cid}/members')
async def add_conversation_members(cid: str, body: ConversationMembersIn,
                                   user=Depends(current_user)):
    """Add members to a group conversation (any staff member in it may)."""
    conv = await _require_conversation_member(cid, user['id'])
    if not conv.get('is_group'):
        raise HTTPException(400, 'Only group conversations have members to add')
    if user.get('role') == 'patient':
        raise HTTPException(403, GROUPS_ARE_FOR_STAFF)
    new_ids = [uid for uid in set(body.user_ids) if uid not in conv.get('participant_ids', [])]
    if not new_ids:
        return serialize(await db.conversations.find_one({'id': cid}, {'_id': 0}))
    candidates = await db.users.find(
        {'id': {'$in': new_ids}}, PUBLIC_USER
    ).to_list(len(new_ids))
    if len(candidates) != len(new_ids):
        raise HTTPException(404, 'One or more users were not found')
    for candidate in candidates:
        if not await _can_chat_with(user, candidate):
            raise HTTPException(403, f"You can't add {candidate.get('full_name', 'this user')} to this channel")
        if candidate['id'] in (conv.get('removed_ids') or []) and conv.get('created_by') != user['id']:
            raise HTTPException(403, f"Only the channel admin can add {candidate.get('full_name', 'this user')} again")
    present = await db.users.find({'id': {'$in': conv.get('participant_ids', [])}}, PUBLIC_USER).to_list(500)
    patients = await _check_patients_in_group(candidates, present, body.patients_ok)
    await db.conversations.update_one(
        {'id': cid}, {'$addToSet': {'participant_ids': {'$each': new_ids}}, '$set': {'updated_at': now()},
                      '$pull': {'removed_ids': {'$in': new_ids}}})
    fresh = await db.conversations.find_one({'id': cid}, {'_id': 0})
    await manager.broadcast(fresh['participant_ids'], {'type': 'conversations:changed', 'conversation_id': cid})
    await write_audit(user, 'conversation.add_members', f"Added {len(new_ids)} member(s) to {fresh.get('title') or cid}"
                      + (f' ({patients} patients in it)' if patients > 1 else ''), target_id=cid)
    return serialize(fresh)


@api.delete('/conversations/{cid}/members/{uid}')
async def remove_conversation_member(cid: str, uid: str, user=Depends(current_user)):
    """Remove a member (self-removal = Leave group; removing someone else
    requires being the channel admin/creator)."""
    conv = await _require_conversation_member(cid, user['id'])
    if not conv.get('is_group'):
        raise HTTPException(400, 'Only group conversations have members to remove')
    if uid != user['id'] and conv.get('created_by') != user['id']:
        raise HTTPException(403, 'Only the channel admin can remove other members')
    if uid not in conv.get('participant_ids', []):
        raise HTTPException(404, 'That person is not in this channel')
    change: dict = {'$pull': {'participant_ids': uid}, '$set': {'updated_at': now()}}
    if uid != user['id']:   # the old link stops working and a new one does not let this person back in
        change.update({'$addToSet': {'removed_ids': uid}, '$unset': {'invite_token': ''}})
    await db.conversations.update_one({'id': cid}, change)
    fresh = await db.conversations.find_one({'id': cid}, {'_id': 0})
    await manager.broadcast([*fresh.get('participant_ids', []), uid],
                            {'type': 'conversations:changed', 'conversation_id': cid})
    action = 'conversation.leave' if uid == user['id'] else 'conversation.remove_member'
    await write_audit(user, action, f"{'Left' if uid == user['id'] else 'Removed a member from'} {fresh.get('title') or cid}", target_id=cid)
    return {'ok': True}


@api.get('/conversations/{cid}/invite-link')
async def get_conversation_invite_link(cid: str, user=Depends(current_user)):
    """Generate (once) and return this group's invite code."""
    conv = await _require_conversation_member(cid, user['id'])
    if not conv.get('is_group'):
        raise HTTPException(400, 'Only group conversations have invite links')
    if user.get('role') == 'patient':
        raise HTTPException(403, GROUPS_ARE_FOR_STAFF)
    token = conv.get('invite_token')
    if not token:
        token = uuid.uuid4().hex[:10]
        await db.conversations.update_one({'id': cid}, {'$set': {'invite_token': token}})
    return {'token': token, 'link': _open_link('chat', 'conversations/join', token)}


@api.post('/conversations/join/{token}')
async def join_conversation_by_invite(token: str, user=Depends(current_user)):
    conv = await db.conversations.find_one({'invite_token': token, 'is_group': True}, {'_id': 0})
    if not conv:
        raise HTTPException(404, 'This invite link is invalid or has expired')
    if user['id'] not in conv.get('participant_ids', []):
        if user.get('role') == 'patient':    # a link can be passed on: only staff put a patient in a group
            raise HTTPException(403, GROUPS_ARE_FOR_STAFF)
        # The link can be passed on, so it opens only for people who may talk to someone in the group anyway.
        members = await db.users.find({'id': {'$in': conv.get('participant_ids', [])}}, PUBLIC_USER).to_list(500)
        if user['id'] in (conv.get('removed_ids') or []) or not any(
                [await _can_chat_with(user, member) for member in members]):
            raise HTTPException(403, 'You cannot join this group with a link. Ask its admin to add you.')
        patients = [m for m in members if m.get('role') == 'patient']
        await _check_patient_group_team([user], patients)
        await db.conversations.update_one(
            {'id': conv['id']}, {'$addToSet': {'participant_ids': user['id']}, '$set': {'updated_at': now()}})
        fresh = await db.conversations.find_one({'id': conv['id']}, {'_id': 0})
        await manager.broadcast(fresh.get('participant_ids', []),
                                {'type': 'conversations:changed', 'conversation_id': conv['id']})
        await write_audit(user, 'conversation.join_link', f"Joined {fresh.get('title') or 'a group chat'} with its link"
                          + (f" ({len(patients)} patient{'s' if len(patients) != 1 else ''} in it)" if patients else ''),
                          target_id=conv['id'])
        conv = fresh
    return serialize(conv)


@api.get('/conversations/{cid}/files')
async def list_conversation_files(cid: str, user=Depends(current_user)):
    """Shared files & media filmstrip — every attachment ever posted in this
    conversation, newest first."""
    await _require_conversation_member(cid, user['id'])
    rows = await db.messages.find(
        {'conversation_id': cid, 'attachment': {'$ne': None}},
        {'_id': 0, 'id': 1, 'sender_id': 1, 'created_at': 1, 'type': 1, 'attachment': 1},
    ).sort('created_at', -1).to_list(200)
    out = []
    for row in rows:
        att = row.get('attachment') or {}
        out.append({
            'message_id': row['id'], 'sender_id': row['sender_id'], 'created_at': row['created_at'],
            'type': row.get('type'), 'file_id': att.get('file_id'), 'name': att.get('name'),
            'size': att.get('size'), 'content_type': att.get('content_type'),
            'url': f"/api/files/{att.get('file_id')}" if att.get('file_id') else None,
        })
    return out


@api.post('/conversations/{cid}/clear')
async def clear_conversation_messages(cid: str, user=Depends(current_user)):
    """'Clear messages' — hides this caller's history up to now; everyone
    else's copy of the conversation is untouched."""
    await _require_conversation_member(cid, user['id'])
    at = now()
    await db.conversations.update_one({'id': cid}, {'$set': {f'cleared_at.{user["id"]}': at}})
    return {'ok': True, 'cleared_at': iso(at)}


@api.post('/conversations/{cid}/report')
async def report_conversation(cid: str, body: ConversationReportIn, user=Depends(current_user)):
    """Report group — files a support ticket platform admins can triage."""
    conv = await _require_conversation_member(cid, user['id'])
    n = now()
    ticket_id = f"#TKT-{n.strftime('%Y%m%d')}-{str(uuid.uuid4().int)[:4]}"
    doc = {
        'id': str(uuid.uuid4()), 'ticket_id': ticket_id, 'user_id': user['id'],
        'category': 'conversation_report',
        'subject': f"Reported: {conv.get('title') or 'Conversation'}",
        'description': (body.reason or '').strip() or 'No reason provided.',
        'status': 'Open', 'created_at': n, 'conversation_id': cid,
    }
    await db.support_tickets.insert_one(doc)
    _spawn(notify_admins_of_ticket(doc))
    await write_audit(user, 'conversation.report', f"Reported {conv.get('title') or cid}", target_id=cid)
    return {'ok': True, 'ticket_id': ticket_id}


@api.patch('/conversations/{cid}/settings')
async def update_conversation_settings(cid: str, body: ConversationSettingsIn, user=Depends(current_user)):
    """Channel-wide settings: auto-delete timer, and (group only) rename/
    description edits. Admin/creator only."""
    conv = await _require_conversation_member(cid, user['id'])
    if conv.get('created_by') != user['id']:
        raise HTTPException(403, 'Only the channel admin can change these settings')
    update: dict = {'auto_delete_days': body.auto_delete_days, 'updated_at': now()}
    if body.title is not None:
        if not conv.get('is_group'):
            raise HTTPException(400, 'Only group conversations can be renamed')
        update['title'] = body.title.strip()
    if body.description is not None:
        if not conv.get('is_group'):
            raise HTTPException(400, 'Only group conversations have a description')
        update['description'] = body.description.strip()
    await db.conversations.update_one({'id': cid}, {'$set': update})
    return {'ok': True, **update, 'updated_at': iso(update['updated_at'])}


@api.get('/conversations/{cid}/messages')
async def get_messages(cid: str, user=Depends(current_user),
                       limit: Optional[int] = Query(None, ge=1, le=100),
                       before: Optional[str] = Query(None, max_length=140)):
    conv = await _require_conversation_member(cid, user['id'])
    msgs = await db.messages.find(
        {**_visible_messages_filter(cid, conv, user['id']),
         **(_chat_before(before, 'created_at') if before else {})}, {'_id': 0}
    ).sort([('created_at', -1), ('id', -1)]).to_list(limit or 500)
    if limit is None and not before and msgs:
        await _mark_chat_read(conv, user['id'], msgs[0])
    return list(reversed(msgs))


@api.post('/conversations/{cid}/messages')
async def post_message(cid: str, body: ChatMessageIn,
                       user=Depends(current_user)):
    conv = await _require_conversation_member(cid, user['id'])
    attachment = body.attachment.model_dump() if body.attachment else None
    if (body.type == 'text') == bool(attachment):
        raise HTTPException(422, 'Media messages require a conversation attachment')
    if attachment:
        file = await db.files.find_one({'id': attachment['file_id'], 'owner_id': user['id'],
                                        'scope.type': 'conversation', 'scope.id': cid}, {'_id': 0})
        if not file:
            raise HTTPException(404, 'Conversation attachment not found')
        attachment.update({field: file[field] for field in ('name', 'size', 'content_type')})
    msg = await _create_chat_message(cid, body.content, user['id'], conv,
                                     msg_type=body.type, attachment=attachment, client_id=body.client_id)
    event = _chat_message_event(msg)
    await manager.broadcast(conv['participant_ids'], event)
    return event


@api.post('/conversations/{cid}/read')
async def mark_conversation_read(cid: str, user=Depends(current_user),
                                 through: Optional[str] = Query(None, max_length=80)):
    conv = await _require_conversation_member(cid, user['id'])
    boundary = None
    if through:
        boundary = await db.messages.find_one(
            {**_visible_messages_filter(cid, conv, user['id']), 'id': through},
            {'_id': 0, 'created_at': 1, 'id': 1})
        if not boundary:
            raise HTTPException(404, 'Message not found')
    return await _mark_chat_read(conv, user['id'], boundary)


async def _mark_chat_read(conv, uid, boundary=None):
    cid = conv['id']
    read_at = now()
    query = {**_visible_messages_filter(cid, conv, uid), 'sender_id': {'$ne': uid},
             f'read_by.{uid}': {'$exists': False}}
    if boundary:
        stamp = boundary['created_at']
        query['$or'] = [{'created_at': {'$lt': stamp}},
                        {'created_at': stamp, 'id': {'$lte': boundary['id']}}]
    result = await db.messages.update_many(query, {'$set': {f'read_by.{uid}': read_at}})
    if result.modified_count:
        await manager.broadcast(conv['participant_ids'], {
            'type': 'read', 'conversation_id': cid, 'user_id': uid, 'read_at': iso(read_at),
            'through': serialize(boundary) if boundary else None,
        })
    return {'ok': True, 'count': result.modified_count, 'read_at': iso(read_at)}

# ── Users (directory) ───────────────────────────────────────────────────────
@api.get('/users')
async def list_users(user=Depends(require_roles('admin'))):
    """Every account, patients included: platform admins only (2026-12-22; no app screen uses it)."""
    users = await db.users.find({}, PUBLIC_USER).to_list(500)
    return [u for u in users if u['id'] != user['id']]

TEAM_ROLES = ['pi', 'crc', 'sponsor', 'cro', 'smo', 'site']

# What the members screens show. The account document also holds birth dates, sign-in and password-recovery fields.
TEAM_MEMBER_FIELDS = ('id', 'full_name', 'email', 'phone', 'phone_verified', 'email_verified', 'role',
                      'organization', 'avatar_initials',
                      'avatar_file_id', 'is_online', 'status', 'org_admin')

def _team_member_view(member: dict) -> dict:
    return {
        **{field: member[field] for field in TEAM_MEMBER_FIELDS if field in member},
        'designation': member.get('designation') or (member.get('profile') or {}).get('designation') or '',
    }

def _can_manage_team_member(user: dict, member: dict) -> bool:
    return bool(
        user.get('org_admin')
        and user.get('id') != member.get('id')
        and (user.get('organization') or '').strip()
        and (user.get('organization') or '').strip()
            == (member.get('organization') or '').strip()
    )

@api.get('/team')
async def list_team(user=Depends(require_roles('pi', 'crc', 'sponsor', 'cro', 'smo', 'site'))):
    """Org- and trial-scoped clinical team for the caller — NOT the whole user
    directory. A member qualifies when they either share the caller's
    organization or collaborate on a trial the caller is connected to (its
    creator/sponsor, or the PI/CRC of any patient enrolled in it). Patients and
    unrelated accounts are never included."""
    org = (user.get('organization') or '').strip()

    # Trials the caller is connected to: ones they created / sponsor, plus ones
    # they staff as PI/CRC on a patient record.
    trial_ids: set = set()
    trial_or = [{'created_by': user['id']}] + ([trial_access.sponsored_by(org)] if org else [])
    async for t in db.trials.find({'$or': trial_or}, {'_id': 0, 'id': 1}):
        trial_ids.add(t['id'])
    async for p in db.patients.find(
            {'$or': [{'pi_id': user['id']}, {'crc_id': user['id']}]},
            {'_id': 0, 'trial_id': 1}):
        if p.get('trial_id'):
            trial_ids.add(p['trial_id'])

    # Collaborator user-ids on those trials.
    collaborator_ids: set = set()
    # A CRC invited by a PI belongs to that PI's team even before either
    # person is assigned to a patient.
    if user.get('role') == 'pi':
        async for member in db.users.find(
                {'supervising_pi_id': user['id']}, {'_id': 0, 'id': 1}):
            collaborator_ids.add(member['id'])
    elif user.get('supervising_pi_id'):
        collaborator_ids.add(user['supervising_pi_id'])
    if trial_ids:
        tid_list = list(trial_ids)
        async for t in db.trials.find({'id': {'$in': tid_list}}, {'_id': 0, 'created_by': 1}):
            if t.get('created_by'):
                collaborator_ids.add(t['created_by'])
        async for p in db.patients.find(await trial_access.patients_seen(db, user, tid_list),
                                        {'_id': 0, 'pi_id': 1, 'crc_id': 1}):
            for k in ('pi_id', 'crc_id'):
                if p.get(k):
                    collaborator_ids.add(p[k])

    ors = []
    if org:
        ors.append({'organization': org})
    if collaborator_ids:
        ors.append({'id': {'$in': list(collaborator_ids)}})
    if not ors:
        return []
    members = await db.users.find(
        {
            'role': {'$in': TEAM_ROLES},
            'status': {'$nin': NOT_WORKING},
            '$or': ors,
        },
        PUBLIC_USER
    ).to_list(500)
    # Supply the compact team directory with the trials each person is involved
    # in, so the mobile client can reveal them on demand without an extra call.
    member_ids = {member['id'] for member in members}
    member_trials: Dict[str, set] = {member_id: set() for member_id in member_ids}
    if member_ids:
        async for trial in db.trials.find(
            {}, {'_id': 0, 'id': 1, 'protocol_id': 1, 'title': 1, 'created_by': 1, 'sponsor_name': 1, 'sponsor_unconfirmed': 1}
        ):
            trial_id = trial.get('id')
            if not trial_id:
                continue
            creator_id = trial.get('created_by')
            if creator_id in member_trials:
                member_trials[creator_id].add(trial_id)
            sponsor_name = trial_access.sponsor_of(trial)
            if sponsor_name:
                for member in members:
                    if (member.get('organization') or '').strip() == sponsor_name:
                        member_trials[member['id']].add(trial_id)

        async for patient in db.patients.find(
            {'$or': [{'pi_id': {'$in': list(member_ids)}}, {'crc_id': {'$in': list(member_ids)}}]},
            {'_id': 0, 'trial_id': 1, 'pi_id': 1, 'crc_id': 1},
        ):
            for key in ('pi_id', 'crc_id'):
                member_id = patient.get(key)
                if member_id in member_trials and patient.get('trial_id'):
                    member_trials[member_id].add(patient['trial_id'])

    trial_labels: Dict[str, str] = {}
    assigned_trial_ids = {trial_id for trial_ids in member_trials.values() for trial_id in trial_ids}
    if assigned_trial_ids:
        async for trial in db.trials.find(
            {'id': {'$in': list(assigned_trial_ids)}}, {'_id': 0, 'id': 1, 'protocol_id': 1, 'title': 1}
        ):
            trial_labels[trial['id']] = trial.get('protocol_id') or trial.get('title') or 'Trial'
    return [
        {
            **_team_member_view(member),
            'capabilities': {
                'can_edit': _can_manage_team_member(user, member),
                'can_remove': _can_manage_team_member(user, member),
            },
            'trials': [
                {'id': trial_id, 'label': trial_labels.get(trial_id, 'Trial')}
                for trial_id in sorted(member_trials.get(member['id'], set()), key=lambda item: trial_labels.get(item, item))
            ],
        }
        for member in members if member['id'] != user['id']
    ]

# ── WebSocket chat ──────────────────────────────────────────────────────────
async def _manageable_team_member(user: dict, member_id: str) -> dict:
    member = await db.users.find_one(
        {'id': member_id, 'role': {'$in': TEAM_ROLES}},
        PUBLIC_USER,
    )
    if not member:
        raise HTTPException(404, 'Organization member not found')
    scoped = await list_team(user)
    if not any(row.get('id') == member_id for row in scoped):
        raise HTTPException(403, 'This organization member is outside your scope')
    if not _can_manage_team_member(user, member):
        raise HTTPException(403, 'Organization admin permission is required')
    return member

async def _ensure_pi_remains(member: dict, next_role: Optional[str] = None):
    if member.get('role') != 'pi' or next_role == 'pi':
        return
    remaining = await db.users.count_documents({
        'organization': member.get('organization'),
        'role': 'pi',
        'id': {'$ne': member['id']},
        'status': {'$nin': NOT_WORKING},
    })
    if remaining < 1:
        raise HTTPException(409, 'At least one active PI must remain in the organization')

def _same_phone(a: Optional[str], b: Optional[str]) -> bool:
    """Same number however it was typed (+91 90000 00001 = 9000000001)."""
    def key(value):
        try:
            return normalize_phone(value) or ''
        except HTTPException:   # an old or odd number: compare its digits
            return re.sub(r'\D', '', str(value))
    return key(a) == key(b)

@api.patch('/team/{member_id}')
async def patch_team_member(
    member_id: str,
    body: TeamMemberPatchIn,
    user=Depends(require_roles('pi', 'crc', 'sponsor', 'cro', 'smo', 'site')),
):
    member = await _manageable_team_member(user, member_id)
    values = {key: value for key, value in body.dict().items() if value is not None}
    if not values:
        raise HTTPException(400, 'No organization member changes supplied')
    if 'role' in values:
        values['role'] = values['role'].strip().lower()
        if values['role'] not in TEAM_ROLES:
            raise HTTPException(400, 'Unsupported team role')
        organization = await find_organization_by_name(member.get('organization'))
        kind = (organization or {}).get('type')
        if kind and values['role'] not in (ORG_TEAM_ROLES.get(kind, set()) | {kind, member.get('role')}):
            raise HTTPException(400, f'{values["role"].upper()} is not a role in this kind of organization')
        await _ensure_pi_remains(member, values['role'])
        has = await handover.counts(db, member) if values['role'] != member.get('role') else {}
        if any(has.values()):
            raise HTTPException(409, 'This person still looks after patients. Give the patients to a colleague first: '
                                     'Organization admin, Members, Move patients.')
    updates = {}
    for field in ('full_name', 'phone', 'role'):
        if field in values:
            updates[field] = values[field].strip()
    if 'phone' in updates:
        if _same_phone(updates['phone'], member.get('phone')):
            del updates['phone']   # unchanged: keep it as stored
        else:
            # Sign-in by phone looks up the +<code><number> form, so only that form is ever stored.
            # App versions before 2026-12-22 cut a saved +91 number to its first ten digits when it was edited.
            saved = str(member.get('phone') or '')
            if saved.startswith('+') and updates['phone'] == re.sub(r'\D', '', saved)[:10]:
                raise HTTPException(400, 'That number is cut off. Clear it and type the full number again.')
            phone = normalize_phone(updates['phone'])
            if not phone:
                raise HTTPException(400, 'Enter a phone number.')
            if await _contact_value_taken('phone', phone, member_id):
                raise HTTPException(409, 'That phone is already in use by another account.')
            updates['phone'] = phone
            updates['phone_verified'] = False   # nobody has entered an OTP for the new number yet
    if 'designation' in values:
        updates['profile.designation'] = values['designation'].strip()
    updates.update({
        'updated_at': now(),
        'updated_by': user['id'],
        'updated_by_name': user.get('full_name') or '',
    })
    await db.users.update_one({'id': member_id}, {'$set': updates})
    await db.notifications.insert_one({
        'id': str(uuid.uuid4()),
        'user_id': member_id,
        'title': 'Team profile updated',
        'body': f"{user.get('full_name') or 'Your organization admin'} updated your organization member profile.",
        'type': 'team',
        'read': False,
        'created_at': now(),
    })
    await write_audit(
        user,
        'team.member_update',
        f"Updated organization member {member.get('full_name') or member_id}",
        target_id=member_id,
        changes=values,
        before={key: member.get(key, (member.get('profile') or {}).get(key)) for key in values},
    )
    fresh = await db.users.find_one(
        {'id': member_id},
        PUBLIC_USER,
    )
    return serialize({
        **_team_member_view(fresh),
        'designation': (fresh.get('profile') or {}).get('designation') or '',
        'capabilities': {'can_edit': True, 'can_remove': True},
    })

@api.delete('/team/{member_id}')
async def remove_team_member(
    member_id: str,
    successor_id: Optional[str] = None,
    user=Depends(require_roles('pi', 'crc', 'sponsor', 'cro', 'smo', 'site')),
):
    member = await _manageable_team_member(user, member_id)
    await _ensure_pi_remains(member, None)
    given = await handover.move(db, member, successor_id, user, write_audit)
    removed_at = now()
    await db.notifications.insert_one({
        'id': str(uuid.uuid4()),
        'user_id': member_id,
        'title': 'Organization access removed',
        'body': f"{user.get('full_name') or 'Your organization admin'} removed your organization access.",
        'type': 'team',
        'read': False,
        'created_at': removed_at,
    })
    await db.users.update_one({'id': member_id}, {'$set': {
        'removed_from_team_at': removed_at, 'removed_from_team_by': user['id']}})
    await _close_membership(member_id, user)
    await write_audit(
        user,
        'team.member_remove',
        f"Removed organization member {member.get('full_name') or member_id}",
        target_id=member_id,
    )
    return {'removed': True, 'member_id': member_id, **given}


@api.get('/team/{member_id}/handover')
async def team_member_handover(member_id: str, user=Depends(require_roles('pi', 'crc', 'sponsor', 'cro', 'smo', 'site'))):
    """What this person looks after, and who can take it over when they leave."""
    member = await _manageable_team_member(user, member_id)
    return {'role': member.get('role'), **await handover.counts(db, member), 'colleagues': await handover.colleagues(db, member)}


manager = ChatRealtime()


@app.websocket('/api/ws')
async def ws_endpoint(websocket: WebSocket, token: Optional[str] = Query(None)):
    if not isinstance(token, str):
        auth = websocket.headers.get('authorization', '')
        token = auth[7:] if auth.lower().startswith('bearer ') else None
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[ALGO], options={'require': ['sub', 'exp']})
        if payload.get('kind') != 'access':
            raise jwt.InvalidTokenError()
        user_id = payload['sub']
        await current_user(token)
    except (jwt.PyJWTError, HTTPException):
        await websocket.close(code=1008)
        return

    await websocket.accept()
    queue = manager.connect(user_id)
    writer = asyncio.create_task(manager.write_socket(websocket, queue))
    check_at = min(payload['exp'], now().timestamp() + 60)
    last_typing = 0.0
    try:
        while True:
            clock = now().timestamp()
            if clock >= check_at:
                try:
                    await current_user(token)
                except HTTPException:
                    await websocket.close(code=4001)
                    return
                check_at = min(payload['exp'], clock + 60)
            try:
                raw = await asyncio.wait_for(websocket.receive_text(), max(0.1, check_at - clock))
            except asyncio.TimeoutError:
                continue
            if len(raw) > 24000:
                await websocket.close(code=1009)
                return
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            event = data.get('type')
            if event == 'ping':
                if not queue.full():
                    queue.put_nowait('{"type":"pong"}')
                continue
            cid = data.get('conversation_id')
            if event not in ('message', 'typing', 'read') or not isinstance(cid, str) or len(cid) > 80:
                continue
            if event == 'typing':
                if clock - last_typing < 1.5:
                    continue
                last_typing = clock
            conv = await db.conversations.find_one({'id': cid, 'participant_ids': user_id}, {'_id': 0})
            if not conv:
                continue
            if event == 'message':
                content = data.get('content')
                if not isinstance(content, str):
                    continue
                try:
                    msg = await _create_chat_message(cid, content, user_id, conv)
                except HTTPException:
                    continue
                await manager.broadcast(conv['participant_ids'], _chat_message_event(msg))
            elif event == 'typing':
                await manager.broadcast(
                    (pid for pid in conv['participant_ids'] if pid != user_id),
                    {'type': 'typing', 'conversation_id': cid, 'user_id': user_id})
            else:
                await _mark_chat_read(conv, user_id)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        manager.disconnect(user_id, queue)
        writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)

# ── Seed demo data ──────────────────────────────────────────────────────────
# Every seeded document is keyed on a stable natural key (email, protocol_id,
# (trial_id, visit_number), (medication_id, date, time), …) and upserted, so
# POST /api/seed can run any number of times without duplicating rows and
# without wiping non-seed user data.
SEED_PASSWORD = 'Password1!'

async def _seed_upsert(coll, key: Dict, insert: Optional[Dict] = None,
                       update: Optional[Dict] = None) -> Dict:
    """Upsert one seed doc keyed on `key`. `insert` fields apply only on first
    creation ($setOnInsert — existing rows are never overwritten); `update`
    fields are refreshed on every run ($set). Returns the stored document."""
    ops: Dict = {'$setOnInsert': {'id': str(uuid.uuid4()), **(insert or {})}}
    if update:
        ops['$set'] = update
    return await coll.find_one_and_update(
        key, ops, upsert=True, return_document=ReturnDocument.AFTER,
        projection={'_id': 0})

@api.post('/seed')
async def seed_demo():
    """Idempotent demo seed (rich data for every role):

    - one account per role incl. `admin` (password Password1!), org_admin
      flags on the sponsor/site accounts
    - 4 organizations, 3 trials with visit templates
    - 8 patients across the trials, visit instances curated into a mix of
      completed / upcoming / missed plus one overdue and visits due today
      (so GET /api/tasks has items for pi@mtb.app / crc@mtb.app)
    - medications + 14 days of dose logs → ~93% adherence for patient@mtb.app
    - notifications of each kind, support tickets in each status, invitations
      in all four lifecycle statuses, sample audit rows
    - admin-module fixtures: master-data submissions, terms versions, system
      alerts, broadcast messages
    """
    if ON_RENDER:
        raise HTTPException(404, 'Not found')
    n = now()
    today = n.date()
    start_today = n.replace(hour=0, minute=0, second=0, microsecond=0)
    pw = pwd_ctx.hash(SEED_PASSWORD)     # one hash — all demo users share the password
    demo_security_answer = pwd_ctx.hash('delhi')

    # 1) Organizations — one per org type.
    for org_name, otype in [('Pfizer Global', 'sponsor'), ('IQVIA India', 'cro'),
                            ('MedPoint SMO Services', 'smo'), ('AIIMS Delhi', 'site')]:
        await _seed_upsert(db.organizations, {'name': org_name}, insert={
            'type': otype, 'address': 'Sector 12, New Delhi',
            'contact': '+91 11 2658 0000',
            'email': f"contact@{org_name.split()[0].lower()}.example",
            'website': '', 'status': 'active', 'created_at': n, 'seed': True})

    # 2) Users — one per role. org_admin marks the org-console owners.
    demo_users = [
        ('admin@mtb.app',   'admin',   'Meera Nair',        'MTB Health Technologies', {}),
        ('sponsor@mtb.app', 'sponsor', 'Sarah Chen',        'Pfizer Global',           {'org_admin': True}),
        ('cro@mtb.app',     'cro',     'David Okafor',      'IQVIA India',             {}),
        ('smo@mtb.app',     'smo',     'Kavita Rao',        'MedPoint SMO Services',   {}),
        ('site@mtb.app',    'site',    'Vikram Malhotra',   'AIIMS Delhi',             {'org_admin': True}),
        ('pi@mtb.app',      'pi',      'Dr. Rajesh Sharma', 'AIIMS Delhi',             {}),
        ('crc@mtb.app',     'crc',     'Anita Verma',       'AIIMS Delhi',             {}),
        ('patient@mtb.app', 'patient', 'Priya Kumar',       '',                        {}),
    ]
    users: Dict[str, dict] = {}
    for email, role, name, org, extra in demo_users:
        users[role] = await _seed_upsert(db.users, {'email': email}, insert={
            'role': role, 'full_name': name, 'organization': org,
            'phone': '+91 98765 43210', 'hashed_password': pw,
            'avatar_initials': ''.join(w[0].upper() for w in name.replace('Dr. ', '').split()[:2]) or 'U',
            'security_question': 'What is the name of the place you are born?',
            'security_answer_hash': demo_security_answer,
            'created_at': n, 'is_online': False,
        }, update=extra or None)

    # 3) Trials + their visit templates (keyed on trial_id + visit_number).
    #    Every seeded template carries the same "before you come in" checklist
    #    (refreshed via $set so existing seeded rows pick it up on re-seed).
    DEFAULT_VISIT_CHECKLIST = [
        'Fast for 8 hours before your visit',
        'Bring your patient ID card',
        'Wear comfortable clothing',
        'Take your regular medications unless told otherwise',
    ]
    trials_spec = [
        ('Protocol-001', 'A Phase II Trial of MTB-Diab-Rx in Type-2 Diabetes',
         'Phase II', 'Type-2 Diabetes',
         'A randomized, double-blind study of MTB-Diab-Rx vs placebo.',
         [(1, 'Screening', 0, ['Informed consent', 'Medical history', 'Vitals', 'Blood draw']),
          (2, 'Baseline', 7, ['Physical exam', 'ECG', 'Blood draw', 'Study drug dispense']),
          (3, 'Week 2', 14, ['Vitals', 'Adverse-event review']),
          (4, 'Week 4', 28, ['Vitals', 'Blood draw', 'Adverse-event review']),
          (5, 'Week 8', 56, ['Vitals', 'Blood draw', 'Drug accountability']),
          (6, 'Week 12', 84, ['Vitals', 'Blood draw', 'Drug accountability']),
          (7, 'Week 16 · Follow-Up', 112, ['Vitals', 'Blood draw', 'Adherence review']),
          (8, 'Week 20', 140, ['Vitals', 'Blood draw']),
          (9, 'Week 24', 168, ['Vitals', 'Blood draw', 'ECG']),
          (10, 'End of Study', 196, ['Final exam', 'Drug return', 'Final assessment'])]),
        ('Protocol-002', 'A Phase III Study of MTB-HTN-24 in Resistant Hypertension',
         'Phase III', 'Hypertension',
         'A multicentre, open-label study of MTB-HTN-24 in resistant hypertension.',
         [(1, 'Screening', 0, ['Informed consent', 'Vitals', 'ABPM setup']),
          (2, 'Baseline', 7, ['Physical exam', 'Blood draw', 'Study drug dispense']),
          (3, 'Week 4', 28, ['Vitals', 'Adverse-event review']),
          (4, 'Week 8', 56, ['Vitals', 'Blood draw']),
          (5, 'Week 12', 84, ['Vitals', 'Drug accountability']),
          (6, 'End of Study', 112, ['Final exam', 'Drug return'])]),
        ('Protocol-003', 'A Phase I Dose-Escalation Study of MTB-Onc-7',
         'Phase I', 'Solid Tumours',
         'First-in-human dose-escalation and safety study of MTB-Onc-7.',
         [(1, 'Screening', 0, ['Informed consent', 'Tumour imaging', 'Blood draw']),
          (2, 'Cycle 1 Day 1', 3, ['Dosing', 'PK sampling', 'Vitals']),
          (3, 'Cycle 1 Day 8', 10, ['PK sampling', 'Adverse-event review']),
          (4, 'Cycle 2 Day 1', 24, ['Dosing', 'Vitals', 'Blood draw']),
          (5, 'End of Cycle 2', 45, ['Tumour imaging', 'Final assessment'])]),
    ]
    trial_ids: Dict[str, str] = {}
    for protocol, title, phase, condition, desc, visits in trials_spec:
        t = await _seed_upsert(db.trials, {'protocol_id': protocol}, insert={
            'title': title, 'phase': phase, 'condition': condition,
            'description': desc, 'sponsor_name': 'Pfizer Global',
            'created_by': users['sponsor']['id'], 'created_at': n, 'status': 'active'})
        trial_ids[protocol] = t['id']
        for num, vname, off, acts in visits:
            await _seed_upsert(db.visits, {'trial_id': t['id'], 'visit_number': num}, insert={
                'name': vname, 'day_offset': off, 'window_days': 3,
                'activities': acts, 'created_at': n},
                update={'checklist': DEFAULT_VISIT_CHECKLIST})

    # 4) Patients — 8 across the 3 trials. pi/crc ids are re-pointed on every
    #    run so scoping and the tasks queue always resolve to the demo staff.
    staff = {'pi_id': users['pi']['id'], 'crc_id': users['crc']['id']}
    patients_spec = [
        ('Priya Kumar',   'patient@mtb.app',       'Protocol-001', 70, users['patient']['id']),
        ('Ravi Patel',    'ravi.patel@mtb.app',    'Protocol-001', 40, None),
        ('Sunita Iyer',   'sunita.iyer@mtb.app',   'Protocol-001', 40, None),
        ('Arjun Singh',   'arjun.singh@mtb.app',   'Protocol-001', 40, None),
        ('Meera Joshi',   'meera.joshi@mtb.app',   'Protocol-001', 40, None),
        ('Karan Mehta',   'karan.mehta@mtb.app',   'Protocol-002', 30, None),
        ('Fatima Sheikh', 'fatima.sheikh@mtb.app', 'Protocol-002', 10, None),
        ('Rohan Das',     'rohan.das@mtb.app',     'Protocol-003', 3,  None),
    ]
    pids: Dict[str, str] = {}
    for fname, email, protocol, days_ago, linked_user_id in patients_spec:
        p = await _seed_upsert(db.patients, {'email': email}, insert={
            'full_name': fname, 'phone': '+91 98765 00000',
            'trial_id': trial_ids[protocol],
            'enrolled_date': (n - timedelta(days=days_ago)).date().isoformat(),
            'completed_visit_ids': [],
            'avatar_initials': ''.join(w[0].upper() for w in fname.split()[:2]),
            'created_at': n,
        }, update={**staff, 'user_id': linked_user_id})
        pids[email] = p['id']
        await materialize_visit_instances(p)   # no-op if already materialized

    # 5) Curate visit instances into the demo status mix. Deterministic $set
    #    updates keyed on (patient_id, seq) — reruns re-align, never duplicate.
    def _sched(days_from_today: int) -> Dict:
        sd = start_today + timedelta(days=days_from_today, hours=10)
        return {'status': 'upcoming', 'scheduled_date': sd,
                'window_start': sd - timedelta(days=3),
                'window_end': sd + timedelta(days=3)}

    async def _curate(email: str, updates: Dict[int, Dict]):
        await db.visit_instances.bulk_write([
            UpdateOne({'patient_id': pids[email], 'seq': seq}, {'$set': fields})
            for seq, fields in updates.items()])

    done = {'status': 'completed'}
    await _curate('patient@mtb.app', {1: done, 2: done, 3: done,
                                      4: _sched(-2),    # overdue → tasks queue
                                      5: _sched(0)})    # due today
    await _curate('ravi.patel@mtb.app', {1: done, 2: done, 3: done, 4: done})
    await _curate('karan.mehta@mtb.app', {1: done, 2: done})
    await _curate('rohan.das@mtb.app', {1: done, 2: _sched(0)})
    # (sunita/arjun/meera/fatima keep their materialized missed/upcoming mix)

    # 6) Medications + 14 days of dose logs for patient@mtb.app.
    #    3 slots/day × 14 days = 42 expected; 3 non-taken → 39/42 ≈ 93%.
    #    The misses sit 10–11 days back so streak_days stays ≥ 10. start_date
    #    is re-pinned to today-13 on every run to keep the window aligned.
    priya = pids['patient@mtb.app']
    med_start = (today - timedelta(days=13)).isoformat()
    med_common = {'route': 'oral', 'end_date': None, 'active': True,
                  'created_by': users['crc']['id'], 'created_at': n}
    med1 = await _seed_upsert(db.medications, {'patient_id': priya, 'name': 'MTB-Diab-Rx'},
                              insert={'trial_id': trial_ids['Protocol-001'], 'dosage': '500 mg',
                                      'schedule': [{'time': '08:00', 'label': 'Morning'},
                                                   {'time': '20:00', 'label': 'Evening'}],
                                      **med_common},
                              update={'start_date': med_start})
    med2 = await _seed_upsert(db.medications, {'patient_id': priya, 'name': 'Metformin'},
                              insert={'trial_id': trial_ids['Protocol-001'], 'dosage': '850 mg',
                                      'schedule': [{'time': '08:00', 'label': 'Morning'}],
                                      **med_common},
                              update={'start_date': med_start})
    # Keep the demo adherence deterministic: stray meds added to the demo
    # patient outside the seed are deactivated (never deleted).
    await db.medications.update_many(
        {'patient_id': priya, 'name': {'$nin': ['MTB-Diab-Rx', 'Metformin']}, 'active': True},
        {'$set': {'active': False}})

    dose_ops = []
    def _dose(med, day_offset, slot, status_):
        dose_ops.append(UpdateOne(
            {'medication_id': med['id'],
             'date': (today - timedelta(days=day_offset)).isoformat(), 'time': slot},
            {'$set': {'status': status_, 'logged_at': n, 'seed': True},
             '$setOnInsert': {'id': str(uuid.uuid4()), 'patient_id': med['patient_id']}},
            upsert=True))
    # Re-running the seed on a later calendar day mints new dose rows (keyed on
    # today−k). Prune the demo patient's seed-marked rows that fell OUTSIDE the
    # current 14-day window so old dates can't accumulate and drift adherence.
    window_start = (today - timedelta(days=13)).isoformat()
    window_end = today.isoformat()
    await db.dose_logs.delete_many({
        'patient_id': priya, 'seed': True,
        '$or': [{'date': {'$lt': window_start}}, {'date': {'$gt': window_end}}],
    })
    for k in range(14):
        _dose(med1, k, '08:00', 'not_taken' if k == 11 else 'taken')
        _dose(med1, k, '20:00', 'skipped' if k == 10 else 'taken')
        _dose(med2, k, '08:00', 'skipped' if k == 11 else 'taken')
    # A second patient on medication so staff screens have variety.
    med3 = await _seed_upsert(db.medications, {'patient_id': pids['karan.mehta@mtb.app'], 'name': 'Amlodipine'},
                              insert={'trial_id': trial_ids['Protocol-002'], 'dosage': '5 mg',
                                      'schedule': [{'time': '09:00', 'label': 'Morning'}],
                                      **med_common},
                              update={'start_date': (today - timedelta(days=2)).isoformat()})
    for k in range(3):
        _dose(med3, k, '09:00', 'taken')
    await db.dose_logs.bulk_write(dose_ops)

    # 7) Notifications — one of each kind, spread across roles.
    for role, title, body_text, kind in [
        ('patient', 'Visit due today', 'Your Week 8 visit at AIIMS Delhi is scheduled today.', 'reminder'),
        ('patient', 'Message from Dr. Sharma', 'Please fast for 8 hours before your blood draw.', 'message'),
        ('patient', 'Lab results reviewed', 'Your Week 4 results have been reviewed by your care team.', 'result'),
        ('pi',      'Schedule review pending', 'Protocol-002 visit schedule is awaiting your review.', 'schedule'),
        ('crc',     'New patient enrolled', 'Rohan Das was enrolled in Protocol-003.', 'system'),
        ('sponsor', 'Schedule approved · Protocol-001', 'Dr. Rajesh Sharma approved the visit schedule.', 'schedule'),
        ('admin',   'OTP delivery failures', '3 OTP deliveries failed in the last 24 hours.', 'system'),
    ]:
        await _seed_upsert(db.notifications,
                           {'user_id': users[role]['id'], 'title': title, 'seed': True},
                           insert={'body': body_text, 'kind': kind, 'read': False,
                                   'created_at': n - timedelta(hours=2)})

    # 8) Support tickets — one per status (status refreshed each run).
    for role, cat, subject, ticket_status in [
        ('patient', 'Technical', 'App shows a blank screen after login', 'Open'),
        ('crc',     'Account',   'Unable to update phone number', 'In Progress'),
        ('pi',      'General',   'Question about visit-window rules', 'Resolved'),
    ]:
        await _seed_upsert(db.support_tickets,
                           {'user_id': users[role]['id'], 'subject': subject, 'seed': True},
                           insert={'ticket_id': f"#TKT-{n.strftime('%Y%m%d')}-{str(uuid.uuid4().int)[:4]}",
                                   'category': cat,
                                   'description': f'Seeded demo ticket ({ticket_status.lower()}).',
                                   'created_at': n - timedelta(days=1)},
                           update={'status': ticket_status})

    # 9) Invitations — one per lifecycle status. The pending one has its
    #    expiry pushed forward on every run so it stays genuinely pending.
    async def _seed_invite(email, role, inv_status, extra=None, refresh=None):
        await _seed_upsert(db.invitations, {'email': email}, insert={
            'token': uuid.uuid4().hex, 'phone': '', 'full_name': '',
            'role': role, 'trial_id': None, 'invited_by': users['pi']['id'],
            'org': 'AIIMS Delhi', 'site': 'AIIMS Delhi', 'status': inv_status,
            'created_at': n, 'resend_count': 0, 'seed': True, **(extra or {})},
            update=refresh)

    await _seed_invite('invitee.pending@mtb.app', 'crc', 'pending',
                       refresh={'expires_at': n + timedelta(days=INVITE_TTL_DAYS)})
    await _seed_invite('invitee.accepted@mtb.app', 'patient', 'accepted',
                       {'expires_at': n + timedelta(days=INVITE_TTL_DAYS),
                        'accepted_at': n - timedelta(days=1)})
    await _seed_invite('invitee.expired@mtb.app', 'patient', 'pending',
                       {'expires_at': n - timedelta(days=1)})   # reads as expired
    await _seed_invite('invitee.cancelled@mtb.app', 'crc', 'cancelled',
                       {'expires_at': n + timedelta(days=INVITE_TTL_DAYS),
                        'cancelled_at': n - timedelta(days=2)})

    # 10) Sample audit rows across categories (write_audit shape).
    for role, action, detail, audit_status in [
        ('patient', 'login.success', 'Signed in from the mobile app', 'success'),
        ('patient', 'login.failed', 'Wrong password (2 attempts)', 'failure'),
        ('crc',     'visit.patch', 'Marked Baseline visit completed for Ravi Patel', 'success'),
        ('crc',     'patient.enroll', 'Enrolled Rohan Das in Protocol-003', 'success'),
        ('sponsor', 'trial.create', 'Created trial Protocol-002', 'success'),
        ('patient', 'account.update', 'Updated phone number', 'success'),
        (None,      'system.backup', 'Nightly database backup completed', 'success'),
    ]:
        actor = users.get(role) or {}
        await _seed_upsert(db.audit_logs,
                           {'action': action, 'detail': detail, 'seed': True},
                           insert={'user_id': actor.get('id'),
                                   'user_name': actor.get('full_name', ''),
                                   'role': actor.get('role', ''),
                                   'org': actor.get('organization', ''),
                                   'category': action.split('.', 1)[0],
                                   'ip': '103.27.9.44', 'device': 'iPhone 15 · MTB app',
                                   'status': audit_status,
                                   'created_at': n - timedelta(hours=6)})

    # 11) Admin-module fixtures. Field names follow the admin API audit
    #     (docs/superpowers/audits/2026-07-07-admin-api-audit.md §4/5/7/14);
    #     the admin backend task will formalize these collections later.
    # Master-data "Others: specify" submissions (§4)
    for field_type, value, md_status, action_by, reject in [
        ('designation', 'Clinical Research Fellow', 'pending', None, ''),
        ('department', 'Endocrinology Research Wing', 'approved', 'Meera Nair', ''),
        ('designation', 'Wellness Consultant', 'rejected', 'Meera Nair', 'Not a recognised clinical designation'),
    ]:
        await _seed_upsert(db.master_data_submissions,
                           {'fieldType': field_type, 'value': value},
                           insert={'submittedBy': users['crc']['full_name'], 'org': 'AIIMS Delhi',
                                   'dateSubmitted': n - timedelta(days=2), 'status': md_status,
                                   'actionBy': action_by, 'rejectReason': reject, 'seed': True})

    # Terms & privacy versions (§5) — v1.0 of each, active.
    for doc_type in ('ToS', 'Privacy'):
        await _seed_upsert(db.terms_versions, {'type': doc_type, 'version': '1.0'},
                           insert={'status': 'active', 'createdAt': n - timedelta(days=30),
                                   'activatedAt': n - timedelta(days=30), 'acceptedBy': 6,
                                   'content': f'{doc_type} v1.0 — demo content; rendered document at /api/legal.',
                                   'seed': True})

    # System alerts (§7)
    for alert_type, desc, affected, severity, alert_status in [
        ('OTP failure', 'SMS OTP delivery failed 3 times in a row', 'patient@mtb.app', 'high', 'open'),
        ('Invite failure', 'Invitation email bounced', 'invitee.pending@mtb.app', 'medium', 'open'),
        ('Session anomaly', 'Login from a new device and location', 'crc@mtb.app', 'low', 'resolved'),
    ]:
        await _seed_upsert(db.system_alerts, {'type': alert_type, 'description': desc},
                           insert={'affected': affected, 'severity': severity,
                                   'status': alert_status, 'timestamp': n - timedelta(hours=4),
                                   'seed': True})

    # Broadcast messages (§14)
    for msg_type, subject, body_text, target in [
        ('general', 'Welcome to My Trial Board', 'The MTB platform is now live for all study teams.', 'all'),
        ('compliance', 'Annual GCP refresher due', 'Please complete your GCP refresher training by month end.', 'role:pi'),
        ('urgent', 'Planned maintenance tonight', 'The platform will be read-only 02:00–03:00 IST.', 'all'),
    ]:
        await _seed_upsert(db.broadcast_messages, {'subject': subject},
                           insert={'type': msg_type, 'body': body_text, 'target': target,
                                   'allowReplies': msg_type != 'urgent', 'scheduleAt': None,
                                   'status': 'sent', 'sent_at': n - timedelta(days=1),
                                   'created_by': users['admin']['id'], 'seed': True})

    await db.meta.update_one({'key': 'seeded_v2'}, {'$set': {'at': n}}, upsert=True)
    return {'ok': True,
            'users': [{'email': e, 'role': r} for e, r, _n, _o, _x in demo_users],
            'password': SEED_PASSWORD}

# ── Visit mutations (mark complete / reschedule / flag) ────────────────────
class VisitPatch(BaseModel):
    status: Optional[Literal['completed', 'upcoming', 'missed', 'flagged']] = None
    scheduled_date: Optional[str] = None
    note: Optional[str] = None

@api.patch('/visits/{visit_id}')
async def patch_visit(visit_id: str, body: VisitPatch,
                      user=Depends(require_roles('pi', 'crc', 'sponsor', 'cro'))):
    visit = await db.visits.find_one({'id': visit_id}, {'_id': 0})
    if not visit:
        raise HTTPException(404, 'Visit not found')
    trial = await db.trials.find_one({'id': visit.get('trial_id')}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    upd = {k: v for k, v in body.dict().items() if v is not None}
    if not upd: raise HTTPException(400, 'Nothing to update')
    upd['updated_by'] = user['id']; upd['updated_at'] = now()
    await db.visits.update_one({'id': visit_id}, {'$set': upd})
    v = await db.visits.find_one({'id': visit_id}, {'_id': 0})
    await write_audit(user, 'visit.patch', f'Updated visit {visit_id}: {", ".join(sorted(set(upd) - {"updated_by", "updated_at"}))}',
                      target_id=visit_id, trial_id=trial['id'], changes=upd,
                      before={k: visit.get(k) for k in upd})
    return v

# ── Visit-instance mutations (per-patient — never touches the template) ─────
class VisitInstancePatch(BaseModel):
    status: Optional[Literal[
        'planned', 'due', 'completed', 'missed', 'cancelled', 'rescheduled',
        'manual_review', 'scheduled', 'upcoming', 'overdue', 'screen_pass',
        'screen_fail', 'withdrawn', 'dropout',
    ]] = None
    scheduled_date: Optional[str] = None
    visit_type: Optional[Literal['Hospital', 'Phone', 'Remote', 'Home']] = None
    note: Optional[str] = Field(default=None, max_length=2000)
    actual_visit_at: Optional[str] = None
    missed_reason: Optional[str] = Field(default=None, max_length=2000)
    cancelled_reason: Optional[str] = Field(default=None, max_length=2000)

class VisitInstanceTaskPatch(BaseModel):
    completed: bool

class VisitInstanceCommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)

@api.patch('/visit-instances/{instance_id}')
async def patch_visit_instance(instance_id: str, body: VisitInstancePatch,
                               user=Depends(require_roles('pi', 'crc'))):
    inst = await db.visit_instances.find_one({'id': instance_id}, {'_id': 0})
    if not inst:
        raise HTTPException(404, 'Visit instance not found')
    # Ownership: resolve the instance's patient and apply the patient-scoping
    # rule — a foreign instance is a 403, never a silent write.
    await _require_patient(user, inst.get('patient_id'))
    if any(value is not None for value in (
            body.status, body.scheduled_date, body.actual_visit_at, body.missed_reason, body.cancelled_reason)):
        # Notes and visit type are not schedule writes; status, dates and reasons are.
        await refuse_if_migrated(inst.get('patient_id'), route='/api/visit-instances/{instance_id}')
    upd: Dict = {}
    if body.status is not None:
        upd['status'] = body.status
        upd['operational_status'] = body.status
        if body.status == 'completed':
            upd['completed_by'] = user['id']
            upd['completed_by_name'] = user.get('full_name') or ''
            upd['completed_at'] = now()
            upd['actual_visit_at'] = upd['completed_at']
        elif inst.get('status') == 'completed':
            upd['completed_by'] = None
            upd['completed_by_name'] = None
            upd['completed_at'] = None
    if body.actual_visit_at is not None:
        try:
            actual = datetime.fromisoformat(body.actual_visit_at.replace('Z', '+00:00'))
        except ValueError:
            raise HTTPException(400, 'actual_visit_at must be an ISO 8601 date/datetime')
        upd['actual_visit_at'] = actual if actual.tzinfo else actual.replace(tzinfo=timezone.utc)
    if body.missed_reason is not None:
        upd['missed_reason'] = body.missed_reason.strip()
    if body.cancelled_reason is not None:
        upd['cancelled_reason'] = body.cancelled_reason.strip()
    if body.note is not None:
        upd['note'] = body.note
    if body.visit_type is not None:
        upd['visit_type'] = body.visit_type
    if body.scheduled_date is not None:
        try:
            sched = datetime.fromisoformat(body.scheduled_date)
        except ValueError:
            raise HTTPException(400, 'scheduled_date must be an ISO 8601 date/datetime')
        if sched.tzinfo is None:
            sched = sched.replace(tzinfo=timezone.utc)
        upd['scheduled_date'] = sched
        upd['window_start'], upd['window_end'] = _schedule_window(inst, sched)
        upd['rescheduled_from'] = inst.get('scheduled_date')
        upd['status'] = 'planned'
        upd['operational_status'] = 'planned'
    if not upd:
        raise HTTPException(400, 'Nothing to update')
    changed = sorted(upd)
    upd['updated_by'] = user['id']
    upd['updated_at'] = now()
    await db.visit_instances.update_one({'id': instance_id}, {'$set': upd})
    fresh = await db.visit_instances.find_one({'id': instance_id}, {'_id': 0})
    await write_audit(user, 'visit_instance.patch',
                      f"Updated visit instance {instance_id} ({inst.get('name', '')}): {', '.join(changed)}",
                      target_id=instance_id, patient_id=inst.get('patient_id'),
                      trial_id=inst.get('trial_id'),
                      changes={k: iso(v) for k, v in upd.items()},
                      before={k: iso(inst.get(k)) for k in upd})
    return await _ensure_visit_instance_workflow(fresh)


@api.patch('/visit-instances/{instance_id}/tasks/{task_id}')
async def patch_visit_instance_task(
    instance_id: str,
    task_id: str,
    body: VisitInstanceTaskPatch,
    user=Depends(require_roles('pi', 'crc')),
):
    """Complete/reopen one stable task on one patient's visit instance."""
    inst = await db.visit_instances.find_one({'id': instance_id}, {'_id': 0})
    if not inst:
        raise HTTPException(404, 'Visit instance not found')
    await _require_patient(user, inst.get('patient_id'))
    inst = await _ensure_visit_instance_workflow(inst)

    task_kind = None
    task_row = None
    updated_tasks = None
    for field in ('clinical_tasks', 'admin_tasks'):
        rows = [dict(row) for row in (inst.get(field) or [])]
        for index, row in enumerate(rows):
            if row.get('id') == task_id:
                task_kind = field
                task_row = row
                if bool(row.get('completed')) == body.completed:
                    return inst
                rows[index] = {
                    **row,
                    'completed': body.completed,
                    'completed_by': user['id'] if body.completed else None,
                    'completed_by_name': (user.get('full_name') or '') if body.completed else None,
                    'completed_at': now() if body.completed else None,
                }
                updated_tasks = rows
                break
        if task_row:
            break
    if not task_row or not task_kind or updated_tasks is None:
        raise HTTPException(404, 'Visit task not found')

    changed_at = now()
    await db.visit_instances.update_one(
        {'id': instance_id},
        {'$set': {
            task_kind: updated_tasks,
            'updated_by': user['id'],
            'updated_at': changed_at,
        }},
    )
    fresh = await db.visit_instances.find_one({'id': instance_id}, {'_id': 0})
    await write_audit(
        user,
        'visit_instance.task_complete' if body.completed else 'visit_instance.task_reopen',
        f"{'Completed' if body.completed else 'Reopened'} "
        f"{'clinical' if task_kind == 'clinical_tasks' else 'administrative'} "
        f"task {task_row.get('label', '')}",
        target_id=instance_id,
        task_id=task_id,
        patient_id=inst.get('patient_id'),
        trial_id=inst.get('trial_id'),
        changes={'completed': body.completed, 'task_kind': task_kind},
    )
    return await _ensure_visit_instance_workflow(fresh)


@api.post('/visit-instances/{instance_id}/comments')
async def add_visit_instance_comment(
    instance_id: str,
    body: VisitInstanceCommentIn,
    user=Depends(require_roles('pi', 'crc')),
):
    """Append an attributed, immutable clinical/admin visit comment."""
    inst = await db.visit_instances.find_one({'id': instance_id}, {'_id': 0})
    if not inst:
        raise HTTPException(404, 'Visit instance not found')
    await _require_patient(user, inst.get('patient_id'))
    inst = await _ensure_visit_instance_workflow(inst)
    text = body.text.strip()
    if not text:
        raise HTTPException(400, 'Comment cannot be blank')
    created_at = now()
    comment = {
        'id': str(uuid.uuid4()),
        'text': text,
        'created_by': user['id'],
        'created_by_name': user.get('full_name') or '',
        'created_at': created_at,
    }
    await db.visit_instances.update_one(
        {'id': instance_id},
        {
            '$push': {'comments': comment},
            '$set': {'updated_by': user['id'], 'updated_at': created_at},
        },
    )
    fresh = await db.visit_instances.find_one({'id': instance_id}, {'_id': 0})
    await write_audit(
        user,
        'visit_instance.comment_add',
        f"Added a comment to visit instance {instance_id} ({inst.get('name', '')})",
        target_id=instance_id,
        comment_id=comment['id'],
        patient_id=inst.get('patient_id'),
        trial_id=inst.get('trial_id'),
    )
    return await _ensure_visit_instance_workflow(fresh)

# ── Visit-schedule review (PI approves or flags a trial's schedule) ─────────
class ScheduleFlagIn(BaseModel):
    reason: str

async def _notify_trial_sponsors(trial, title, body_text):
    """Notify the trial's sponsor users: its creator (if sponsor/cro) plus every
    sponsor-role user in the trial's sponsor organization."""
    ids = set()
    creator = await db.users.find_one({'id': trial.get('created_by')}, {'_id': 0, 'id': 1, 'role': 1})
    if creator and creator.get('role') in ('sponsor', 'cro'):
        ids.add(creator['id'])
    sponsor_name = trial_access.sponsor_of(trial)
    if sponsor_name:
        others = await db.users.find({'role': 'sponsor', 'organization': sponsor_name},
                                     {'_id': 0, 'id': 1}).to_list(200)
        ids.update(u['id'] for u in others)
    for uid in ids:
        await db.notifications.insert_one({
            'id': str(uuid.uuid4()), 'user_id': uid, 'title': title, 'body': body_text,
            'kind': 'schedule', 'trial_id': trial['id'], 'read': False, 'created_at': now(),
        })
    return len(ids)

async def _review_schedule(trial_id: str, user: dict, new_status: str, reason: str = ''):
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    # Ownership: PI-only is enforced by the route; on top of that the PI must
    # belong to this trial (creator, same org, or a listed PI) — fail-closed.
    if not await _pi_owns_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    upd = {'schedule_status': new_status,
           'schedule_reviewed_by': user['id'], 'schedule_reviewed_at': now()}
    if new_status == 'flagged':
        upd['schedule_flag_reason'] = reason
    await db.trials.update_one({'id': trial_id}, {'$set': upd})
    label = trial.get('protocol_id') or trial.get('title') or trial_id
    if new_status == 'approved':
        title = f'Schedule approved · {label}'
        body_text = f"{user['full_name']} approved the visit schedule for {label}."
    else:
        title = f'Schedule flagged · {label}'
        body_text = f"{user['full_name']} flagged the visit schedule for {label}: {reason}"
    notified = await _notify_trial_sponsors(trial, title, body_text)
    await write_audit(user, f'schedule.{"approve" if new_status == "approved" else "flag"}',
                      f'Visit schedule for {label} {new_status}' + (f' — {reason}' if reason else ''),
                      target_id=trial_id, trial_id=trial_id, reason=reason, notified=notified)
    return {'ok': True, 'trial_id': trial_id, 'schedule_status': new_status, 'notified': notified}

@api.post('/schedules/{trial_id}/approve')
async def approve_schedule(trial_id: str, user=Depends(require_roles('pi'))):
    return await _review_schedule(trial_id, user, 'approved')

@api.post('/schedules/{trial_id}/flag')
async def flag_schedule(trial_id: str, body: ScheduleFlagIn, user=Depends(require_roles('pi'))):
    return await _review_schedule(trial_id, user, 'flagged', reason=body.reason)

async def _refresh_trial_schedule_status(trial_id: str):
    """Keep the legacy trial-level status useful without losing per-site state.

    A rejected site makes the aggregate flagged. The schedule becomes approved
    only after every assigned site review is approved; otherwise it is pending.
    """
    rows = await db.schedule_reviews.find(
        {'trial_id': trial_id}, {'_id': 0, 'status': 1}).to_list(1000)
    assigned = [row for row in rows if row.get('status') != 'pending_assignment']
    statuses = {row.get('status') for row in assigned}
    if 'rejected' in statuses:
        status = 'flagged'
    elif assigned and statuses == {'approved'}:
        status = 'approved'
    else:
        status = 'pending_review'
    await db.trials.update_one(
        {'id': trial_id},
        {'$set': {'schedule_status': status, 'schedule_status_updated_at': now()}})
    return status

# Doc 9 / Phase 4: the PI decision surface for a schedule now runs entirely
# through the canonical engine - `ScheduleReviewService.list_pending_review`,
# `.approve`/.reject` (backend/app/services/schedule_service.py), exposed at
# `/api/uctsm/schedule-versions/pending-review` and `.../review`. The former
# `GET/POST /schedule-reviews*` read/decide endpoints that powered
# `clinical/schedule-review.tsx` are removed - that screen now re-exports
# `ScheduleReviewInboxScreen`, backed by the canonical endpoints instead.
#
# `db.schedule_reviews` itself, and the `POST /shares` endpoint that writes to
# it (below), are intentionally left in place: `/shares` also carries the
# external/email-link distribution capability, which is unrelated to the PI
# in-app decision flow being replaced here.

# ── Tasks queue (pi/crc action items, computed on read) ─────────────────────
VISIT_QUEUE_TERMINAL_STATUSES = [
    'completed', 'missed', 'screen_fail', 'withdrawn', 'dropout',
]

@api.get('/tasks')
async def my_tasks(user=Depends(require_roles('pi', 'crc'))):
    """Action queue for site staff: overdue visits, visits due today, questions a
    protocol-brief schedule waits for, trials awaiting schedule review, and an
    unread-messages rollup. Computed from existing collections on every read —
    nothing is stored."""
    return await _build_tasks(user)


async def _build_tasks(user: dict, memo: Optional[dict] = None) -> list:
    """``GET /tasks``. Legacy patients' visits come from their visit_instances;
    protocol-brief patients' from their worked-out schedule (``brief_service.attention``,
    the same reading as the Needs Attention screen), marked ``source: 'brief'``.
    ``memo`` shares worked-out schedules with the caller (see brief_routes.schedules_for)."""
    q = {'pi_id': user['id']} if user['role'] == 'pi' else {'crc_id': user['id']}
    patients = await db.patients.find(q, {'_id': 0}).to_list(500)
    pmap = {p['id']: p for p in patients}
    tasks = []
    start_today = local_day.start_of_today()
    end_today = start_today + timedelta(days=1)

    if pmap:
        insts = await db.visit_instances.find({
            'patient_id': {'$in': list(pmap)},
            'status': {'$nin': VISIT_QUEUE_TERMINAL_STATUSES},
        }, {'_id': 0}).sort('scheduled_date', 1).to_list(1000)
        for raw_instance in insts:
            instance = await _ensure_visit_instance_workflow(raw_instance)
            scheduled = instance.get('scheduled_date')
            window_end = instance.get('window_end') or scheduled
            if not isinstance(scheduled, datetime) or not isinstance(window_end, datetime):
                continue
            if scheduled.tzinfo is None:
                scheduled = scheduled.replace(tzinfo=timezone.utc)
            if window_end.tzinfo is None:
                window_end = window_end.replace(tzinfo=timezone.utc)

            if window_end < start_today:
                deadline_state = 'overdue'
                task_type = 'overdue_visit'
                days_overdue = max(1, (start_today.date() - window_end.date()).days)
                due_label = f'{days_overdue} day{"s" if days_overdue != 1 else ""} overdue'
                priority = 'high'
            elif start_today <= window_end < end_today:
                deadline_state = 'window_closes_today'
                task_type = 'window_closes_today'
                days_overdue = 0
                due_label = 'Window closes today'
                priority = 'high'
            elif start_today <= scheduled < end_today:
                deadline_state = 'scheduled_today'
                task_type = 'visit_today'
                days_overdue = 0
                due_label = 'Today'
                priority = 'medium'
            else:
                continue

            patient = pmap.get(instance['patient_id'], {})
            subject_label = patient.get('subject_id') or \
                f"SUBJ-{(instance['patient_id'] or '')[-3:].upper()}"
            common = {
                'subtitle': subject_label,
                'due': iso(window_end if deadline_state != 'scheduled_today' else scheduled),
                'due_label': due_label,
                'deadline_state': deadline_state,
                'days_overdue': days_overdue,
                'patient_id': instance['patient_id'],
                'trial_id': instance.get('trial_id'),
                'visit_instance_id': instance['id'],
                'visit_name': instance.get('name', 'Visit'),
                'priority': priority,
            }

            # CRC users receive administrative actions only. Clinical checklist
            # items remain on Patient Record for the clinical team.
            pending_admin = [
                task for task in (instance.get('admin_tasks') or [])
                if isinstance(task, dict) and not task.get('completed')
            ] if user['role'] == 'crc' else []
            if pending_admin:
                for admin_task in pending_admin:
                    tasks.append({
                        **common,
                        'id': f"admin_task:{instance['id']}:{admin_task['id']}",
                        'type': 'admin_task',
                        'title': admin_task.get('label') or 'Administrative visit task',
                        'workflow_task_id': admin_task['id'],
                        'workflow_task_kind': 'admin_tasks',
                    })
            else:
                tasks.append({
                    **common,
                    'id': f"{task_type}:{instance['id']}",
                    'type': task_type,
                    'title': (
                        f"Overdue: {instance.get('name', 'Visit')}"
                        if deadline_state == 'overdue'
                        else f"Window closes today: {instance.get('name', 'Visit')}"
                        if deadline_state == 'window_closes_today'
                        else f"Today: {instance.get('name', 'Visit')}"
                    ),
                })

    tasks.extend(await _brief_tasks(patients, memo))

    if user['role'] == 'pi':
        pending_reviews = await db.schedule_reviews.find(
            {'reviewer_id': user['id'], 'status': 'pending'}, {'_id': 0}
        ).sort('created_at', 1).to_list(500)
        review_trial_ids = sorted({row['trial_id'] for row in pending_reviews})
        review_trials = await db.trials.find(
            {'id': {'$in': review_trial_ids}} if review_trial_ids else {'id': {'$in': []}},
            {'_id': 0}).to_list(500)
        review_trial_map = {trial['id']: trial for trial in review_trials}
        for review in pending_reviews:
            t = review_trial_map.get(review['trial_id'], {})
            tasks.append({
                'id': f"schedule_review:{review['id']}",
                'type': 'schedule_review',
                'title': f"Review visit schedule · {t.get('protocol_id') or t.get('title', '')}",
                'subtitle': review.get('site_name') or t.get('title', ''),
                'due': None,
                'trial_id': review['trial_id'],
                'schedule_review_id': review['id'],
                'priority': 'medium',
            })

    trial_ids = sorted({p['trial_id'] for p in patients if p.get('trial_id')})
    # A protocol-brief trial's schedule is its checked template: there is no
    # legacy schedule to sign off, so it never gets a review task.
    brief_trials = await brief_routes.brief_trial_ids(db, trial_ids)
    trial_ids = [tid for tid in trial_ids if tid not in brief_trials]
    if user['role'] == 'pi' and not pending_reviews and trial_ids:
        # Compatibility for older trials created before per-site submissions
        # existed. Newly shared schedules always use the assigned queue above.
        pending = await db.trials.find(
            {'id': {'$in': trial_ids}, 'schedule_status': {'$nin': ['approved', 'flagged']}},
            {'_id': 0}).to_list(200)
        for t in pending:
            tasks.append({
                'id': f"schedule_review:{t['id']}",
                'type': 'schedule_review',
                'title': f"Review visit schedule · {t.get('protocol_id') or t.get('title', '')}",
                'subtitle': t.get('title', ''),
                'due': None,
                'trial_id': t['id'],
                'priority': 'medium',
            })

    conv_ids = [c['id'] for c in await db.conversations.find(
        {'participant_ids': user['id']}, {'_id': 0, 'id': 1}).to_list(500)]
    unread = 0
    if conv_ids:
        unread = await db.messages.count_documents({
            'conversation_id': {'$in': conv_ids},
            'sender_id': {'$ne': user['id']},
            f'read_by.{user["id"]}': {'$exists': False},
        })
    if unread:
        tasks.append({
            'id': f"unread_messages:{user['id']}",
            'type': 'unread_messages',
            'title': f'{unread} unread message{"s" if unread != 1 else ""}',
            'subtitle': 'Open chat to reply',
            'due': None,
            'count': unread,
            'priority': 'low',
        })

    rank = {'high': 0, 'medium': 1, 'low': 2}
    tasks.sort(key=lambda t: (rank.get(t['priority'], 3), t['due'] or '~'))
    return tasks

async def _brief_tasks(patients: list, memo: Optional[dict] = None) -> list:
    """Task rows for the protocol-brief patients among ``patients``: overdue
    visits, visits due today (or whose window is open today) and questions the
    schedule waits for whose visit has come. Same row shape as the legacy rows,
    plus ``source: 'brief'`` and ``visit_key`` (``V3#2``); no ``visit_instance_id``,
    because a brief visit is recorded on the patient's brief record."""
    import brief_service as _bs
    brief_patients = [p for p in patients if p.get('brief') is not None]
    if not brief_patients:
        return []
    day = local_day.today().isoformat()
    worked = await brief_routes.schedules_for(db, brief_patients, day, memo)
    out = []
    for p in brief_patients:
        doc, result = worked.get(p['id'], (None, {}))
        if doc is None:
            continue
        found = _bs.attention(doc['brief'], result)
        subject = p.get('subject_id') or f"SUBJ-{(p['id'] or '')[-3:].upper()}"
        base = {'subtitle': subject, 'patient_id': p['id'], 'trial_id': p.get('trial_id'),
                'source': 'brief'}
        for kind in ('overdue', 'today'):
            for v in found[kind]:
                key = f"{v['visit']}#{v.get('n') or 1}"
                closes = str(v.get('latest') or v.get('date') or '')[:10]
                if kind == 'overdue':
                    late = max(1, (date.fromisoformat(day) - date.fromisoformat(closes)).days) if closes else 1
                    task_type, state, label, priority, due = (
                        'overdue_visit', 'overdue', f'{late} day{"s" if late != 1 else ""} overdue', 'high', closes)
                elif v.get('latest') and str(v['latest'])[:10] == day:
                    late, (task_type, state, label, priority, due) = 0, (
                        'window_closes_today', 'window_closes_today', 'Window closes today', 'high', closes)
                else:
                    late = 0
                    due = str(v.get('date') or day)[:10]
                    task_type, state, priority = 'visit_today', 'scheduled_today', 'medium'
                    label = 'Today' if due == day else 'Window open'
                title = {'overdue_visit': 'Overdue', 'window_closes_today': 'Window closes today'}.get(task_type, 'Today')
                out.append({**base, 'id': f"{task_type}:brief:{p['id']}:{key}", 'type': task_type,
                            'title': f"{title}: {v.get('name') or v['visit']}", 'due': due, 'due_label': label,
                            'deadline_state': state, 'days_overdue': late, 'visit_name': v.get('name') or v['visit'],
                            'visit_key': key, 'priority': priority})
        for d in found['decisions']:
            out.append({**base, 'id': f"brief_decision:{p['id']}:{d['input']}", 'type': 'brief_decision',
                        'title': f"Answer: {d['name']}",
                        'due': d.get('due'), 'due_label': (f"At {d['askedAt']}" if d.get('askedAt') else 'Waiting'),
                        'deadline_state': 'waiting', 'days_overdue': 0, 'input': d['input'],
                        'visit_name': d.get('askedAt') or '', 'priority': 'medium'})
    return out


# ── Team calendar (site-wide visit schedule for pi/crc) ─────────────────────
TEAM_CALENDAR_MAX_DAYS = 100

@api.get('/calendar/team')
async def team_calendar(from_: Optional[str] = Query(None, alias='from'),
                        to: Optional[str] = Query(None, alias='to'),
                        user=Depends(require_roles('pi', 'crc', 'smo', 'site'))):
    return await _team_calendar_rows(from_, to, user)


async def _team_calendar_rows(from_: Optional[str], to: Optional[str], user: dict,
                              memo: Optional[dict] = None) -> list:
    """Read-only site schedule: visit instances for the caller's OWN patients
    (pi_id / crc_id scoping — same rule as GET /patients) within a bounded
    date range, joined with privacy-safe patient identifiers (initials +
    subject label, never full names) and the trial's protocol / condition.

    ?from=&to= are inclusive YYYY-MM-DD bounds. Both omitted → the current
    UTC month; one omitted → a window extending from the other. The span is
    capped at 100 days so a single call can never sweep the whole collection.
    Read-only, so no audit row is written."""
    f = _parse_ymd(from_, 'from')
    t = _parse_ymd(to, 'to')
    if f is None and t is None:                    # default: current month
        f = local_day.today().replace(day=1)
        t = (f + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    elif f is None:                                # only `to` given → window back
        assert t is not None
        f = t - timedelta(days=TEAM_CALENDAR_MAX_DAYS - 1)
    elif t is None:                               # only `from` given → window forward
        t = f + timedelta(days=TEAM_CALENDAR_MAX_DAYS - 1)
    assert f is not None and t is not None        # both resolved above (type-narrowing)
    if t < f:
        raise HTTPException(400, 'to must be on or after from')
    if (t - f).days + 1 > TEAM_CALENDAR_MAX_DAYS:
        raise HTTPException(400, f'range cannot exceed {TEAM_CALENDAR_MAX_DAYS} days')

    if user['role'] in ('smo', 'site'):
        q = await trial_access.own_patients(db, user) if (user.get('organization') or '').strip() else {'id': None}
    else:
        q = {'pi_id' if user['role'] == 'pi' else 'crc_id': user['id']}
    patients = await db.patients.find(q, {'_id': 0}).to_list(None)
    if not patients:
        return []
    pmap = {p['id']: p for p in patients}

    start_dt = datetime(f.year, f.month, f.day, tzinfo=timezone.utc)
    end_dt = datetime(t.year, t.month, t.day, tzinfo=timezone.utc) + timedelta(days=1)
    brief_patients = [p for p in patients if p.get('brief') is not None]
    brief_ids = {p['id'] for p in brief_patients}
    insts = await db.visit_instances.find({
        'patient_id': {'$in': [pid for pid in pmap if pid not in brief_ids]},
        'scheduled_date': {'$gte': start_dt, '$lt': end_dt},
    }, {'_id': 0}).sort([('scheduled_date', 1), ('seq', 1)]).to_list(2000)

    brief_status = {'planned': 'upcoming', 'done': 'completed', 'missed': 'missed'}
    as_of = local_day.today().isoformat()
    first_day, last_day = f.isoformat(), t.isoformat()
    # Each calculation starts an isolated process; schedules_for bounds how many run at once.
    worked = await brief_routes.schedules_for(db, brief_patients, as_of, memo)
    for patient in brief_patients:
        if patient['id'] not in worked:
            continue
        _, schedule = worked[patient['id']]
        for visit in schedule.get('visits', []):
            day = visit.get('date') or ''
            status = brief_status.get(visit['status'])
            if not status or not first_day <= day <= last_day:
                continue
            if status == 'upcoming' and str(visit.get('latest') or day)[:10] < as_of:
                status = 'overdue'
            insts.append({
                'id': f"brief:{patient['id']}:{visit['visit']}:{visit['n']}",
                'patient_id': patient['id'],
                'name': visit['name'],
                'scheduled_date': day,
                'window_start': visit.get('earliest'),
                'window_end': visit.get('latest'),
                'status': status,
                'activities': visit.get('activities', []),
                'source': 'brief',
            })

    # Joins: one query per collection, not per row.
    staff_ids = sorted({staff_id for patient in patients
                         for staff_id in (patient.get('pi_id'), patient.get('crc_id')) if staff_id})
    staff_map = {u['id']: u async for u in db.users.find(
        {'id': {'$in': staff_ids}}, {'_id': 0, 'id': 1, 'full_name': 1, 'organization': 1})}
    trial_ids = sorted({p['trial_id'] for p in patients if p.get('trial_id')}
                       | {i['trial_id'] for i in insts if i.get('trial_id')})
    trial_map = {tr['id']: tr async for tr in db.trials.find(
        {'id': {'$in': trial_ids}}, {'_id': 0, 'id': 1, 'protocol_id': 1, 'condition': 1})}

    out = []
    for i in insts:
        p = pmap.get(i['patient_id'], {})
        tr = trial_map.get(i.get('trial_id') or p.get('trial_id'), {})
        assigned_pi = staff_map.get(p.get('pi_id'), {})
        assigned_crc = staff_map.get(p.get('crc_id'), {})
        initials = p.get('avatar_initials') \
            or ''.join(w[0].upper() for w in (p.get('full_name') or '').split()[:2]) or 'P'
        out.append({
            'id': i.get('id'),
            'patient_id': i['patient_id'],
            'trial_id': i.get('trial_id') or p.get('trial_id'),
            'name': i.get('name', ''),
            'seq': i.get('seq'),
            'visit_number': i.get('visit_number'),
            'scheduled_date': iso(i.get('scheduled_date')),
            'window_start': iso(i.get('window_start')),
            'window_end': iso(i.get('window_end')),
            'status': i.get('status'),
            **({'source': 'brief'} if i.get('source') == 'brief' else {}),
            'activities': i.get('activities', []),
            # privacy-safe patient identifiers — initials + the study ID
            'patient_initials': initials,
            'subject_label': p.get('subject_id') or f"SUBJ-{(i['patient_id'] or '')[-3:].upper()}",
            'protocol_id': tr.get('protocol_id', ''),
            'condition': tr.get('condition', ''),
            'pi_name': assigned_pi.get('full_name', ''),
            'crc_name': assigned_crc.get('full_name', ''),
            'site': assigned_pi.get('organization', ''),
        })
    return sorted(out, key=lambda visit: visit['scheduled_date'] or '')

# ── Reminders (patient medication reminders) ──────────────────────────────
async def _clinical_dashboard_payload(user: dict) -> dict:
    """Normalized, relationship-scoped dashboard for PI and CRC users."""
    role = user['role']
    key = 'pi_id' if role == 'pi' else 'crc_id'
    patients = await db.patients.find(
        {key: user['id']}, {'_id': 0}).to_list(500)
    patient_ids = [patient['id'] for patient in patients]
    trials = await list_trials(user)
    memo: dict = {}   # each brief patient's schedule is worked out once for both lists
    tasks = await _build_tasks(user, memo)

    today = local_day.today()
    upcoming = await _team_calendar_rows(
        today.isoformat(), (today + timedelta(days=6)).isoformat(), user, memo)
    today_visits = [
        visit for visit in upcoming
        if (visit.get('scheduled_date') or '')[:10] == today.isoformat()
        and visit.get('status') not in ('missed', 'screen_fail', 'withdrawn', 'dropout')
    ]
    start_today = datetime(
        today.year, today.month, today.day, tzinfo=timezone.utc)
    overdue_count = 0
    legacy_ids = [patient['id'] for patient in patients if patient.get('brief') is None]
    if legacy_ids:
        overdue_count = await db.visit_instances.count_documents({
            'patient_id': {'$in': legacy_ids},
            'window_end': {'$lt': start_today},
            'status': {'$nin': VISIT_QUEUE_TERMINAL_STATUSES},
        })
    # Protocol-brief patients: their overdue visits are already in the task list.
    overdue_count += sum(1 for task in tasks
                         if task.get('source') == 'brief' and task.get('type') == 'overdue_visit')
    completed_today = sum(
        1 for visit in today_visits if visit.get('status') == 'completed')
    pending_today = sum(
        1 for visit in today_visits
        if visit.get('status') not in VISIT_QUEUE_TERMINAL_STATUSES)

    sponsor_names = sorted({
        (trial.get('sponsor_name') or '').strip()
        for trial in trials if (trial.get('sponsor_name') or '').strip()
    })
    site_names = {
        name for trial in trials for name in (trial.get('site_names') or [])
        if name
    }
    own_org = (user.get('organization') or '').strip()
    if own_org:
        site_names.add(own_org)

    pi_ids = {patient.get('pi_id') for patient in patients
              if patient.get('pi_id')}
    crc_ids = {patient.get('crc_id') for patient in patients
               if patient.get('crc_id')}
    team_ids = pi_ids | crc_ids | {user['id']}
    team_rows = await db.users.find(
        {'id': {'$in': list(team_ids)}},
        {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1,
         'organization': 1, 'avatar_initials': 1},
    ).sort('full_name', 1).to_list(500)

    patient_counts: Dict[str, int] = {}
    for patient in patients:
        trial_id = patient.get('trial_id')
        if trial_id:
            patient_counts[trial_id] = patient_counts.get(trial_id, 0) + 1
    for trial in trials:
        trial['my_patient_count'] = patient_counts.get(trial['id'], 0)

    return serialize({
        'role': role,
        'generated_at': now(),
        'totals': {
            'trials': len(trials),
            'patients': len(patients),
            'sites': len(site_names),
            'sponsors': len(sponsor_names),
            'team': len(team_rows),
            'pis': sum(1 for member in team_rows
                       if member.get('role') == 'pi'),
            'crcs': sum(1 for member in team_rows
                        if member.get('role') == 'crc'),
        },
        'today': {
            'date': today.isoformat(),
            'total': len(today_visits),
            'completed': completed_today,
            'pending': pending_today,
            'overdue': overdue_count,
        },
        'trials': trials,
        'patients': patients,
        'tasks': tasks,
        'access_tasks': await trial_access.attention(db, user),
        'today_visits': today_visits,
        'upcoming_visits': upcoming,
        'team': team_rows,
        'sites': sorted(site_names),
        'sponsors': sponsor_names,
        'capabilities': {
            'can_add_patient': True,
            'can_create_trial': role == 'pi',
            'can_review_schedules': role == 'pi',
            'can_complete_visits': True,
            'can_invite_patients': True,
            'can_view_team_calendar': True,
            'can_manage_organization': bool(user.get('org_admin')),
        },
    })


@api.get('/pi/dashboard', dependencies=[Depends(require_roles('pi'))])
async def pi_dashboard(user=Depends(current_user)):
    return await _clinical_dashboard_payload(user)


@api.get('/crc/dashboard', dependencies=[Depends(require_roles('crc'))])
async def crc_dashboard(user=Depends(current_user)):
    return await _clinical_dashboard_payload(user)


class ReminderIn(BaseModel):
    medication: str; dosage: str; time: str; enabled: bool = True

@api.get('/reminders')
async def list_reminders(user=Depends(current_user)):
    return await db.reminders.find({'user_id': user['id']}, {'_id': 0}).sort('time', 1).to_list(100)

@api.post('/reminders')
async def create_reminder(body: ReminderIn, user=Depends(current_user)):
    doc = {'id': str(uuid.uuid4()), 'user_id': user['id'], **body.dict(), 'created_at': now()}
    await db.reminders.insert_one(doc); return serialize(doc)

@api.patch('/reminders/{rid}')
async def update_reminder(rid: str, body: dict, user=Depends(current_user)):
    await db.reminders.update_one({'id': rid, 'user_id': user['id']}, {'$set': {k: v for k, v in body.items() if k in {'enabled', 'time', 'dosage'}}})
    return {'ok': True}

@api.delete('/reminders/{rid}')
async def delete_reminder(rid: str, user=Depends(current_user)):
    await db.reminders.delete_one({'id': rid, 'user_id': user['id']}); return {'ok': True}

# ── Medications + dose logs + adherence ────────────────────────────────────
DOSE_STATUSES = ('taken', 'skipped', 'not_taken', 'remind_later')
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_TIME_RE = re.compile(r'^\d{2}:\d{2}$')

class ScheduleSlot(BaseModel):
    time: str                      # "08:00"
    label: Optional[str] = ''      # "Morning" / "Evening"

class MedicationIn(BaseModel):
    patient_id: str
    name: str
    dosage: str
    route: Optional[str] = 'oral'
    schedule: List[ScheduleSlot] = []
    start_date: Optional[str] = None   # "YYYY-MM-DD"; defaults to today (UTC)
    end_date: Optional[str] = None     # "YYYY-MM-DD", inclusive
    active: bool = True

class DoseLogIn(BaseModel):
    date: str                          # "YYYY-MM-DD"
    time: str                          # "HH:MM" — a slot from the med's schedule
    status: Literal['taken', 'skipped', 'not_taken', 'remind_later']

def _parse_ymd(value: Optional[str], field: str) -> Optional[date]:
    if value is None:
        return None
    if not _DATE_RE.match(value):
        raise HTTPException(400, f'{field} must be formatted YYYY-MM-DD')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, f'{field} is not a valid calendar date')

async def _own_patient_records(user) -> List[dict]:
    """The person's trials, the one they are looking at first: the one they picked, else the latest."""
    rows = await db.patients.find({'user_id': user['id']}, {'_id': 0}).sort('created_at', -1).to_list(50)
    return sorted(rows, key=lambda row: row['id'] != user.get('active_patient_id'))


async def _own_patient_record(user) -> dict:
    """The `patients` row linked to the signed-in patient user."""
    rows = await _own_patient_records(user)
    if not rows:
        raise HTTPException(404, 'No patient record linked to this account')
    return rows[0]


@api.get('/me/trials')
async def my_trials(user=Depends(require_roles('patient'))):
    """The trials this patient takes part in, and the invitations waiting for them.

    Someone who already has an account is invited to another trial by phone or email; they join it here, signed in,
    instead of signing up again.
    """
    rows = await _own_patient_records(user)
    contacts = [{field: user[field]} for field in ('email', 'phone') if (user.get(field) or '').strip()]
    waiting = await db.invitations.find(
        {'role': 'patient', 'status': 'pending', 'expires_at': {'$gt': now()}, 'patient_data': {'$ne': None},
         'trial_id': {'$nin': [None, *[row['trial_id'] for row in rows]]}, '$or': contacts},
        {'_id': 0}).sort('created_at', -1).to_list(20) if contacts else []
    trials = {t['id']: t for t in await db.trials.find(
        {'id': {'$in': [row['trial_id'] for row in (*rows, *waiting)]}},
        {'_id': 0, 'id': 1, 'title': 1, 'protocol_id': 1}).to_list(100)}

    def view(trial_id: str) -> dict:
        trial = trials.get(trial_id) or {}
        return {'trial_id': trial_id, 'title': trial.get('title') or '', 'protocol_id': trial.get('protocol_id') or ''}
    return {
        'trials': [{**view(row['trial_id']), 'patient_id': row['id'], 'active': index == 0}
                   for index, row in enumerate(rows)],
        'invitations': [{**view(inv['trial_id']), 'id': inv['id'], 'hospital': inv.get('org') or '',
                         'invited_by': inv.get('inviter_name') or '', 'expires_at': iso(inv['expires_at'])}
                        for inv in waiting],
    }


@api.put('/me/trials/{patient_id}/active')
async def pick_my_trial(patient_id: str, user=Depends(require_roles('patient'))):
    if not await db.patients.find_one({'id': patient_id, 'user_id': user['id']}, {'_id': 1}):
        raise HTTPException(404, 'You do not take part in this trial')
    await db.users.update_one({'id': user['id']}, {'$set': {'active_patient_id': patient_id}})
    return {'ok': True}


@api.post('/me/trials/invitations/{invitation_id}/accept')
async def join_another_trial(invitation_id: str, user=Depends(require_roles('patient'))):
    contacts = [{field: user[field]} for field in ('email', 'phone') if (user.get(field) or '').strip()]
    invitation = await db.invitations.find_one_and_update(
        {'id': invitation_id, 'role': 'patient', 'status': 'pending', 'expires_at': {'$gt': now()},
         'patient_data': {'$ne': None}, '$or': contacts},
        {'$set': {'status': 'accepted', 'accepted_at': now(), 'accepted_user_id': user['id']}},
        projection={'_id': 0}, return_document=ReturnDocument.AFTER) if contacts else None
    if not invitation:
        raise HTTPException(409, 'This invitation can no longer be used. Ask your study team for a new one.')
    try:
        if await db.patients.find_one({'user_id': user['id'], 'trial_id': invitation['trial_id']}, {'_id': 1}):
            raise HTTPException(409, 'You already take part in this trial')
        patient_id = await _enrol_invited_patient(invitation, user, user)
    except Exception:
        await db.invitations.update_one({'id': invitation_id}, {
            '$set': {'status': 'pending'}, '$unset': {'accepted_at': '', 'accepted_user_id': ''}})
        raise
    await db.users.update_one({'id': user['id']}, {'$set': {'active_patient_id': patient_id}})
    await write_audit(user, 'invitation.accept', 'Joined another trial from the app', target_id=invitation_id,
                      trial_id=invitation['trial_id'], patient_id=patient_id)
    return {'ok': True, 'patient_id': patient_id, 'trial_id': invitation['trial_id']}

async def _staff_scoped_patient(user, patient_id: Optional[str]) -> dict:
    """pi/crc access check: the patient must be one of THEIR patients
    (same scoping GET /patients applies — pi_id / crc_id match)."""
    if not patient_id:
        raise HTTPException(400, 'patient_id is required for staff')
    p = await db.patients.find_one({'id': patient_id}, {'_id': 0})
    if not p:
        raise HTTPException(404, 'Patient not found')
    key = 'pi_id' if user['role'] == 'pi' else 'crc_id'
    if p.get(key) != user['id']:
        raise HTTPException(403, 'You do not manage this patient')
    return p

async def _resolve_patient_scope(user, patient_id: Optional[str]) -> dict:
    """Patient → own record (ignores ?patient_id=); pi/crc → their patient."""
    if user['role'] == 'patient':
        return await _own_patient_record(user)
    return await _staff_scoped_patient(user, patient_id)

@api.get('/medications')
async def list_medications(patient_id: Optional[str] = None,
                           user=Depends(require_roles('patient', 'pi', 'crc'))):
    p = await _resolve_patient_scope(user, patient_id)
    return await db.medications.find({'patient_id': p['id']}, {'_id': 0}) \
                               .sort('created_at', 1).to_list(200)

@api.post('/medications')
async def create_medication(body: MedicationIn, user=Depends(require_roles('pi', 'crc'))):
    p = await _staff_scoped_patient(user, body.patient_id)
    start = _parse_ymd(body.start_date, 'start_date') or local_day.today()
    end = _parse_ymd(body.end_date, 'end_date')
    if end and end < start:
        raise HTTPException(400, 'end_date cannot be before start_date')
    for slot in body.schedule:
        if not _TIME_RE.match(slot.time):
            raise HTTPException(400, 'schedule times must be formatted HH:MM')
    mid = str(uuid.uuid4())
    doc = {
        'id': mid,
        'patient_id': p['id'],
        'trial_id': p.get('trial_id'),
        'name': body.name.strip(),
        'dosage': body.dosage.strip(),
        'route': (body.route or 'oral').strip(),
        'schedule': [{'time': s.time, 'label': s.label or ''} for s in body.schedule],
        'start_date': start.isoformat(),
        'end_date': end.isoformat() if end else None,
        'active': body.active,
        'created_by': user['id'],
        'created_at': now(),
    }
    await db.medications.insert_one(doc)
    await write_audit(user, 'medication.create',
                      f"Prescribed {doc['name']} {doc['dosage']}",
                      target_id=mid, patient_id=p['id'], trial_id=doc['trial_id'])
    return serialize(doc)

async def _med_for_access(medication_id: str, user) -> dict:
    """Load a medication and enforce access: the patient it belongs to, or
    pi/crc staff who manage that patient."""
    med = await db.medications.find_one({'id': medication_id}, {'_id': 0})
    if not med:
        raise HTTPException(404, 'Medication not found')
    if user['role'] == 'patient':
        p = await _own_patient_record(user)
        if med['patient_id'] != p['id']:
            raise HTTPException(403, 'This medication belongs to another patient')
    else:
        await _staff_scoped_patient(user, med['patient_id'])
    return med

@api.post('/medications/{medication_id}/doses')
async def log_dose(medication_id: str, body: DoseLogIn,
                   user=Depends(require_roles('patient'))):
    """Idempotent upsert keyed on (medication_id, date, time): re-logging the
    same slot replaces its status (same row id), never duplicates."""
    med = await _med_for_access(medication_id, user)
    _parse_ymd(body.date, 'date')
    if not _TIME_RE.match(body.time):
        raise HTTPException(400, 'time must be formatted HH:MM')
    n = now()
    key = {'medication_id': medication_id, 'date': body.date, 'time': body.time}
    await db.dose_logs.update_one(
        key,
        {'$set': {'status': body.status, 'logged_at': n},
         '$setOnInsert': {'id': str(uuid.uuid4()), 'patient_id': med['patient_id'], **key}},
        upsert=True,
    )
    log = await db.dose_logs.find_one(key, {'_id': 0})
    await write_audit(user, 'dose.log',
                      f"Logged {med['name']} {body.date} {body.time} as {body.status}",
                      target_id=log['id'], medication_id=medication_id, patient_id=med['patient_id'],
                      **({'trial_id': med['trial_id']} if med.get('trial_id') else {}))
    return log

@api.get('/medications/{medication_id}/doses')
async def list_doses(medication_id: str,
                     from_: Optional[str] = Query(None, alias='from'),
                     to: Optional[str] = Query(None, alias='to'),
                     user=Depends(require_roles('patient', 'pi', 'crc'))):
    """Dose history for one medication, optionally windowed by ?from=&to=
    (inclusive YYYY-MM-DD bounds — lexicographic compare is safe for ISO dates)."""
    await _med_for_access(medication_id, user)
    q: Dict = {'medication_id': medication_id}
    date_q: Dict = {}
    if _parse_ymd(from_, 'from'):
        date_q['$gte'] = from_
    if _parse_ymd(to, 'to'):
        date_q['$lte'] = to
    if date_q:
        q['date'] = date_q
    return await db.dose_logs.find(q, {'_id': 0}).sort([('date', -1), ('time', 1)]).to_list(1000)

async def compute_adherence(patient_id: str) -> dict:
    """Adherence summary for one patient. THE formula (frontend contract):

    - Expected doses ("total"): for every ACTIVE medication, each calendar day
      D with start_date <= D <= min(today, end_date) contributes
      len(schedule) expected doses (meds with an empty schedule contribute 0;
      a future start_date contributes 0 until it arrives). Days are UTC dates,
      inclusive on both ends — a med started today with 2 slots expects 2 today.
    - "taken": dose_logs with status == 'taken' whose (date, time) fall on an
      expected slot of that med (date within the active window AND time equal
      to one of the med's schedule times). Upsert semantics guarantee at most
      one log per (medication_id, date, time), so taken <= total always.
    - "rate": round(taken / total * 100) as an int; 0 when total == 0
      (e.g. 13/14 -> 93).
    - "streak_days": consecutive fully-adherent days (every expected dose that
      day logged 'taken') counting backwards from today; if today is not yet
      complete the streak ends at yesterday instead (an in-progress day never
      breaks the streak). Days with zero expected doses stop the streak.
      Capped at 365.
    - "last7": exactly 7 entries, oldest first, ending today:
      [{date: "YYYY-MM-DD", taken: int, total: int}].
    """
    today = local_day.today()
    meds = await db.medications.find({'patient_id': patient_id, 'active': True},
                                     {'_id': 0}).to_list(200)
    windows = []                      # (start, end, slot_times) per scorable med
    for m in meds:
        slots = {s['time'] for s in (m.get('schedule') or []) if s.get('time')}
        if not slots:
            continue
        try:
            start = _parse_ymd(m.get('start_date'), 'start_date')
            end = _parse_ymd(m.get('end_date'), 'end_date') or today
        except HTTPException:
            continue                  # malformed stored dates never break the summary
        if not start or start > today:
            continue
        end = min(end, today)
        if end < start:
            continue
        windows.append((m['id'], start, end, slots))

    def expected_on(d: date) -> int:
        return sum(len(slots) for _, s, e, slots in windows if s <= d <= e)

    total = sum(((e - s).days + 1) * len(slots) for _, s, e, slots in windows)

    logs = await db.dose_logs.find({'patient_id': patient_id, 'status': 'taken'},
                                   {'_id': 0}).to_list(5000)
    slot_map = {mid: (s, e, slots) for mid, s, e, slots in windows}
    taken_by_day: Dict[str, int] = {}
    taken = 0
    for log in logs:
        w = slot_map.get(log.get('medication_id'))
        if not w:
            continue
        s, e, slots = w
        try:
            d = date.fromisoformat(log.get('date') or '')
        except ValueError:
            continue
        if s <= d <= e and log.get('time') in slots:
            taken += 1
            taken_by_day[log['date']] = taken_by_day.get(log['date'], 0) + 1

    def day_stats(d: date):
        return taken_by_day.get(d.isoformat(), 0), expected_on(d)

    rate = round(taken / total * 100) if total else 0

    streak = 0
    t_taken, t_total = day_stats(today)
    cursor = today if (t_total and t_taken >= t_total) else today - timedelta(days=1)
    while streak < 365:
        d_taken, d_total = day_stats(cursor)
        if not d_total or d_taken < d_total:
            break
        streak += 1
        cursor -= timedelta(days=1)

    last7 = []
    for k in range(6, -1, -1):
        d = today - timedelta(days=k)
        d_taken, d_total = day_stats(d)
        last7.append({'date': d.isoformat(), 'taken': d_taken, 'total': d_total})

    return {'rate': rate, 'taken': taken, 'total': total,
            'streak_days': streak, 'last7': last7}

@api.get('/adherence')
async def get_adherence(patient_id: Optional[str] = None,
                        user=Depends(require_roles('patient', 'pi', 'crc'))):
    p = await _resolve_patient_scope(user, patient_id)
    return await compute_adherence(p['id'])

# ── Invitations (invite patient/team via email/SMS) ───────────────────────
INVITE_TTL_DAYS = 3

class InvitationIn(BaseModel):
    email: Optional[PlainEmail] = None
    phone: Optional[str] = None
    full_name: Optional[str] = ''
    designation: Optional[str] = ''
    role: Optional[Role] = 'patient'
    trial_id: Optional[str] = None
    organization: Optional[str] = None   # defaults to the inviter's org
    site: Optional[str] = None

def normalize_invite_code(value: Optional[str]) -> str:
    """Canonical friendly code while retaining legacy UUID-token support."""
    raw = str(value or '').strip()
    if not raw:
        return ''
    raw = raw.rstrip('/').rsplit('/', 1)[-1].split('?', 1)[0].strip()
    compact = re.sub(r'[^A-Za-z0-9]', '', raw)
    if compact[:3].upper() == 'MTB' and len(compact) in (7, 11):
        suffix = compact[3:].upper()
        return 'MTB-' + '-'.join(
            suffix[index:index + 4] for index in range(0, len(suffix), 4))
    if re.fullmatch(r'[A-Fa-f0-9]{32}', compact):
        return compact.lower()
    return raw

def new_invite_code() -> str:
    suffix = uuid.uuid4().hex[:8].upper()
    return f'MTB-{suffix[:4]}-{suffix[4:]}'

async def _find_invitation_by_code(value: str, projection=None):
    raw = str(value or '').strip()
    normalized = normalize_invite_code(raw)
    candidates = list(dict.fromkeys(
        candidate for candidate in (normalized, raw) if candidate))
    return await db.invitations.find_one(
        {'token': {'$in': candidates}}, projection)

def _invite_link(token: str) -> str:
    """The address of an invitation: a small page of this server (/api/open/invite) whose button opens the app. The code
    comes after "#", so no server log can hold it. PUBLIC_APP_URL is for an own web address, once there is one."""
    return _open_link('invite', 'invite', normalize_invite_code(token))


def _open_link(page: str, screen: str, code: str) -> str:
    """An address any app can open: this server's /api/open/<page>, whose button opens ``screen`` in the app."""
    own = os.environ.get('PUBLIC_APP_URL', '').strip().rstrip('/')
    if own:
        return f'{own}/{screen}/{code}'
    server_url = os.environ.get('RENDER_EXTERNAL_URL', '').strip().rstrip('/')    # set by Render itself
    if server_url.startswith('https://'):
        return f'{server_url}/api/open/{page}#{code}'
    return f'mytrialboard://{screen}/{code}'

# Who an organization may take in, by its type.
ORG_TEAM_ROLES = {
    'sponsor': {'sponsor', 'cro', 'pi', 'crc'},
    'cro': {'sponsor', 'cro', 'pi', 'crc'},
    'smo': {'pi', 'crc'},
    'site': {'pi', 'crc'},
}
INVITING_ROLES = ('pi', 'crc', 'sponsor', 'cro', 'smo', 'site')


def _can_manage_invitation(inv: dict, user: dict) -> bool:
    """The inviter, or an administrator of the organization it is for. A patient's: also their PI and CRC, and
    never an administrator who is not one of the clinical staff."""
    if inv.get('invited_by') == user['id']:
        return True
    if inv.get('role') == 'patient':
        data = inv.get('patient_data') or {}
        if user['id'] in (data.get('pi_id'), data.get('crc_id')):
            return True
        if user.get('role') not in ('pi', 'crc'):
            return False
    return bool(user.get('org_admin') and inv.get('org')) and \
        organization_name_key(inv['org']) == organization_name_key(user.get('organization'))


async def _contact_can_be_invited(email: Optional[str], phone: Optional[str], organization: Optional[dict]) -> None:
    """Refuse an invitation that could never be used: the email or phone already has a working account."""
    for field, value in (('email', email), ('phone', phone)):
        holder = await db.users.find_one({field: value}, PUBLIC_USER) if value else None
        if not holder or _can_be_invited_back(holder):
            continue
        # A patient is never named as one: whoever invites staff may not know who is in a study.
        if holder.get('role') != 'patient' and organization and organization_name_key(
                holder.get('organization')) == organization_name_key(organization['name']):
            raise HTTPException(400, 'This person is already a member of the organization')
        raise HTTPException(409, f"This {'email' if field == 'email' else 'phone number'} already belongs to another account"
                            if holder.get('role') == 'patient' or not holder.get('organization')
                            else f"This {'email' if field == 'email' else 'phone number'} already belongs to another organization")

@api.post('/invitations', dependencies=[Depends(require_roles('pi', 'crc', 'sponsor', 'cro'))])
async def create_invitation(body: InvitationIn, user=Depends(current_user)):
    """Always into the caller's own organization, and only to a trial the caller works on."""
    invite_role = body.role or 'patient'
    if invite_role == 'patient':      # here they would get an account without a study
        raise HTTPException(400, 'Invite a patient from Add Patient, so that they join a study')
    if not user.get('org_admin'):
        raise HTTPException(
            403, 'Organization Admin access is required to invite members')
    own = (user.get('organization') or '').strip()
    if body.organization and organization_name_key(body.organization) != organization_name_key(own):
        raise HTTPException(403, 'You can only invite people to your own organization')
    organization = await find_organization_by_name(own)
    if invite_role not in ORG_TEAM_ROLES.get((organization or {}).get('type') or '', set()):
        raise HTTPException(400, f'{invite_role} cannot be invited to your organization')
    if body.trial_id:
        trial = await db.trials.find_one({'id': body.trial_id}, {'_id': 0})
        if not trial:
            raise HTTPException(404, 'Trial not found')
        if not await _can_work_on_trial(user, trial):
            raise HTTPException(403, 'You do not have access to this trial')
    if not body.email:
        raise HTTPException(400, 'Email is required')
    email = _real_email(body.email)
    phone = normalize_phone(body.phone) or ''
    await _contact_can_be_invited(email, phone, organization)
    token = new_invite_code()
    doc = {
        'id': str(uuid.uuid4()), 'token': token,
        'email': email, 'phone': phone,
        'full_name': body.full_name or '', 'designation': body.designation or '',
        'role': invite_role,
        'trial_id': body.trial_id, 'invited_by': user['id'],
        'supervising_pi_id': user['id'] if user.get('role') == 'pi' and (body.role or '').lower() == 'crc' else '',
        'org': own, 'org_id': (organization or {}).get('id'),
        'site': (body.site or '').strip(),
        'inviter_name': user.get('full_name') or '',
        'inviter_organization': own,
        'status': 'pending', 'created_at': now(),
        'expires_at': now() + timedelta(days=INVITE_TTL_DAYS),
        'resend_count': 0,
    }
    await db.invitations.insert_one(doc)
    await write_audit(user, 'invitation.create',
                      f"Invited {doc['email'] or doc['phone']} as {doc['role']}",
                      target_id=doc['id'])
    # Real email sending is wired via EMAIL_API_KEY env (Resend) — falls back to logging in dev.
    invite_link = _invite_link(token)
    if body.email:
        try:
            await run_in_threadpool(
                otp_service.send_invitation_email,
                body.email,
                invite_link,
                body.full_name or '',
                doc['inviter_name'],
                doc['inviter_organization'],
            )
        except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
            await db.invitations.delete_one({'id': doc['id']})
            raise HTTPException(502, 'The invitation email could not be delivered.')
    return {**serialize(doc), 'invite_link': invite_link, 'sms_sent': await _text_patient_invitation(doc)}

@api.get('/invitations')
async def list_invitations(user=Depends(require_roles(*INVITING_ROLES))):
    """Invitations the caller may manage. The code itself is only for the person who sent it."""
    org = (user.get('organization') or '').strip()
    ors = [{'invited_by': user['id']}] + ([{'org': org}] if org and user.get('org_admin') else [])
    if user['role'] in ('pi', 'crc'):
        ors.append({f"patient_data.{user['role']}_id": user['id']})
    rows = await db.invitations.find({'$or': ors}, {'_id': 0}).sort('created_at', -1).to_list(None)
    return [{**{k: v for k, v in row.items() if k != 'token' or row.get('invited_by') == user['id']},
             'status': _invitation_status(row)}
            for row in rows if _can_manage_invitation(row, user)]

def _invitation_status(inv: dict) -> str:
    """Effective status: a pending invitation past its expiry reads as expired."""
    st = inv.get('status', 'pending')
    exp = inv.get('expires_at')
    if st == 'pending' and exp and exp < now():
        return 'expired'
    return st

async def _patient_account_for(invitation: dict) -> Optional[dict]:
    """The patient account an invitation to a trial is waiting in: the one with its phone or email."""
    contacts = [{field: invitation[field]} for field in ('phone', 'email') if (invitation.get(field) or '').strip()]
    return await db.users.find_one({'role': 'patient', '$or': contacts}, {'_id': 0, 'id': 1}) if contacts else None


@api.get('/invitations/{token}')
async def resolve_invitation(token: str, request: Request):
    """Public: resolve an invite token for the accept screen."""
    await _enforce_client_rate(request, 'invite-code', INVITE_CODE_TRIES, 'Too many codes tried. Please wait a minute.')
    inv = await _find_invitation_by_code(token, {'_id': 0})
    if not inv:
        raise HTTPException(404, 'Invitation not found')
    inviter = await db.users.find_one(
        {'id': inv.get('invited_by')},
        {'_id': 0, 'full_name': 1, 'organization': 1},
    )
    organization = await _invitation_organization(inv)
    shown = _invitation_status(inv)
    if inv.get('role') == 'patient':
        # The form opens filled in with what the study team entered (owner, 2026-12-23), but only while the code can be
        # used: a used, cancelled or expired one says nothing about the patient.
        entered = {**(inv.get('patient_data') or {}), **{k: inv.get(k) for k in ('full_name', 'phone', 'email')}} \
            if shown == 'pending' else {}
        # Someone who already is a patient in the app joins signed in (GET /me/trials), not by signing up again.
        known = await _patient_account_for(inv) if entered else None
        return {
            'has_account': bool(known),
            'org': (organization or {}).get('name') or inv.get('org', ''), 'site': '', 'role': 'patient',
            'inviter': (inviter or {}).get('full_name', ''), 'admin_name': (inviter or {}).get('full_name', ''),
            'org_name': (organization or {}).get('name') or inv.get('org', ''),
            'designation': '', 'status': shown, 'expires_at': iso(inv.get('expires_at')),
            **{k: entered.get(k) or '' for k in ('full_name', 'phone', 'dob', 'gender', 'language', 'email')},
        }
    return {
        'org': (organization or {}).get('name') or inv.get('org', ''), 'site': inv.get('site', ''),
        'role': inv.get('role'), 'inviter': (inviter or {}).get('full_name', ''),
        'admin_name': (inviter or {}).get('full_name', ''),
        'org_name': (organization or {}).get('name') or inv.get('org') or (inviter or {}).get('organization', ''),
        'full_name': inv.get('full_name', ''),
        'designation': inv.get('designation', ''),
        'phone': inv.get('phone', ''),
        'creates_organization': bool(inv.get('creates_organization')),
        'email': inv.get('email', ''), 'status': shown,
        'expires_at': iso(inv.get('expires_at')),
    }

INVITE_CODE_TRIES = 20   # codes looked up from one place in a minute


class InvitationAcceptIn(BaseModel):
    full_name: Optional[str] = ''
    designation: Optional[str] = ''
    phone: Optional[str] = ''
    role: Optional[Role] = None

@api.post('/invitations/{token}/accept')
async def accept_invitation(token: str, request: Request, body: Optional[InvitationAcceptIn] = None):
    """Validate an invite and return registration prefills without consuming it."""
    await _enforce_client_rate(request, 'invite-code', INVITE_CODE_TRIES, 'Too many codes tried. Please wait a minute.')
    inv = await _find_invitation_by_code(token)
    if not inv:
        raise HTTPException(404, 'Invitation not found')
    st = _invitation_status(inv)
    if st != 'pending':
        raise HTTPException(400, f'This invitation is {st} and can no longer be accepted')
    known = {} if inv.get('role') == 'patient' else inv   # a patient's details are not given out for a code
    registration_details = {
        'full_name': (body.full_name if body else known.get('full_name')) or '',
        'designation': (body.designation if body else known.get('designation')) or '',
        'phone': (body.phone if body else known.get('phone')) or '',
        'role': inv.get('role') or 'patient',
    }
    return {
        'ok': True, 'status': 'pending', 'registration_required': True,
        'email': known.get('email', ''), 'org': inv.get('org', ''),
        **registration_details,
    }

@api.post('/invitations/{invitation_id}/resend')
async def resend_invitation(invitation_id: str, user=Depends(require_roles(*INVITING_ROLES))):
    inv = await db.invitations.find_one({'id': invitation_id})
    if not inv:
        raise HTTPException(404, 'Invitation not found')
    if not _can_manage_invitation(inv, user):
        raise HTTPException(403, 'You can only manage invitations from your organization')
    if _invitation_status(inv) not in ('pending', 'expired'):
        raise HTTPException(400, 'Only pending invitations can be resent')
    new_exp = now() + timedelta(days=INVITE_TTL_DAYS)
    await db.invitations.update_one(
        {'id': invitation_id},
        {'$set': {'status': 'pending', 'expires_at': new_exp, 'last_sent_at': now()},
         '$inc': {'resend_count': 1}})
    invite_link = _invite_link(inv['token'])
    if inv.get('email'):
        original_inviter = await db.users.find_one(
            {'id': inv.get('invited_by')},
            {'_id': 0, 'full_name': 1, 'organization': 1},
        ) or {}
        try:
            await run_in_threadpool(
                otp_service.send_invitation_email,
                inv['email'],
                invite_link,
                inv.get('full_name', ''),
                inv.get('inviter_name') or original_inviter.get('full_name')
                or user.get('full_name') or '',
                inv.get('inviter_organization')
                or original_inviter.get('organization') or inv.get('org') or '',
            )
        except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
            raise HTTPException(502, 'The invitation email could not be delivered.')
    sms_sent = await _text_patient_invitation(inv)
    await write_audit(user, 'invitation.resend',
                      f"Invitation for {inv.get('email') or inv.get('phone')} resent",
                      target_id=invitation_id)
    return {'ok': True, 'invite_link': invite_link, 'expires_at': iso(new_exp), 'sms_sent': sms_sent}

@api.post('/invitations/{invitation_id}/cancel')
async def cancel_invitation(invitation_id: str, user=Depends(require_roles(*INVITING_ROLES))):
    inv = await db.invitations.find_one({'id': invitation_id})
    if not inv:
        raise HTTPException(404, 'Invitation not found')
    if not _can_manage_invitation(inv, user):
        raise HTTPException(403, 'You can only manage invitations from your organization')
    # Only while still unused: a sign-up that is finishing at this moment wins.
    changed = await db.invitations.update_one({'id': invitation_id, 'status': {'$nin': ['accepted', 'accepting']}},
                                              {'$set': {'status': 'cancelled', 'cancelled_at': now()}})
    if not changed.matched_count:
        raise HTTPException(400, 'An accepted invitation cannot be cancelled')
    await write_audit(user, 'invitation.cancel',
                      f"Invitation for {inv.get('email') or inv.get('phone')} cancelled",
                      target_id=invitation_id)
    return {'ok': True, 'status': 'cancelled'}

# ── Shares + PDF export ────────────────────────────────────────────────────
class ShareSiteIn(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=200)
    reviewer_id: Optional[str] = None
    # Present when the picker row came from the platform-wide Site directory
    # instead of an existing sponsor-network record. The server re-resolves
    # this id and never trusts the client-provided site name/PI relationship.
    organization_id: Optional[str] = None

class ShareIn(BaseModel):
    trial_id: str
    via: Literal['email', 'link', 'pdf', 'in_app'] = 'in_app'
    recipients: List[PlainEmail] = []
    sites: List[ShareSiteIn] = []
    message: Optional[str] = Field(default='', max_length=300)
    document_id: Optional[str] = None
    document_name: Optional[str] = Field(default='', max_length=255)
    version_note: Optional[str] = Field(default='', max_length=500)

async def _validate_share_site(user: dict, trial: dict, site: ShareSiteIn):
    """Validate a selected site against live trial/network relationships.

    Client-provided names are display metadata only. A reviewer is accepted
    when they are a PI already attached to this trial, or work at a site in the
    sponsor organization's managed network. A platform-directory Site may also
    be selected; in that case the PI must be an active member of that exact
    Site organization. The relationship is persisted only after every selected
    site has passed validation.
    """
    directory_org = None
    if site.organization_id:
        directory_org = await db.organizations.find_one(
            {
                'id': site.organization_id,
                'type': 'site',
                'status': {'$nin': [
                    'merged', 'inactive', 'Inactive', 'suspended', 'Suspended',
                ]},
            },
            {'_id': 0, 'id': 1, 'name': 1, 'address': 1, 'city': 1,
             'state': 1},
        )
        if not directory_org:
            raise HTTPException(400, f'{site.name} is not an active registered Site')

    reviewer = None
    if site.reviewer_id:
        reviewer = await db.users.find_one(
            {
                'id': site.reviewer_id,
                'role': 'pi',
                'status': {'$nin': NOT_WORKING},
            },
            {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'organization': 1})
        if not reviewer:
            raise HTTPException(400, f'No PI is available for {site.name}')
        if directory_org:
            reviewer_org = str(reviewer.get('organization') or '').strip().casefold()
            directory_name = str(directory_org.get('name') or '').strip().casefold()
            if not reviewer_org or reviewer_org != directory_name:
                raise HTTPException(
                    403, f'{reviewer["full_name"]} is not a PI at {directory_org["name"]}')
            return reviewer
        assigned = await db.patients.find_one(
            {'trial_id': trial['id'], 'pi_id': reviewer['id']}, {'_id': 0, 'id': 1})
        sponsor_org = (user.get('organization') or '').strip()
        org = await db.organizations.find_one(
            {'name': sponsor_org}, {'_id': 0, 'id': 1}) if sponsor_org else None
        network_site = None
        if org:
            network_site = await db.org_sites.find_one({
                'org_id': org['id'],
                'id': site.id,
            }, {'_id': 0, 'id': 1, 'user_id': 1, 'pi_email': 1, 'trial_pis': 1})
            if network_site:
                network_site = {**network_site, **{k: v for k, v in trial_access.site_pi(
                    network_site, trial['id']).items() if v}}
                linked_user_id = network_site.get('user_id')
                linked_email = str(network_site.get('pi_email') or '').strip().lower()
                reviewer_email = str(reviewer.get('email') or '').strip().lower()
                reviewer_matches = (
                    (linked_user_id and linked_user_id == reviewer['id']) or
                    (linked_email and reviewer_email and linked_email == reviewer_email)
                )
                if not reviewer_matches:
                    network_site = None
        portfolio_site = False
        if (not assigned and not network_site and
                user.get('role') in ('sponsor', 'cro')):
            reviewer_trial_ids = await db.patients.distinct(
                'trial_id', {'pi_id': reviewer['id']})
            for reviewer_trial_id in reviewer_trial_ids:
                if await _trial_in_caller_org(user, reviewer_trial_id):
                    portfolio_site = True
                    break
        if not assigned and not network_site and not portfolio_site:
            raise HTTPException(403, f'{reviewer["full_name"]} is not linked to this trial network')
    else:
        sponsor_org = (user.get('organization') or '').strip()
        org = await db.organizations.find_one(
            {'name': sponsor_org}, {'_id': 0, 'id': 1}) if sponsor_org else None
        network_site = await db.org_sites.find_one(
            {'org_id': org['id'], 'id': site.id}, {'_id': 0, 'id': 1}) if org else None
        if not network_site:
            raise HTTPException(400, f'{site.name} has no assigned PI')
    return reviewer


async def _link_shared_site_to_network(user: dict, trial: dict,
                                       site: ShareSiteIn, reviewer: dict) -> dict:
    """Attach a successfully selected Site to the sponsor's trial network.

    Existing network rows only gain the shared trial id. Directory discoveries
    create a governed network row keyed to the source Site organization so
    later shares and dashboard loads reuse the same relationship.
    """
    sponsor_org_name = (user.get('organization') or '').strip()
    sponsor_org = await db.organizations.find_one(
        {'name': sponsor_org_name}, {'_id': 0, 'id': 1},
    ) if sponsor_org_name else None
    if not sponsor_org:
        raise HTTPException(400, 'Your organization could not be resolved')

    directory_org = None
    if site.organization_id:
        directory_org = await db.organizations.find_one(
            {'id': site.organization_id, 'type': 'site'},
            {'_id': 0, 'id': 1, 'name': 1, 'address': 1, 'city': 1, 'state': 1},
        )
    existing = await db.org_sites.find_one(
        {'id': site.id, 'org_id': sponsor_org['id']}, {'_id': 0})
    if not existing and directory_org:
        existing = await db.org_sites.find_one({
            'org_id': sponsor_org['id'],
            '$or': [
                {'site_org_id': directory_org['id']},
                {'name': directory_org['name']},
            ],
        }, {'_id': 0})

    official_name = (directory_org or {}).get('name') or site.name.strip()
    fields = {
        'name': official_name,
        'status': 'active',
        'updated_at': now(),
        'updated_by': user['id'],
    }
    # A review recipient is not necessarily the site's permanent/default PI.
    # Preserve an existing primary assignment; only initialise it for a new or
    # previously unassigned network site.
    if not existing or not (existing.get('user_id') or existing.get('pi_email')):
        fields.update({
            'pi_name': reviewer.get('full_name') or '',
            'pi_email': reviewer.get('email') or '',
            'user_id': reviewer['id'],
        })
    if directory_org:
        fields.update({
            'site_org_id': directory_org['id'],
            'address': directory_org.get('address') or '',
            'city': directory_org.get('city') or '',
            'state': directory_org.get('state') or '',
        })
    if existing:
        await db.org_sites.update_one(
            {'id': existing['id'], 'org_id': sponsor_org['id']},
            {'$set': fields, '$addToSet': {
                'trial_ids': trial['id'],
                'pi_ids': reviewer['id'],
            }},
        )
        linked_site = {**existing, **fields, 'trial_ids': sorted(set(
            [*(existing.get('trial_ids') or []), trial['id']]
        )), 'pi_ids': sorted(set(
            [*(existing.get('pi_ids') or []), reviewer['id']]
        ))}
    else:
        # A new row is only valid for an explicitly selected directory Site.
        # Other legacy share paths retain their portfolio validation semantics.
        if not directory_org:
            return {'id': site.id, 'name': site.name}
        linked_site = {
            'id': str(uuid.uuid4()),
            'org_id': sponsor_org['id'],
            **fields,
            'trial_ids': [trial['id']],
            'pi_ids': [reviewer['id']],
            'trial_targets': {},
            'access_type': 'restricted',
            'created_at': now(),
            'created_by': user['id'],
        }
        await db.org_sites.insert_one(linked_site)

    if directory_org:
        # The review itself is reviewer-scoped, but the accepted trial
        # relationship is what also makes the shared trial visible in the PI's
        # normal trial list and enables subsequent patient enrollment.
        reviewer_email = str(reviewer.get('email') or '').strip().lower()
        invitation_contacts = [{'accepted_user_id': reviewer['id']}]
        if reviewer_email:
            invitation_contacts.append({'email': reviewer_email})
        invitation = await db.invitations.find_one({
            'trial_id': trial['id'],
            'role': 'pi',
            '$or': invitation_contacts,
            'status': {'$in': ['pending', 'accepted']},
        }, {'_id': 0})
        accepted_fields = {
            'status': 'accepted',
            'accepted_user_id': reviewer['id'],
            'accepted_at': now(),
        }
        if invitation:
            await db.invitations.update_one(
                {'id': invitation['id']}, {'$set': accepted_fields})
        else:
            await db.invitations.insert_one({
                'id': str(uuid.uuid4()),
                'token': new_invite_code(),
                'email': reviewer_email,
                'phone': '',
                'full_name': reviewer.get('full_name') or '',
                'role': 'pi',
                'trial_id': trial['id'],
                'invited_by': user['id'],
                'org': directory_org['name'],
                'organization': directory_org['name'],
                **accepted_fields,
                'created_at': now(),
                'expires_at': now() + timedelta(days=INVITE_TTL_DAYS),
                'resend_count': 0,
            })
    return linked_site


_SCHEDULE_DIFF_FIELDS = (
    'visit_number', 'name', 'day_offset', 'day_end', 'source_day_label',
    'anchor_study_day', 'includes_day_zero', 'hour_offset',
    'hour_offset_basis', 'hour_end', 'relative_to', 'relative_offset_days',
    'period', 'arm_label', 'arm', 'window_days', 'window_before',
    'window_after', 'activities', 'procedures', 'operational_constraints',
    'checklist', 'clinical_tasks', 'admin_tasks', 'comments',
    'extraction_warning', 'review_status', 'extracted_from_protocol',
    'field_evidence',
)


def _schedule_visit_diff(previous: List[dict], current: List[dict]) -> List[dict]:
    """Return a field-level diff between two immutable visit snapshots."""
    previous_by_id = {row.get('id'): row for row in previous if row.get('id')}
    current_by_id = {row.get('id'): row for row in current if row.get('id')}
    changed = []
    ordered_ids = [
        *[row['id'] for row in current if row.get('id')],
        *[row['id'] for row in previous
          if row.get('id') and row['id'] not in current_by_id],
    ]
    for visit_id in ordered_ids:
        before = previous_by_id.get(visit_id)
        after = current_by_id.get(visit_id)
        if before is None:
            change_type = 'added'
            changed_fields = [
                field for field in _SCHEDULE_DIFF_FIELDS if field in (after or {})
            ]
        elif after is None:
            change_type = 'removed'
            changed_fields = [
                field for field in _SCHEDULE_DIFF_FIELDS if field in before
            ]
        else:
            changed_fields = [
                field for field in _SCHEDULE_DIFF_FIELDS
                if before.get(field) != after.get(field)
            ]
            if not changed_fields:
                continue
            change_type = 'modified'
        display = after or before or {}
        changed.append({
            'id': visit_id,
            'visit_number': display.get('visit_number'),
            'name': display.get('name') or '',
            'change_type': change_type,
            'changed_fields': changed_fields,
            'before': before,
            'after': after,
        })
    return changed


def _shared_document_metadata(document: Optional[dict]) -> Optional[dict]:
    if not document:
        return None
    return {
        'id': document.get('id'),
        'name': document.get('name') or '',
        'content_type': document.get('content_type') or '',
        'size': document.get('size'),
        'url': f"/api/files/{document['id']}" if document.get('id') else '',
        'created_at': document.get('created_at'),
    }


@api.post('/shares', dependencies=[Depends(require_roles('sponsor', 'cro', 'pi'))])
async def create_share(body: ShareIn, user=Depends(current_user)):
    trial = await db.trials.find_one({'id': body.trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_work_on_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    selected_document = None
    if body.document_id:
        selected_document = await db.files.find_one(
            {'id': body.document_id}, {'_id': 0, 'key': 0})
        if not selected_document:
            raise HTTPException(404, 'Selected document was not found')
        scope = selected_document.get('scope') or {}
        if scope.get('type') != 'trial' or scope.get('id') != body.trial_id:
            raise HTTPException(400, 'Selected document does not belong to this trial')
        if not await _file_access_allowed(user, selected_document):
            raise HTTPException(403, 'You do not have access to the selected document')
    validated_sites = []
    for site in body.sites:
        validated_sites.append((site, await _validate_share_site(user, trial, site)))
    if body.via == 'in_app' and (
        not validated_sites or any(reviewer is None for _, reviewer in validated_sites)
    ):
        raise HTTPException(400, 'Select at least one site with an assigned PI for in-app sharing')

    linked_sites = []
    for site, reviewer in validated_sites:
        network_site = (
            await _link_shared_site_to_network(user, trial, site, reviewer)
            if reviewer else {'id': site.id, 'name': site.name}
        )
        linked_sites.append((site, reviewer, network_site))

    visit_snapshot = await db.visits.find(
        {'trial_id': body.trial_id}, {'_id': 0},
    ).sort('visit_number', 1).to_list(500)
    previous_version = await db.schedule_versions.find_one(
        {'trial_id': body.trial_id},
        {'_id': 0},
        sort=[('version', -1)],
    )
    changed_visits = _schedule_visit_diff(
        (previous_version or {}).get('visits') or [], visit_snapshot)
    versioned_trial = await db.trials.find_one_and_update(
        {'id': body.trial_id},
        {
            '$inc': {'schedule_version': 1},
            '$set': {
                'schedule_modified_at': now(),
                'schedule_modified_by': user['id'],
            },
        },
        projection={'_id': 0, 'schedule_version': 1},
        return_document=ReturnDocument.AFTER,
    )
    schedule_version = (versioned_trial or {}).get('schedule_version', 1)
    version_id = str(uuid.uuid4())
    document_metadata = _shared_document_metadata(selected_document)
    version_doc = {
        'id': version_id,
        'trial_id': body.trial_id,
        'version': schedule_version,
        'visits': visit_snapshot,
        'changed_visits': changed_visits,
        'version_note': (body.version_note or '').strip(),
        'document': document_metadata,
        'document_id': body.document_id or None,
        'document_name': (
            (body.document_name or '').strip()
            or (selected_document or {}).get('name', '')
        ),
        'created_by': user['id'],
        'created_by_name': user.get('full_name') or '',
        'created_at': now(),
    }
    await db.schedule_versions.insert_one(version_doc)

    token = uuid.uuid4().hex
    doc = {'id': str(uuid.uuid4()), 'token': token, 'trial_id': body.trial_id, 'via': body.via,
           'recipients': body.recipients, 'created_by': user['id'], 'created_at': now(),
           'expires_at': now() + timedelta(days=7), 'views': 0,
           'message': (body.message or '').strip(),
           'document_id': body.document_id or None,
           'document_name': ((body.document_name or '').strip()
                             or (selected_document or {}).get('name', '')),
           'version_note': (body.version_note or '').strip(),
           'document': document_metadata,
           'version_id': version_id,
           'schedule_version': schedule_version,
           'visit_snapshot': visit_snapshot,
           'changed_visits': changed_visits,
           'site_ids': [network_site.get('id') or site.id
                        for site, _, network_site in linked_sites]}
    await db.shares.insert_one(doc)
    review_ids = []
    for site, reviewer, network_site in linked_sites:
        rid = str(uuid.uuid4())
        review = {
            'id': rid,
            'share_id': doc['id'],
            'trial_id': body.trial_id,
            'site_id': network_site.get('id') or site.id,
            'site_name': network_site.get('name') or site.name,
            'reviewer_id': reviewer.get('id') if reviewer else None,
            'reviewer_name': reviewer.get('full_name') if reviewer else '',
            'reviewer_email': reviewer.get('email') if reviewer else '',
            'status': 'pending' if reviewer else 'pending_assignment',
            'message': doc['message'],
            'document_id': doc['document_id'],
            'document_name': doc['document_name'] or f"{trial.get('protocol_id') or 'Trial'} Visit Schedule.pdf",
            'document': document_metadata,
            'version_note': doc['version_note'],
            'version_id': version_id,
            'schedule_version': schedule_version,
            'visit_snapshot': visit_snapshot,
            'changed_visits': changed_visits,
            'shared_by': user['id'],
            'shared_by_name': user.get('full_name') or '',
            'shared_by_org': user.get('organization') or '',
            'created_at': now(),
        }
        await db.schedule_reviews.insert_one(review)
        review_ids.append(rid)
        if reviewer:
            await db.notifications.insert_one({
                'id': str(uuid.uuid4()),
                'user_id': reviewer['id'],
                'title': f"Schedule review · {trial.get('protocol_id') or trial.get('title')}",
                'body': doc['message'] or f"{user.get('full_name', 'Sponsor')} shared a visit schedule for review.",
                'kind': 'schedule',
                'trial_id': body.trial_id,
                'schedule_review_id': rid,
                'read': False,
                'created_at': now(),
            })
    if linked_sites:
        await _refresh_trial_schedule_status(body.trial_id)
    await write_audit(user, 'schedule.share',
                      f"Shared schedule for {trial.get('protocol_id') or body.trial_id}",
                      target_id=doc['id'], trial_id=body.trial_id,
                      delivery=body.via, recipient_count=len(body.recipients),
                      site_count=len(linked_sites), review_ids=review_ids,
                      schedule_version=schedule_version,
                      changed_visit_count=len(changed_visits))
    base = os.environ.get('PUBLIC_APP_URL', 'https://my-trial-board.app')
    return {
        **serialize(doc),
        'review_ids': review_ids,
        'share_link': f'{base}/s/{token}',
        'pdf_link': f'/api/shares/{token}/schedule.pdf',
    }

@api.get('/shares/{token}/schedule.pdf')
async def share_pdf(token: str):
    from fastapi.responses import Response as FastResp
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors as rcolors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    import io
    s = await db.shares.find_one({'token': token})
    if not s: raise HTTPException(404, 'Share not found')
    if s.get('expires_at') and s['expires_at'].replace(tzinfo=timezone.utc) < now():
        raise HTTPException(410, 'Share link expired')
    await db.shares.update_one({'token': token}, {'$inc': {'views': 1}})
    trial = await db.trials.find_one({'id': s['trial_id']}, {'_id': 0}) or {}
    visits = s.get('visit_snapshot')
    if visits is None:
        visits = await db.visits.find(
            {'trial_id': s['trial_id']}, {'_id': 0},
        ).sort('visit_number', 1).to_list(200)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"Visit Schedule · {trial.get('protocol_id', '')}")
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{trial.get('protocol_id', 'Trial')} — Visit Schedule</b>", styles['Title']),
        Paragraph(trial.get('title', ''), styles['Heading3']),
        Paragraph(f"Phase: {trial.get('phase', '')} · Condition: {trial.get('condition', '')}", styles['Normal']),
        Spacer(1, 16),
    ]
    rows = [['#', 'Visit name', 'Protocol timing', 'Window', 'Activities']]
    for v in visits:
        label = str(v.get('source_day_label') or '').strip()
        if not label:
            offset = v.get('day_offset')
            if offset is None:
                label = 'Undated / manual review'
            elif offset == 0:
                label = 'Baseline'
            else:
                label = f"Baseline {offset:+d} days"
            if v.get('hour_offset') is not None:
                hour = float(v['hour_offset'])
                label = f"Hour {hour:g}" if v.get('hour_offset_basis') == 'absolute' else (
                    f"{label}, {hour:+g}h")
        before = v.get('window_before')
        after = v.get('window_after')
        if before is not None or after is not None:
            symmetric = int(v.get('window_days') or 0)
            window_label = (
                f"-{symmetric if before is None else before}/"
                f"+{symmetric if after is None else after}d")
        else:
            window_label = (
                f"±{v['window_days']}d" if v.get('window_days') is not None else '-')
        if v.get('day_end') is not None and not v.get('source_day_label'):
            label += f" to baseline {int(v['day_end']):+d} days"
        if v.get('hour_end') is not None and v.get('source_day_label'):
            label += f" (through Hour {float(v['hour_end']):g})"
        rows.append([v.get('visit_number'), v.get('name') or '', label,
                     window_label,
                     ', '.join((v.get('activities') or [])[:3])])
    t = Table(rows, repeatRows=1, colWidths=[28, 140, 60, 50, 200])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), rcolors.HexColor('#A6213F')),
        ('TEXTCOLOR', (0, 0), (-1, 0), rcolors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('GRID', (0, 0), (-1, -1), 0.5, rcolors.HexColor('#E6D6C5')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [rcolors.HexColor('#FBF2E8'), rcolors.white]),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(t)
    doc.build(story)
    return FastResp(content=buf.getvalue(), media_type='application/pdf', headers={'Content-Disposition': f'inline; filename="schedule-{token[:8]}.pdf"'})

# ── User preferences ──────────────────────────────────────────────────────
@api.get('/preferences')
async def get_prefs(user=Depends(current_user)):
    # What the server does when a setting was never changed (notify_service reads the same defaults).
    defaults = {'notifications_email': True, 'notifications_push': True, 'language': 'en',
                'visit_push': True, 'visit_email': False, 'visit_remind_days': brief_notices.VISIT_WEEK_DAYS,
                'med_push': True, 'trial_updates': True, 'pi_messages': True, 'system_notifs': True,
                'calendar_default_view': 'month', 'week_start': 'sunday'}
    p = {**defaults, **(await db.preferences.find_one({'user_id': user['id']}, {'_id': 0}) or {}), 'user_id': user['id']}
    return p

@api.patch('/preferences')
async def patch_prefs(body: dict, user=Depends(current_user)):
    # Every key here is read somewhere (2026-12-22): notify_service (push/email per kind of notice), the reminder
    # worker (visit_remind_days) and the calendars (view, week start). med_push only for app versions before 2026-12-24,
    # which still had medicine alarms.
    # SMS switches were removed: SMS needs a DLT-approved template per message and only the OTP one exists.
    allow = {
        'notifications_email', 'notifications_push', 'language',
        'visit_push', 'visit_email', 'visit_remind_days',
        'med_push', 'trial_updates', 'pi_messages', 'system_notifs',
        'calendar_default_view', 'week_start',
    }
    upd = {k: v for k, v in body.items() if k in allow}
    if 'visit_remind_days' in upd and not (isinstance(upd['visit_remind_days'], int)
                                           and 2 <= upd['visit_remind_days'] <= 14):
        raise HTTPException(422, 'visit_remind_days must be a whole number of days from 2 to 14')
    if 'calendar_default_view' in upd and upd['calendar_default_view'] not in ('day', 'week', 'month'):
        raise HTTPException(422, 'calendar_default_view must be day, week or month')
    if 'week_start' in upd and upd['week_start'] not in ('sunday', 'monday'):
        raise HTTPException(422, 'week_start must be sunday or monday')
    await db.preferences.update_one({'user_id': user['id']}, {'$set': upd, '$setOnInsert': {'user_id': user['id']}}, upsert=True)
    return {'ok': True, **upd}

# ── Push notification token registration (Expo push, 2026-12-21: push_service / notify_service) ─
@api.post('/push/register')
async def register_push(body: dict, user=Depends(current_user)):
    """The phone's Expo push token, platform and time zone. A token belongs to one account at a time: signing in
    as someone else on the same phone moves it, so pushes never reach the previous person."""
    import push_service
    token = str(body.get('token') or '').strip()
    if not token: raise HTTPException(400, 'Token required')
    if not push_service.valid_token(token): raise HTTPException(422, 'Not an Expo push token')
    await db.push_tokens.delete_many({'token': token, 'user_id': {'$ne': user['id']}})
    await db.push_tokens.update_one({'user_id': user['id'], 'token': token}, {'$set': {'platform': str(body.get('platform') or 'unknown')[:20], 'updated_at': now()}, '$setOnInsert': {'created_at': now()}}, upsert=True)
    tz = str(body.get('timezone') or '').strip()
    if tz and notify_service.zone(tz).key == tz:
        await db.users.update_one({'id': user['id']}, {'$set': {'timezone': tz}})
    return {'ok': True}


@api.post('/push/unregister')
async def unregister_push(body: dict, user=Depends(current_user)):
    """Sign-out: this phone stops receiving this account's pushes."""
    token = str(body.get('token') or '').strip()
    if token:
        await db.push_tokens.delete_many({'user_id': user['id'], 'token': token})
    return {'ok': True}

def _deidentify_audit_row(row: dict, patient: Optional[dict]) -> dict:
    """Return a sponsor-safe copy of an audit row.

    A sponsor/CRO may audit its own trials but must NEVER see patient PII. We
    (1) drop any direct PII columns, (2) scrub the patient's identifiers out of
    the free-text `detail` and `user_name` (a patient-actor row carries the
    patient's own name), replacing them with a trial-level subject label, and
    (3) relabel a patient actor's name outright. Fail-safe: even with no patient
    row resolved, direct PII columns and a patient-actor name are still stripped.
    """
    row = dict(row)
    for k in ('changes', 'before', 'diff', 'private_title', 'ip', 'device'):
        row.pop(k, None)
    if not patient and re.match(r'(patient|invitation|medication|visit_instance)\.', row.get('action') or ''):
        # Nobody to scrub by (an invitation has no patient record yet), and older rows name the patient in the text.
        row['detail'] = audit_trail.title_of(row['action'])
    for k in ('full_name', 'email', 'phone', 'dob', 'patient_name'):
        row.pop(k, None)
    label = 'Subject'
    pii = []
    if patient:
        label = (patient.get('subject_id') or patient.get('avatar_initials')
                 or 'Subject')
        row['subject_label'] = label
        pii = [patient.get('full_name'), patient.get('email'),
               patient.get('phone'), patient.get('dob')]
    for field in ('detail', 'user_name'):
        val = row.get(field)
        if isinstance(val, str):
            for pv in pii:
                if pv:
                    val = val.replace(str(pv), label)
            row[field] = val
    if row.get('role') == 'patient':           # actor's own name must not leak
        row['user_name'] = label
    row['deidentified'] = True
    return row


async def _scope_audit_logs(user: dict, rows: list) -> list:
    """Fail-closed row-level scoping of audit entries for the calling role.

    patient  → own actions, or rows whose subject is their own patient record.
    pi/crc   → own action rows + rows referencing a patient/trial they own
               (reuses _can_access_patient / _pi_owns_trial — never cross-site).
    sponsor/cro → rows for a trial in their org, DE-IDENTIFIED.
    admin    → unrestricted.
    any other role → nothing.
    """
    role = user['role']
    if role == 'admin':
        return rows
    if role == 'patient':
        mine = {p['id'] for p in await _own_patient_records(user)}
        return [r for r in rows
                if r.get('user_id') == user['id'] or r.get('patient_id') in mine]
    if role not in ('pi', 'crc', 'sponsor', 'cro', 'smo', 'site'):
        return []

    pcache: Dict[str, Optional[dict]] = {}
    tcache: Dict[str, bool] = {}

    async def _patient(pid):
        if pid not in pcache:
            pcache[pid] = await db.patients.find_one({'id': pid}, {'_id': 0})
        return pcache[pid]

    async def _trial_ok(tid):
        if tid not in tcache:
            if user.get('org_admin'):
                tcache[tid] = await _trial_in_caller_org(user, tid)
            elif role in ('sponsor', 'cro'):
                trial = await db.trials.find_one({'id': tid}, {'_id': 0, 'created_by': 1})
                tcache[tid] = bool(trial) and trial.get('created_by') == user['id']
            else:                              # pi/crc: PI-ownership tie to trial
                trial = await db.trials.find_one({'id': tid}, {'_id': 0})
                tcache[tid] = bool(trial) and await _pi_owns_trial(user, trial)
        return tcache[tid]

    out = []
    for r in rows:
        pid, tid = r.get('patient_id'), r.get('trial_id')
        patient = await _patient(pid) if pid else None
        # Organisation admins also receive account-level activity from their
        # organisation; non-admins remain restricted to an assigned trial.
        allowed = bool(user.get('org_admin') and (r.get('org') or '').strip()
                       == (user.get('organization') or '').strip())
        subject = patient
        if user.get('org_admin') and role not in ('sponsor', 'cro'):
            # As in the Audit Trail screens: an administrator follows their staff; what names a patient is for the
            # people who treat them, and a patient's own sign-ins and changes are not staff activity.
            if subject is None and r.get('target_id') and (r.get('action') or '') in audit_trail.PATIENT_TARGET:
                subject = await _patient(r['target_id'])
            treats = role in ('pi', 'crc') and subject is not None and await _can_access_patient(user, subject)
            if r.get('role') == 'patient' and not treats:
                continue
            if allowed and not treats and r.get('user_id') != user['id'] and (
                    subject is not None or audit_trail.area_of(r.get('action') or '') == 'patients'
                    or re.match(r'(invitation|conversation)\.', r.get('action') or '')):
                out.append({**_deidentify_audit_row(r, subject), 'detail': audit_trail.title_of(r.get('action') or '')})
                continue
        if not allowed:
            allowed = r.get('user_id') == user['id'] and bool(tid)
        if not allowed and patient is not None:
            allowed = await _can_access_patient(user, patient)
        if not allowed and tid:
            allowed = await _trial_ok(tid)
        if not allowed:
            continue
        if role in ('sponsor', 'cro'):
            # Resolve the subject for scrubbing even when the writer linked the
            # patient only via target_id (e.g. patient.enroll) — a sponsor's
            # free-text detail must never carry a patient name.
            scrub = patient
            if scrub is None and r.get('target_id'):
                scrub = await _patient(r['target_id'])
            out.append(_deidentify_audit_row(r, scrub))
        else:
            out.append(r)
    return out


@api.get('/audit-logs')
async def list_audit(category: Optional[str] = None,
                     from_: Optional[str] = Query(None, alias='from'),
                     to: Optional[str] = Query(None, alias='to'),
                     user=Depends(current_user)):
    """Role-scoped audit trail. Open to every authenticated role; the returned
    rows are scoped fail-closed per role (see _scope_audit_logs) so no caller
    can read another tenant's / site's activity, and a sponsor's view is
    de-identified. ?category= is an exact match; ?from=&to= are inclusive
    YYYY-MM-DD timestamp bounds (same parse + range guard as the calendar)."""
    f = _parse_ymd(from_, 'from')
    t = _parse_ymd(to, 'to')
    if f is not None and t is not None and t < f:
        raise HTTPException(400, 'to must be on or after from')

    q: Dict = {}
    if category:
        q['category'] = category
    if f is not None or t is not None:
        rng: Dict = {}
        if f is not None:
            rng['$gte'] = datetime(f.year, f.month, f.day, tzinfo=timezone.utc)
        if t is not None:
            rng['$lt'] = datetime(t.year, t.month, t.day,
                                  tzinfo=timezone.utc) + timedelta(days=1)
        q['created_at'] = rng

    # Read on until 200 rows this caller may see are found: before 2026-12-22 only the newest 500 rows of everyone
    # were looked at, so a busy day elsewhere emptied the list.
    scoped: list = []
    cursor = db.audit_logs.find(q, {'_id': 0}).sort('created_at', -1).limit(20000)
    while len(scoped) < 200 and (rows := await cursor.to_list(1000)):
        scoped += await _scope_audit_logs(user, rows)
    return scoped[:200]

# ── App content (config / FAQ / legal) — DB-backed, lazily seeded ─────────────
# So the app never ships hardcoded copy: these come from the DB and can be edited
# there. Each getter upserts a sensible default the first time it's requested.
DEFAULT_APP_CONFIG = {
    'key': 'app_config',
    'version': '1.0.0',
    'copyright': f'© {now().year} MTB Health Technologies',
    'support_email': 'support@mytrialboard.app',
    'support_phone': '1800-123-4567',
    'support_hours': 'Mon – Fri, 9:00 AM – 6:00 PM',
}
DEFAULT_FAQ = [
    {'order': 1, 'q': 'How do I view my upcoming visit?', 'a': 'Open My Trial from the dashboard — your next visit is highlighted at the top.'},
    {'order': 2, 'q': 'What if I miss a visit?', 'a': 'Contact your research team immediately via the Chat section in the app.'},
    {'order': 3, 'q': 'How do I contact my research team?', 'a': 'Use the Chat icon to message your PI or CRC directly.'},
    {'order': 4, 'q': 'Can I change my phone number?', 'a': 'Yes — Profile & Settings → Edit Profile. Changing it requires OTP verification.'},
]
RETIRED_FAQ = {'How are medication reminders set?'}   # still stored in older databases; the app has no medicine alarms now
# Help & Support questions for people who work on trials (the list above is written for patients).
STAFF_FAQ = {
    'staff': [
        {'q': 'How do I add a patient?', 'a': 'Open the trial from My Trials and tap Add Patient.'},
        {'q': 'How do I update a visit?', 'a': 'Open the patient, tap the visit, choose what happened and save.'},
        {'q': 'How do I share a trial with my team?', 'a': 'PIs and organization admins: on your profile page tap Trial Access, then Share next to the trial, and pick the people.'},
        {'q': 'How do I download a report?', 'a': 'On your profile page tap Reports, choose a report, pick the trials and dates, then tap Generate.'},
        {'q': 'How do I change my phone number or email?', 'a': 'On your profile page tap Edit Profile. We send a code to the new number or email to check it is yours.'},
    ],
    'sponsor': [
        {'q': 'How do I add a trial?', 'a': 'On the dashboard tap Add Trial and follow the steps.'},
        {'q': 'How do I download a report?', 'a': 'On your profile page tap Reports, choose a report, pick the trials and dates, then tap Generate.'},
        {'q': 'How do I change my organization details?', 'a': 'On your profile page tap Organization Details and send a request. Our team checks it before anything changes.'},
        {'q': 'How do I change my phone number or email?', 'a': 'On your profile page tap Edit Profile. We send a code to the new number or email to check it is yours.'},
    ],
}
DEFAULT_LEGAL = {
    'terms': {
        'key': 'terms', 'version': '2.1', 'effective_date': '01 Jan 2025',
        'blocks': [
            {'heading': '1. Use of Application', 'body': 'This app helps patients manage clinical-trial visit schedules, medication reminders, and communication with research teams.'},
            {'heading': '2. Privacy', 'body': 'Your personal health information is protected in accordance with applicable privacy laws including HIPAA and GDPR.'},
            {'heading': '3. Data Security', 'body': 'We use industry-standard security. All communications are encrypted using TLS 1.3.'},
            {'heading': '4. Medical Disclaimer', 'body': 'This app is informational only and does not replace professional medical advice. Always consult your healthcare provider.'},
            {'heading': '5. User Responsibilities', 'body': 'You are responsible for keeping your login credentials confidential and for all activity under your account.'},
        ],
    },
    'privacy': {
        'key': 'privacy', 'version': '2.1', 'effective_date': '01 Jan 2025',
        'blocks': [
            {'heading': 'Information We Collect', 'body': 'We collect information you provide including contact details, trial-relevant health information, and usage data.'},
            {'heading': 'How We Use Information', 'body': 'To manage your trial participation, send reminders, and facilitate communication with your research team.'},
            {'heading': 'Data Sharing', 'body': 'Shared only with your designated research team and the trial sponsor as required by your protocol.'},
            {'heading': 'Your Rights', 'body': 'You may access, correct, or request deletion of your personal data at any time via your research team.'},
        ],
    },
}

# The staff wording of the built-in terms, the same text sign-up shows. Used until an admin publishes a version.
STAFF_TERMS_BLOCKS = [
    {'heading': '1. Use of Application', 'body': 'This platform helps research teams manage clinical-trial visit schedules, patient records, and communication.'},
    {'heading': '2. Data Privacy & Compliance', 'body': 'All personal and clinical data is handled per applicable data-protection laws and used solely for clinical-trial management.'},
    {'heading': '3. Data Security', 'body': 'We use encryption at rest and in transit. You are responsible for keeping your credentials confidential.'},
    {'heading': '4. Audit & Compliance', 'body': 'All actions are logged for audit and may be shared with authorized regulators upon request.'},
]

@api.get('/app/config')
async def app_config():
    doc = await db.app_content.find_one({'key': 'app_config'}, {'_id': 0})
    if not doc:
        await db.app_content.update_one({'key': 'app_config'}, {'$setOnInsert': DEFAULT_APP_CONFIG}, upsert=True)
        doc = {k: v for k, v in DEFAULT_APP_CONFIG.items() if k != 'key'}
    doc.pop('key', None)
    return doc


@api.get('/support/contact')
async def support_contact():
    """Public contact data used by pre-auth Help & Support navigation."""
    config = await app_config()
    return {
        'name': 'MTB Platform Support',
        'email': config.get('support_email') or '',
        'phone': config.get('support_phone') or '',
        'hours': config.get('support_hours') or '',
        'channels': {
            'email': bool(config.get('support_email')),
            'phone': bool(config.get('support_phone')),
        },
    }


# ── Role-scoped report exports (approved profile → Reports section) ─────────
# Non-admin report generation. Every dataset is scoped through the caller's
# real trial relationships (_can_work_on_trial). A patient's name is written only
# for a PI/CRC who may open that patient; everyone else gets the study number.
ROLE_REPORT_ROLES = ('sponsor', 'cro', 'smo', 'site', 'pi', 'crc')

class RoleReportIn(BaseModel):
    type: Literal['enrolment-summary', 'visit-compliance', 'patient-status']
    format: Literal['pdf', 'xlsx'] = 'pdf'
    trial_ids: List[str] = []
    date_from: Optional[date] = None
    date_to: Optional[date] = None

async def _role_report_scope(user, trial_ids: Optional[List[str]] = None) -> list:
    trials = await db.trials.find({}, {'_id': 0}).to_list(None)
    scoped = [t for t in trials if await _can_work_on_trial(user, t)]
    if not trial_ids:
        return scoped
    allowed_ids = {trial['id'] for trial in scoped}
    requested_ids = set(trial_ids)
    if not requested_ids.issubset(allowed_ids):
        raise HTTPException(403, 'One or more selected trials are outside your access scope')
    return [trial for trial in scoped if trial['id'] in requested_ids]

def _report_date_in_range(value: Any, date_from: Optional[date], date_to: Optional[date]) -> bool:
    """Compare stored ISO/date/datetime values against an optional inclusive range."""
    if not date_from and not date_to:
        return True
    if isinstance(value, datetime):
        value = value.date()
    elif isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return False
    if not isinstance(value, date):
        return False
    return (date_from is None or value >= date_from) and (date_to is None or value <= date_to)

def _report_status(value: Any) -> str:
    return str(value or '').strip().replace('_', ' ').capitalize() or 'Not set'

async def _report_details(user, body: RoleReportIn) -> List[str]:
    """What the file covers and who made it, printed at its top."""
    trials = 'All trials' if not body.trial_ids else ', '.join(
        t.get('protocol_id') or t.get('title') or 'Untitled trial' for t in await _role_report_scope(user, body.trial_ids))
    day = lambda d: f'{d.day} {d:%b %Y}'
    dates = (f'{day(body.date_from)} to {day(body.date_to)}' if body.date_from and body.date_to
             else f'From {day(body.date_from)}' if body.date_from
             else f'Up to {day(body.date_to)}' if body.date_to else 'Any date')
    made = notify_service.local_now(user, now())
    return [f'Trials: {trials}',
            f"{'Visit dates' if body.type == 'visit-compliance' else 'Enrolment dates'}: {dates}",
            f"Made by {user.get('full_name') or user['role'].upper()} on {day(made)}, {made:%H:%M %Z}"]

async def _role_report_rows(user, rtype: str, trial_ids: Optional[List[str]] = None,
                            date_from: Optional[date] = None, date_to: Optional[date] = None):
    trials = await _role_report_scope(user, trial_ids)
    trial_ids = [t['id'] for t in trials]
    by_trial = {t['id']: t for t in trials}
    seen = await trial_access.patients_seen(db, user, trial_ids)
    patients = await db.patients.find(seen, {'_id': 0}).to_list(10000) if trial_ids else []
    if date_from or date_to:
        patients = [patient for patient in patients if _report_date_in_range(
            patient.get('enrolled_date'), date_from, date_to)]
    if rtype != 'visit-compliance':
        await _set_study_status(patients)
    if rtype == 'enrolment-summary':
        headers = ['Trial', 'Title', 'Trial status', 'Enrolled', 'Target', 'Patients by status']
        rows = []
        for t in trials:
            enrolled = [p for p in patients if p.get('trial_id') == t['id']]
            buckets: Dict[str, int] = {}
            for p in enrolled:
                key = _report_status(p.get('status'))
                buckets[key] = buckets.get(key, 0) + 1
            breakdown = ', '.join(f'{k}: {v}' for k, v in sorted(buckets.items())) or '—'
            rows.append([t.get('protocol_id') or t['id'], t.get('title') or '',
                         _report_status(t.get('status')), len(enrolled),
                         t.get('target_enrollment') if t.get('target_enrollment') is not None else '',
                         breakdown])
        return headers, rows

    if rtype == 'visit-compliance':
        headers = ['Trial', 'Title', 'All visits', 'Completed', 'Upcoming', 'Overdue', 'Missed']
        today = local_day.today().isoformat()
        instances = await db.visit_instances.find(
            {'trial_id': {'$in': trial_ids}, **({} if user['role'] not in trial_access.HOSPITAL_ROLES else
                                                {'patient_id': {'$in': await db.patients.distinct('id', seen)}})},
            {'_id': 0, 'trial_id': 1, 'status': 1, 'scheduled_date': 1},
        ).to_list(20000) if trial_ids else []
        if date_from or date_to:
            instances = [instance for instance in instances if _report_date_in_range(
                instance.get('scheduled_date'), date_from, date_to)]
        per: Dict[str, Dict[str, int]] = {}
        for inst in instances:
            tid = inst.get('trial_id')
            if tid not in by_trial:
                continue
            counts = per.setdefault(tid, {'total': 0, 'completed': 0,
                                          'upcoming': 0, 'overdue': 0, 'missed': 0})
            counts['total'] += 1
            status = (inst.get('status') or 'scheduled').lower()
            scheduled = str(inst.get('scheduled_date') or '')[:10]
            if status in ('completed', 'screen_pass', 'screen_fail'):
                counts['completed'] += 1
            elif status == 'missed':
                counts['missed'] += 1
            elif status in ('scheduled', 'upcoming'):
                if scheduled and scheduled < today:
                    counts['overdue'] += 1
                else:
                    counts['upcoming'] += 1
        # Protocol-brief patients: their worked-out schedules (a visit counts in
        # the date range by its date; undated visits only when no range is set).
        # Every brief patient of these trials (the enrolment-date filter above is
        # for patient lists; visits are filtered by their own dates).
        brief_patients = await db.patients.find(
            {**seen, 'brief': {'$ne': None}}, {'_id': 0},
        ).to_list(10000) if trial_ids else []
        if brief_patients:
            worked = await brief_routes.schedules_for(db, brief_patients, today)
            for p in brief_patients:
                if p['id'] not in worked:
                    continue
                result = worked[p['id']][1]
                if date_from or date_to:
                    result = {**result, 'visits': [
                        v for v in result.get('visits') or [] if v.get('date')
                        and _report_date_in_range(v['date'], date_from, date_to)]}
                counted = brief_service.visit_counts(result)
                counts = per.setdefault(p['trial_id'], {'total': 0, 'completed': 0,
                                                        'upcoming': 0, 'overdue': 0, 'missed': 0})
                for field in counts:
                    counts[field] += counted[field]
        rows = []
        for t in trials:
            counts = per.get(t['id'], {'total': 0, 'completed': 0,
                                       'upcoming': 0, 'overdue': 0, 'missed': 0})
            rows.append([t.get('protocol_id') or t['id'], t.get('title') or '',
                         counts['total'], counts['completed'], counts['upcoming'],
                         counts['overdue'], counts['missed']])
        return headers, rows

    # patient-status
    headers = ['Patient', 'Trial', 'Status', 'Enrolled on']
    rows = []
    for p in patients:
        trial = by_trial.get(p.get('trial_id')) or {}
        number = f"{p.get('subject_id') or 'SUBJ-' + (p.get('id') or '')[-3:]} ({p.get('avatar_initials', '')})"
        if user['role'] in ('sponsor', 'cro'):
            label = number
        elif user['role'] in ('pi', 'crc') and await _can_access_patient(user, p):
            label = p.get('full_name') or p.get('subject_id') or number
        else:
            label = p.get('subject_id') or number
        rows.append([label, trial.get('protocol_id') or trial.get('title') or '',
                     _report_status(p.get('status')), str(p.get('enrolled_date') or '')[:10]])
    rows.sort(key=lambda r: (str(r[1]), str(r[0])))
    return headers, rows

@api.post('/reports/generate')
async def role_generate_report(body: RoleReportIn,
                               user=Depends(require_roles(*ROLE_REPORT_ROLES))):
    if body.date_from and body.date_to and body.date_from > body.date_to:
        raise HTTPException(422, 'Start date must be on or before end date')
    headers, rows = await _role_report_rows(
        user, body.type, body.trial_ids, body.date_from, body.date_to)
    n = now()
    widths = {'enrolment-summary': [2, 5, 1.5, 1.2, 1.2, 3],
              'visit-compliance': [2, 5, 1.2, 1.3, 1.3, 1.2, 1.2], 'patient-status': [4, 3, 2, 2]}[body.type]
    data, content_type, extension = await asyncio.to_thread(
        role_report_files.build, body.format, body.type.replace('-', ' ').title(),
        await _report_details(user, body), headers, rows, widths)
    key = f'role-reports/{uuid.uuid4()}.{extension}'
    await file_storage.get_storage().save(key, data, content_type)
    doc = {
        'id': str(uuid.uuid4()), 'type': body.type,
        'name': f"{body.type}-{n.strftime('%Y%m%d-%H%M%S')}.{extension}",
        'format': extension, 'content_type': content_type,
        'key': key, 'size': len(data), 'rows': len(rows),
        'created_by': user['id'], 'created_by_name': user.get('full_name', ''),
        'role': user['role'], 'deidentified': user['role'] not in ('pi', 'crc'), 'names_checked': True,
        'trial_ids': body.trial_ids,
        'date_from': body.date_from.isoformat() if body.date_from else None,
        'date_to': body.date_to.isoformat() if body.date_to else None,
        'created_at': n,
    }
    await db.role_reports.insert_one(doc)
    await write_audit(user, 'report.generate',
                      f"Generated {body.type} {extension.upper()} report ({len(rows)} rows)",
                      target_id=doc['id'])
    return {**serialize(doc), 'download_url': f"/api/reports/{doc['id']}/download"}

@api.get('/reports/options')
async def role_report_options(user=Depends(require_roles(*ROLE_REPORT_ROLES))):
    """Trials the current user may include in a report filter."""
    trials = await _role_report_scope(user)
    return [
        {'id': trial['id'], 'label': trial.get('protocol_id') or trial.get('title') or 'Untitled trial'}
        for trial in sorted(trials, key=lambda row: (row.get('protocol_id') or row.get('title') or '').lower())
    ]

# Patient lists made before 2026-12-22 for anyone but a sponsor/CRO may name patients the reader cannot open.
_REPORT_NAMES_SAFE = {'$or': [{'type': {'$ne': 'patient-status'}}, {'deidentified': True}, {'names_checked': True}]}

@api.get('/reports/recent')
async def role_recent_reports(user=Depends(require_roles(*ROLE_REPORT_ROLES))):
    rows = await db.role_reports.find(
        {'created_by': user['id'], **_REPORT_NAMES_SAFE}, {'_id': 0}).sort('created_at', -1).to_list(20)
    for r in rows:
        r['download_url'] = f"/api/reports/{r['id']}/download"
    return rows

@api.get('/reports/{report_id}/download')
async def role_download_report(report_id: str,
                               user=Depends(require_roles(*ROLE_REPORT_ROLES))):
    rep = await db.role_reports.find_one({'id': report_id}, {'_id': 0})
    if not rep:
        raise HTTPException(404, 'Report not found')
    if rep.get('created_by') != user['id']:
        raise HTTPException(403, 'You can only download your own reports')
    if rep.get('type') == 'patient-status' and not (rep.get('deidentified') or rep.get('names_checked')):
        raise HTTPException(410, 'This report is from an older version. Please make it again.')
    from fastapi.responses import Response as FastResp
    try:
        data, _ct = await file_storage.get_storage().open(rep['key'])
    except FileNotFoundError:
        raise HTTPException(404, 'Report file is missing')
    await write_audit(user, 'report.download',
                      f"Downloaded report {rep.get('name')}", target_id=report_id)
    return FastResp(content=data, media_type=rep.get('content_type') or 'application/pdf',
                    headers={'Content-Disposition':
                             f"attachment; filename=\"{rep.get('name', 'report')}\""})


@api.get('/faq')
async def get_faq(audience: Optional[Literal['staff', 'sponsor']] = None):
    if audience:
        return STAFF_FAQ[audience]
    items = await db.faq.find({}, {'_id': 0}).sort('order', 1).to_list(100)
    if not items:
        await db.faq.insert_many([dict(x) for x in DEFAULT_FAQ])
        items = [{k: v for k, v in x.items()} for x in DEFAULT_FAQ]
    return [{'q': i['q'], 'a': i['a']} for i in items if i['q'] not in RETIRED_FAQ]

@api.get('/legal/{doc_type}')
async def get_legal(doc_type: str, audience: Optional[Literal['staff']] = None):
    if doc_type not in ('terms', 'privacy'):
        raise HTTPException(404, 'Unknown document')
    doc = await db.app_content.find_one({'key': doc_type}, {'_id': 0})
    if not doc:
        default = DEFAULT_LEGAL[doc_type]
        await db.app_content.update_one({'key': doc_type}, {'$setOnInsert': default}, upsert=True)
        doc = default
    blocks = doc['blocks']
    if audience == 'staff' and doc_type == 'terms' and blocks == DEFAULT_LEGAL['terms']['blocks']:
        blocks = STAFF_TERMS_BLOCKS
    return {'version': doc['version'], 'effective_date': doc['effective_date'], 'blocks': blocks}

@api.post('/legal/accept')
async def accept_legal(user=Depends(current_user)):
    n = now()
    await db.users.update_one({'id': user['id']}, {'$set': {'terms_accepted_at': n}})
    await write_audit(user, 'account.terms_accept', 'Accepted the terms', target_id=user['id'])
    return {'accepted_at': iso(n)}

# ── File uploads (storage abstraction — Task 5.1) ────────────────────────────
# Uploaded files may carry PHI, so download is scope-checked (never a public
# link on the local backend) and delete is owner/admin-only. Storage backend is
# pluggable (local disk now, S3-ready) via storage.get_storage().
FILE_MAX_BYTES = 10 * 1024 * 1024   # 10 MB
# extension -> (allowed content-types, magic-byte prefixes). Both the extension
# AND the declared content-type must be allowed, and the bytes must match the
# type's magic (defence-in-depth against a spoofed content-type / extension).
_ALLOWED_UPLOADS = {
    'pdf':  ({'application/pdf', 'application/octet-stream'}, (b'%PDF-',)),
    'png':  ({'image/png', 'application/octet-stream'}, (b'\x89PNG\r\n\x1a\n',)),
    'jpg':  ({'image/jpeg', 'application/octet-stream'}, (b'\xff\xd8\xff',)),
    'jpeg': ({'image/jpeg', 'application/octet-stream'}, (b'\xff\xd8\xff',)),
    'docx': ({'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
              'application/zip', 'application/octet-stream'}, (b'PK\x03\x04',)),
    # Voice-message recordings (Expo Audio records to .m4a on iOS/Android). ISO-BMFF
    # containers put their 'ftyp' box at offset 4, not offset 0, so this is checked
    # separately below rather than via the generic startswith(magics) scan.
    'm4a':  ({'audio/m4a', 'audio/mp4', 'audio/x-m4a', 'application/octet-stream'}, ()),
}
_FILE_SCOPE_TYPES = ('user', 'trial', 'ticket', 'conversation')


async def _caller_in_trial(user: dict, trial_id: Optional[str], *, work: bool = False) -> bool:
    """Whether the caller may read a trial's files, or (``work``) add to them. Same rules as the trial itself."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0}) if trial_id else None
    if not trial or user['role'] == 'patient':
        return False
    return await (_can_work_on_trial if work else _can_access_trial)(user, trial)


async def _file_access_allowed(user: dict, doc: dict) -> bool:
    """Scope gate for GET /api/files/{id}. Owner and admin always pass; otherwise
    the caller must satisfy the file's scope. Fail-closed (unknown scope → deny)."""
    if user['role'] == 'admin' or doc.get('owner_id') == user['id']:
        return True
    scope = doc.get('scope') or {}
    stype, sid = scope.get('type'), scope.get('id')
    if stype == 'user':
        return sid == user['id']
    if stype == 'trial':
        return await _caller_in_trial(user, sid)
    if stype == 'ticket':
        return False   # only owner/admin (handled above); no broad ticket access
    if stype == 'conversation':
        conv = await db.conversations.find_one({'id': sid}, {'_id': 0, 'participant_ids': 1})
        return bool(conv) and user['id'] in (conv.get('participant_ids') or [])
    return False


@api.post('/files')
async def upload_file(file: UploadFile = File(...),
                      scope_type: str = Form('user'),
                      scope_id: Optional[str] = Form(None),
                      user=Depends(current_user)):
    """Upload a file (any authenticated role). 10 MB cap; pdf/png/jpg/docx only
    (validated by extension AND content-type AND magic bytes). The blob is stored
    under a uuid key via the configured storage backend and indexed in `files`
    with a scope (default {type:'user', id: caller}). Returns
    {id, name, size, content_type, url} — url is the presigned link (S3) or the
    authenticated API GET path (local)."""
    name = (file.filename or '').strip() or 'file'
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    spec = _ALLOWED_UPLOADS.get(ext)
    if not spec:
        raise HTTPException(400, 'Unsupported file type (allowed: pdf, png, jpg, docx, m4a)')
    allowed_cts, magics = spec
    ctype = (file.content_type or '').lower().split(';')[0].strip()
    if ctype and ctype not in allowed_cts:
        raise HTTPException(400, 'Content-type does not match the file extension')

    data = await _read_upload_capped(file, FILE_MAX_BYTES, 'File is too large (max 10 MB)')
    if not data:
        raise HTTPException(400, 'The uploaded file is empty')
    magic_ok = (len(data) > 8 and data[4:8] == b'ftyp') if ext == 'm4a' else any(data.startswith(m) for m in magics)
    if not magic_ok:
        raise HTTPException(400, 'File contents do not match the declared type')

    stype = (scope_type or 'user').strip().lower()
    if stype not in _FILE_SCOPE_TYPES:
        raise HTTPException(400, 'Invalid scope type')
    # Default scope is {type:'user', id: caller}; a scope id is required for
    # trial/ticket/conversation scopes and defaults to the caller for a user scope.
    sid = (scope_id or '').strip() or user['id']
    scope = {'type': stype, 'id': sid}
    if stype == 'trial':
        trial = await db.trials.find_one({'id': sid}, {'_id': 0, 'id': 1})
        if not trial:
            raise HTTPException(404, 'Trial not found')
        if user['role'] != 'admin' and not await _caller_in_trial(user, sid, work=True):
            raise HTTPException(403, 'You do not have access to upload files to this trial')
    elif stype == 'conversation':
        await _require_conversation_member(sid, user['id'])
    elif stype == 'user' and sid != user['id'] and user['role'] != 'admin':
        raise HTTPException(403, 'You cannot upload files for another user')

    # Prefer the declared content-type; fall back to a canonical one per ext.
    stored_ct = ctype or next(iter(allowed_cts - {'application/octet-stream'}), 'application/octet-stream')
    key = str(uuid.uuid4())
    st = file_storage.get_storage()
    await st.save(key, data, stored_ct)
    doc = {
        'id': str(uuid.uuid4()), 'key': key, 'owner_id': user['id'],
        'scope': scope, 'name': name, 'content_type': stored_ct,
        'size': len(data), 'created_at': now(),
    }
    await db.files.insert_one(doc)
    await write_audit(user, 'file.upload',
                      f'Uploaded {name} ({len(data)} bytes, scope {stype})',
                      target_id=doc['id'])
    url = st.url(key) or f"/api/files/{doc['id']}"
    return {'id': doc['id'], 'name': name, 'size': len(data),
            'content_type': stored_ct, 'url': url}


@api.get('/files')
async def list_files(scope_type: str = Query(...),
                     scope_id: str = Query(...),
                     user=Depends(current_user)):
    """List metadata for files in one authorized scope.

    The response never exposes storage keys. Trial lists use the same access
    check as downloads and return persistent document metadata for trial
    summary/version-history screens.
    """
    stype = (scope_type or '').strip().lower()
    sid = (scope_id or '').strip()
    if stype not in _FILE_SCOPE_TYPES or not sid:
        raise HTTPException(400, 'Valid scope_type and scope_id are required')
    probe = {'owner_id': '', 'scope': {'type': stype, 'id': sid}}
    if not await _file_access_allowed(user, probe):
        raise HTTPException(403, 'You do not have access to this file scope')
    rows = await db.files.find(
        {'scope.type': stype, 'scope.id': sid}, {'_id': 0, 'key': 0}
    ).sort('created_at', -1).to_list(500)
    for row in rows:
        row['url'] = f"/api/files/{row['id']}"
    return rows


@api.get('/files/{file_id}')
async def download_file(file_id: str, user=Depends(current_user)):
    """Scope-checked download. Missing → 404; foreign scope → 403. Streams the
    bytes (local) or redirects to the presigned URL (S3)."""
    from fastapi.responses import Response as FastResp, RedirectResponse
    doc = await db.files.find_one({'id': file_id}, {'_id': 0})
    if not doc:
        raise HTTPException(404, 'File not found')
    if not await _file_access_allowed(user, doc):
        raise HTTPException(403, 'You do not have access to this file')
    st = file_storage.get_storage()
    presigned = st.url(doc['key'])
    if presigned:
        return RedirectResponse(presigned, status_code=307)
    try:
        data, _ct = await st.open(doc['key'])
    except FileNotFoundError:
        raise HTTPException(404, 'File blob is missing')
    name = doc.get('name', 'file').replace('"', '')
    return FastResp(
        content=data, media_type=doc.get('content_type', 'application/octet-stream'),
        headers={'Content-Disposition': f'inline; filename="{name}"'})


@api.delete('/files/{file_id}')
async def delete_file(file_id: str, user=Depends(current_user)):
    """Delete a file blob + its db doc. Owner or admin only (else 403)."""
    doc = await db.files.find_one({'id': file_id}, {'_id': 0})
    if not doc:
        raise HTTPException(404, 'File not found')
    if user['role'] != 'admin' and doc.get('owner_id') != user['id']:
        raise HTTPException(403, 'Only the owner or an admin can delete this file')
    try:
        await file_storage.get_storage().delete(doc['key'])
    except Exception as e:
        logging.warning('File blob delete failed for %s: %s', doc['key'], e)
    await db.files.delete_one({'id': file_id})
    await write_audit(user, 'file.delete', f"Deleted {doc.get('name', file_id)}",
                      target_id=file_id)
    return {'ok': True, 'id': file_id}


@api.get('/')
async def root(): return {'app': 'My Trial Board', 'status': 'ok'}

app.include_router(api)

# Replacement schedule APIs are isolated from the legacy Mongo visit scheduler.
# A PostgreSQL connection is opened only when an /api/uctsm endpoint is called.
from app.api.uctsm import create_uctsm_router       # noqa: E402

async def current_uctsm_user(user=Depends(current_user)):
    """Attach the authoritative organization UUID used for SQL tenant scoping."""
    organization = await find_organization_by_name(user.get('organization'))
    if not organization or not organization.get('id'):
        raise HTTPException(403, 'No organization context is available')
    return {**user, 'organization_id': organization['id']}

# --- P3: capability-based authorization for every UCTSM route ---------------
from app.authorization import catalog as authz_catalog          # noqa: E402
from app.authorization.grants import GrantRecord                 # noqa: E402
from app.authorization.guard import RouteAuthorizer              # noqa: E402
from app.authorization.policy import (                           # noqa: E402
    Grant as AuthzGrant, authorize as authz_authorize, may_grant as authz_may_grant,
)


class _MongoGrantStore:
    """Capability grants persisted in ``uctsm_capability_grants`` (operational
    Mongo). Read fresh on every request, so a revocation is effective on the
    next call. Only an authorised administrator writes here (see the grants API
    below); nothing a client sends, and nothing in a JWT, is a grant."""

    @staticmethod
    def _row(doc: dict) -> GrantRecord:
        return GrantRecord(
            id=doc['id'], organization_id=doc['organization_id'], user_id=doc['user_id'],
            capability=doc['capability'], trial_id=doc.get('trial_id'),
            granted_by=doc['granted_by'], reason=doc.get('reason', ''),
            created_at=doc['created_at'], revoked_at=doc.get('revoked_at'),
            revoked_by=doc.get('revoked_by'))

    async def active_for_user(self, user_id: str, organization_id: str):
        cursor = db.uctsm_capability_grants.find(
            {'user_id': user_id, 'organization_id': organization_id, 'revoked_at': None},
            {'_id': 0})
        return tuple([AuthzGrant(row['capability'], row.get('trial_id')) async for row in cursor])

    async def list_for_organization(self, organization_id: str):
        cursor = db.uctsm_capability_grants.find(
            {'organization_id': organization_id}, {'_id': 0}).sort('created_at', -1)
        return [self._row(row) async for row in cursor]

    async def add(self, *, organization_id, user_id, capability, trial_id, granted_by, reason):
        doc = {'id': str(uuid.uuid4()), 'organization_id': organization_id, 'user_id': user_id,
               'capability': capability, 'trial_id': trial_id, 'granted_by': granted_by,
               'reason': reason, 'created_at': now().isoformat(), 'revoked_at': None,
               'revoked_by': None}
        await db.uctsm_capability_grants.insert_one(dict(doc))
        return self._row(doc)

    async def revoke(self, grant_id, *, organization_id, revoked_by):
        doc = await db.uctsm_capability_grants.find_one_and_update(
            {'id': grant_id, 'organization_id': organization_id, 'revoked_at': None},
            {'$set': {'revoked_at': now().isoformat(), 'revoked_by': revoked_by}},
            projection={'_id': 0}, return_document=True)
        return self._row(doc) if doc else None


class _OperationalAccess:
    """The existing operational relationship rules, keyed by the operational ids
    that canonical trials/patients carry as ``external_*_id``."""

    async def can_access_trial(self, user: dict, external_trial_id: str) -> bool:
        trial = await db.trials.find_one({'id': external_trial_id}, {'_id': 0})
        return bool(trial and await _can_work_on_trial(user, trial))

    async def can_access_patient(self, user: dict, external_patient_id: str) -> bool:
        patient = await db.patients.find_one({'id': external_patient_id}, {'_id': 0})
        return bool(patient and await _can_access_patient(user, patient))

    async def is_own_patient_record(self, user: dict, external_patient_id: str) -> bool:
        patient = await db.patients.find_one(
            {'id': external_patient_id, 'user_id': user.get('id')}, {'_id': 0, 'id': 1})
        return patient is not None


async def _record_authorization_denial(record: dict) -> None:
    """Denials go to the operational audit log, outside any SQL/Mongo business
    transaction, so a rolled-back mutation cannot erase them. No PHI: canonical
    resource id, capability, reason code and policy version only."""
    await write_audit(
        {'id': record['actor_id'], 'role': record['role']}, 'authorization.denied',
        f"{record['capability']} denied ({record['reason_code']}) on {record['resource_kind']}",
        status='denied', target_id=record.get('resource_id') or '',
        capability=record['capability'], reason_code=record['reason_code'],
        policy_version=record['policy_version'], route=record['route'],
        method=record['method'], correlation_id=record['correlation_id'],
        resource_kind=record['resource_kind'], trial_id=record.get('trial_id'),
        organization_id=record['organization_id'])


uctsm_grant_store = _MongoGrantStore()
uctsm_authorizer = RouteAuthorizer(
    grants=uctsm_grant_store, access=_OperationalAccess(),
    denial_sink=_record_authorization_denial)

app.include_router(create_uctsm_router(current_uctsm_user, authorizer=uctsm_authorizer))

# The MongoDB UCTSM patient plane (P1-04). Answers 503 until UCTSM_MONGO_URL and
# UCTSM_MONGO_DB are set; it neither falls back to SQL nor enrols anyone.
from app.api.uctsm_mongo import create_uctsm_mongo_router   # noqa: E402


async def _provision_pilot_operational(user: dict, description: dict) -> None:
    """Record the synthetic pilot's OPERATIONAL relationship documents.

    The production relationship provider (``_OperationalAccess``) decides staff
    access from the operational ``trials``/``patients`` collections, keyed by the
    ``external_*_id`` that canonical records carry. A native pilot patient has no
    operational record until this runs, so the seeding user would otherwise be
    unable to reach it. These are ordinary, clearly synthetic operational documents
    with the seeding user as creator (and as assigned PI/CRC by role) - the normal
    relationship rules then apply unchanged. ``$setOnInsert`` keeps a re-seed from
    re-granting an assignment that was later revoked."""
    stamp = now().isoformat()
    actor = str(user.get('id') or '')
    role = str(user.get('role') or '')
    organization = (user.get('organization') or '').strip()
    external_trial = str(description['external_trial_id'])
    await db.trials.update_one({'id': external_trial}, {'$setOnInsert': {
        'protocol_id': description['protocol_number'],
        'study_title': 'MTB UCTSM synthetic pilot', 'sponsor_name': organization,
        'created_by': actor, 'status': 'active', 'synthetic': True, 'pilot': True,
        'created_at': stamp}}, upsert=True)
    for row in description['patients']:
        external = str(row['external_patient_id'])
        document = {
            'trial_id': external_trial, 'name': f"Pilot {row['patient_code']} (synthetic)",
            'patient_code': row['patient_code'], 'created_by': actor, 'synthetic': True,
            'pilot': True, 'created_at': stamp}
        if role == 'pi':
            document['pi_id'] = actor
        elif role == 'crc':
            document['crc_id'] = actor
        await db.patients.update_one({'id': external}, {'$setOnInsert': document}, upsert=True)


app.include_router(create_uctsm_mongo_router(
    current_uctsm_user, authorizer=uctsm_authorizer,
    operational_provisioner=_provision_pilot_operational))


async def _amendment_decider_still_authorised(decision, patient) -> bool:
    """The deferred-adoption worker's re-check (P6-05): does the person who DECIDED still hold
    ``amendment.adopt`` for this patient, today? A missing, suspended or deactivated account, a
    revoked grant or a lost operational assignment answers no, and the decision is settled as
    BLOCKED instead of being applied."""
    from app.authorization.policy import Relationship, ResourceContext, ResourceKind

    user = await db.users.find_one({'id': str(decision.actor_id)}, {'_id': 0})
    if not user or str(user.get('status') or '').strip().lower() in {
            'suspended', 'inactive', 'removed', 'deactivated', 'disabled'}:
        return False
    if not await uctsm_authorizer.access.can_access_patient(user, patient.external_patient_id or ''):
        return False
    principal = await _authz_principal(user)
    context = ResourceContext(
        kind=ResourceKind.PATIENT, organization_id=str(decision.organization_id),
        trial_id=str(decision.trial_id), relationship=Relationship.ASSIGNED,
        resource_id=patient.external_patient_id)
    return authz_authorize(principal, authz_catalog.Capability.AMENDMENT_ADOPT, context).allowed


def _amendment_worker_interval() -> int:
    """Seconds between deferred-adoption passes; 0 turns the worker off. Off unless the
    MongoDB patient plane is configured - it never falls back to anything else."""
    if not (os.environ.get('UCTSM_MONGO_URL') and os.environ.get('UCTSM_MONGO_DB')):
        return 0
    try:
        return int(os.environ.get('UCTSM_AMENDMENT_WORKER_INTERVAL_SEC', '300'))
    except ValueError:
        return 0


async def _authz_principal(user: dict):
    organization = await find_organization_by_name(user.get('organization'))
    organization_id = str((organization or {}).get('id') or '')
    return await uctsm_authorizer.principal({**user, 'organization_id': organization_id})


async def _require_uctsm_capability(user: dict, capability) -> None:
    """Capability check for the UCTSM entry points that live in ``server.py``
    (identity review, grants). Denials are audited like the router's."""
    principal = await _authz_principal(user)
    decision = authz_authorize(principal, capability)
    if decision.allowed:
        return
    await _record_authorization_denial({
        'actor_id': str(user.get('id') or ''), 'role': str(user.get('role') or ''),
        'organization_id': principal.organization_id, 'capability': str(capability),
        'reason_code': decision.reason_code, 'policy_version': decision.policy_version,
        'route': 'server', 'method': 'API', 'correlation_id': '', 'resource_kind': 'NONE',
        'resource_id': None, 'trial_id': None})
    raise HTTPException(
        403, 'You do not have permission to perform this action.',
        headers={'X-Authz-Reason': decision.reason_code, 'X-Authz-Capability': str(capability),
                 'X-Authz-Policy': decision.policy_version})


uctsm_authz = APIRouter(prefix='/api/uctsm/authorization', tags=['uctsm-authorization'])


class CapabilityGrantIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    user_id: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    trial_id: Optional[str] = None
    reason: str = Field(min_length=1)


@uctsm_authz.get('/me')
async def my_uctsm_capabilities(user=Depends(current_user)):
    """What the signed-in user may do, for the UI to show or hide actions. The
    server still enforces every route; this is informational."""
    principal = await _authz_principal(user)
    held = {}
    for capability in authz_catalog.Capability:
        decision = authz_authorize(principal, capability)
        if decision.allowed:
            held[capability.value] = decision.held_via
    return {'policy_version': authz_catalog.POLICY_VERSION,
            'matrix_status': authz_catalog.MATRIX_STATUS, 'capabilities': held,
            'trial_scoped_grants': [
                {'capability': grant.capability, 'trial_id': grant.trial_id}
                for grant in principal.grants if grant.trial_id]}


@uctsm_authz.get('/grants')
async def list_capability_grants(user=Depends(current_user)):
    await _require_uctsm_capability(user, authz_catalog.Capability.GRANTS_MANAGE)
    principal = await _authz_principal(user)
    rows = await uctsm_grant_store.list_for_organization(principal.organization_id)
    return {'policy_version': authz_catalog.POLICY_VERSION,
            'matrix_status': authz_catalog.MATRIX_STATUS,
            'items': [row.__dict__ | {'active': row.active} for row in rows]}


@uctsm_authz.post('/grants', status_code=201)
async def add_capability_grant(body: CapabilityGrantIn, user=Depends(current_user)):
    await _require_uctsm_capability(user, authz_catalog.Capability.GRANTS_MANAGE)
    principal = await _authz_principal(user)
    try:
        capability = authz_catalog.Capability(body.capability)
    except ValueError:
        raise HTTPException(422, 'Unknown capability')
    grantee = await db.users.find_one({'id': body.user_id}, {'_id': 0, 'organization': 1, 'id': 1, 'role': 1})
    grantee_org = await find_organization_by_name((grantee or {}).get('organization'))
    grantee_org_id = str((grantee_org or {}).get('id') or '')
    if not grantee or not grantee_org_id:
        raise HTTPException(404, 'User not found')
    allowed, reason = authz_may_grant(
        principal, capability, body.user_id, grantee_org_id,
        str((grantee or {}).get('role') or ''))
    if not allowed:
        # same answer for a foreign user as for a missing one
        raise HTTPException(
            404 if reason == 'GRANTEE_OUTSIDE_ORGANIZATION' else 403,
            'Not found' if reason == 'GRANTEE_OUTSIDE_ORGANIZATION'
            else 'This grant is not permitted.',
            headers=None if reason == 'GRANTEE_OUTSIDE_ORGANIZATION'
            else {'X-Authz-Reason': reason})
    record = await uctsm_grant_store.add(
        organization_id=principal.organization_id, user_id=body.user_id,
        capability=capability.value, trial_id=body.trial_id, granted_by=user['id'],
        reason=body.reason.strip())
    await write_audit(user, 'authorization.grant', f'{capability.value} -> {body.user_id}',
                      target_id=record.id, capability=capability.value,
                      policy_version=authz_catalog.POLICY_VERSION)
    return record.__dict__ | {'active': record.active}


@uctsm_authz.delete('/grants/{grant_id}')
async def revoke_capability_grant(grant_id: str, user=Depends(current_user)):
    await _require_uctsm_capability(user, authz_catalog.Capability.GRANTS_MANAGE)
    principal = await _authz_principal(user)
    record = await uctsm_grant_store.revoke(
        grant_id, organization_id=principal.organization_id, revoked_by=user['id'])
    if record is None:
        raise HTTPException(404, 'Grant not found')
    await write_audit(user, 'authorization.revoke', f'{record.capability} <- {record.user_id}',
                      target_id=record.id, capability=record.capability,
                      policy_version=authz_catalog.POLICY_VERSION)
    return record.__dict__ | {'active': record.active}


app.include_router(uctsm_authz)


async def _identity_reviewer(user: dict) -> bool:
    """P2 identity review is the ``protocol_identity.review`` capability: an
    organization admin (documented compatibility default) or an explicit grant.
    The old ``user['permissions']`` field has no protected writer and is no
    longer an authorization source."""
    if user.get('role') not in ('sponsor', 'cro', 'pi'):
        return False
    principal = await _authz_principal(user)
    return authz_authorize(
        principal, authz_catalog.Capability.PROTOCOL_IDENTITY_REVIEW).allowed

@app.middleware('http')
async def disable_legacy_schedule_authoring(request: Request, call_next):
    """Fail closed after cutover instead of silently invoking visit-gap logic."""
    if os.getenv('UCTSM_AUTHORITATIVE', '').strip().lower() in {'1', 'true', 'yes'}:
        path = request.url.path
        method = request.method.upper()
        legacy_authoring = (
            path.endswith('/extract-schedule')
            or path.endswith('/schedule-preview')
            or path.endswith('/schedule-definition')
            or path.startswith('/api/schedules/')
            or path.startswith('/api/schedule-reviews')
            or (path.startswith('/api/visits') and method in {'POST', 'PUT', 'PATCH', 'DELETE'})
        )
        if legacy_authoring and not path.startswith('/api/uctsm/'):
            from fastapi.responses import JSONResponse
            from app.observability.metrics import METRICS
            METRICS.legacy_blocked.inc(route=getattr(request.scope.get('route'), 'path', None) or 'unmatched')
            return JSONResponse(
                status_code=410,
                content={'detail': 'Legacy visit-gap scheduling is disabled; use /api/uctsm.'},
            )
    return await call_next(request)

# ── Admin + org-admin routers (Task 6.1) ─────────────────────────────────────
# Imported at the bottom on purpose: admin_routes/org_routes import helpers
# (db, write_audit, require_roles, …) back from this module, so they can only
# be imported once those names exist. Both routers carry their own /api/…
# prefixes and their own role gates (admin-only / org-admin-only).
import admin_routes                              # noqa: E402
import org_routes                                # noqa: E402
import remote_audit_routes                       # noqa: E402
import brief_service                             # noqa: E402
import brief_routes                              # noqa: E402  protocol brief + checked template (default engine)
import handover                                  # noqa: E402  the patients of a PI or CRC who leaves
import trial_access                              # noqa: E402  view-only shares of a trial
import notify_service                            # noqa: E402  in-app rows + phone pushes (2026-12-21)
import role_report_files
import brief_notices                             # noqa: E402  what to tell patients/PI/CRC about brief patients
app.include_router(admin_routes.router)
app.include_router(org_routes.router)
app.include_router(org_routes.trial_access_router)
app.include_router(org_routes.trial_share_router)
app.include_router(remote_audit_routes.router)


async def _trial_for(user: dict, trial_id: str, work: bool = True) -> dict:
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await (_can_work_on_trial if work else _can_access_trial)(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    return trial


async def _brief_notify(event: str, **kw) -> None:
    """Notices from the protocol-brief routes: S13/S14 when an analysis finishes, S15 when a trial's brief gets a new
    version, S10/S11 when staff save a patient's record (brief_notices.record_saved_notices)."""
    if event == 'job_finished':
        job = kw['job']
        uid, status, sha = job.get('user_id'), job.get('status'), job.get('sha')
        title = (((job.get('result') or {}).get('protocol') or {}).get('title')) or job.get('file_name') or 'Your protocol'
        route, params = '/(app)/sponsor/add-trial', {'draft': sha}
        if status == 'questions':
            n = len(job.get('questions') or [])
            await notify_service.deliver(
                db, uid, code='S13', title='Questions waiting',
                body=f"{title}: {n} question{'s' if n != 1 else ''} to answer before the schedule is written.",
                push_body='Your protocol analysis has questions waiting.', key=f"S13:{job['id']}:questions:{n}:{int(time.time() // 60)}",
                route=route, params=params)
        elif status == 'done':
            await notify_service.deliver(
                db, uid, code='S13', title='Protocol ready', body=f"{title}: the schedule is ready to review.",
                push_body='Your protocol analysis is ready to review.', key=f"S13:{job['id']}:done:{int(time.time() // 60)}",
                route=route, params=params)
            check = (((job.get('result') or {}).get('template') or {}).get('check')) or {}
            if check.get('passed') is False:
                report = check.get('report') or []
                n = sum(1 for line in report if str(line).upper().startswith('FAIL')) or len(report) or 1
                await notify_service.deliver(
                    db, uid, code='S14', title='Schedule needs review',
                    body=f"{title}: the schedule check found {n} problem{'s' if n != 1 else ''}.", push=False,
                    key=f"S14:{job['id']}:{int(time.time() // 60)}", route=route, params=params)
        elif status == 'failed':
            message = ((job.get('error') or {}).get('message')) or 'The analysis stopped.'
            await notify_service.deliver(
                db, uid, code='S13', title='Protocol reading stopped', body=f"{title}: {message}",
                push_body='Your protocol analysis stopped. Open the app for details.',
                key=f"S13:{job['id']}:failed:{int(time.time() // 60)}", route=route, params=params)
    elif event == 'brief_saved':
        trial = await db.trials.find_one({'id': kw['trial_id']}, {'_id': 0, 'protocol_id': 1, 'title': 1}) or {}
        protocol = trial.get('protocol_id') or trial.get('title') or 'A trial'
        older: Dict[str, int] = {}
        for p in await db.patients.find({'trial_id': kw['trial_id'], 'brief': {'$exists': True}},
                                        {'_id': 0, 'pi_id': 1, 'brief_version': 1}).to_list(5000):
            if p.get('pi_id') and int(p.get('brief_version') or 0) < kw['version']:
                older[p['pi_id']] = older.get(p['pi_id'], 0) + 1
        for pi_id, n in older.items():
            await notify_service.deliver(
                db, pi_id, code='S15', title='New schedule version',
                body=f"{protocol} schedule version {kw['version']} was saved. {n} of your patient{'s' if n != 1 else ''} "
                     f"stay{'s' if n == 1 else ''} on an earlier version.",
                push=False, key=f"S15:{kw['trial_id']}:{kw['version']}:{pi_id}", route='/(app)/clinical/my-trials')
    elif event == 'record_saved':
        patient, actor = kw['patient'], kw['user']
        today = date.fromisoformat(str(kw['today'])[:10])
        for n in brief_notices.record_saved_notices(kw['brief'], patient, kw['old'], kw['new'], kw['before'],
                                                    kw['after'], today=today, actor=actor):
            for uid in brief_notices.recipients(patient, n['to']):
                if uid == actor.get('id'):
                    continue                                    # the person who saved it already knows
                await notify_service.deliver_notice(db, n, uid, respect_quiet=False,
                                                    extra={'patient_id': patient['id'], 'trial_id': patient.get('trial_id')})


app.include_router(brief_routes.create_router(require_roles, current_user, db=db, trial_for=_trial_for,
                                              require_patient=_require_patient, audit=write_audit,
                                              notify=_brief_notify, may_add_trials=_may_add_trials))
app.include_router(audit_trail.create_router(
    current_user, db=db, find_org=find_organization_by_name, owned_trials=trial_access.owned_trials,
    can_access_patient=_can_access_patient, require_patient=_require_patient, audit=write_audit))
app.add_middleware(audit_trail.ClientInfoMiddleware)
app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"], expose_headers=["Retry-After", "X-Account-Closed"])
from app.observability.install import install as install_observability  # noqa: E402


def _readiness() -> dict:
    checks = {'process': True}
    if os.getenv('UCTSM_MONGO_URL'):
        try:
            from app.api.uctsm_mongo import get_plane_uow
            get_plane_uow()._client.admin.command('ping')
            checks['plane_mongo'] = True
        except Exception:
            checks['plane_mongo'] = False
    return checks


install_observability(app, readiness=_readiness)
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

async def _ensure_chat_indexes():
    try:
        await db.conversations.create_index([('participant_ids', 1), ('updated_at', -1), ('id', -1)])
        await db.conversations.create_index('id')
        await db.messages.create_index([('conversation_id', 1), ('created_at', -1), ('id', -1)])
        await db.messages.create_index([('conversation_id', 1), ('id', 1)])
        await db.users.create_index('id')
    except Exception:
        logging.exception('Could not initialize chat indexes')


async def _ensure_indexes():
    """Create indexes in the background so a slow/unreachable DB never blocks startup."""
    try:
        # Auto-expire abandoned/unverified registrations + throttle windows via TTL.
        await db.pending_registrations.create_index('expires_at', expireAfterSeconds=0)
        await db.trial_shares.create_index([('trial_id', 1), ('user_id', 1), ('organization', 1)], unique=True)
        await db.trial_shares.create_index('user_id')
        await db.site_file_reads.create_index('created_at', expireAfterSeconds=6 * 3600)
        await db.site_file_reads.create_index('id', unique=True)
        await db.pending_contact_changes.create_index('expires_at', expireAfterSeconds=0)
        await db.prelogin_support_requests.create_index('expires_at', expireAfterSeconds=0)
        await db.prelogin_support_requests.create_index('id', unique=True)
        await db.otp_throttle.create_index('expires_at', expireAfterSeconds=0)
        await db.public_api_throttle.create_index('expires_at', expireAfterSeconds=0)
        await db.refresh_tokens.create_index('token_hash', unique=True)
        await db.refresh_tokens.create_index('family_id')
        await db.refresh_tokens.create_index('expires_at', expireAfterSeconds=0)
        # Enforce unique emails at the DB layer (defence-in-depth vs. concurrent signups).
        await db.users.create_index(
            'email', unique=True,
            partialFilterExpression={'email': {'$type': 'string', '$gt': ''}},
        )
        # Per-patient visit instances are always fetched by patient.
        await db.visit_instances.create_index('patient_id')
        # Medications are fetched per patient; the dose upsert key is also
        # unique at the DB layer (defence-in-depth vs. concurrent logging).
        await db.medications.create_index('patient_id')
        await db.dose_logs.create_index(
            [('medication_id', 1), ('date', 1), ('time', 1)], unique=True)
        # Adherence (GET /api/adherence) scans dose_logs by patient.
        await db.dose_logs.create_index('patient_id')
        await db.organizations.create_index(
            'name_key', unique=True,
            partialFilterExpression={'name_key': {'$type': 'string', '$gt': ''}},
        )
        await db.organizations.create_index(
            'google_place_id', unique=True,
            partialFilterExpression={
                'google_place_id': {'$type': 'string', '$gt': ''}},
        )
    except Exception as e:
        logging.warning('Index setup deferred (DB unreachable or existing duplicates?): %s', e)
    try:
        await notify_service.ensure_indexes(db)
    except Exception as e:
        logging.warning('Notification index setup deferred: %s', e)

async def _ensure_admin_seed():
    """Guarantee the platform-admin account exists (admins cannot self-register,
    so a fresh database would otherwise have no way into the admin portal)."""
    try:
        await db.users.update_one(
            {'email': 'admin@mtb.app'},
            {'$setOnInsert': {
                'id': str(uuid.uuid4()), 'role': 'admin', 'full_name': 'Meera Nair',
                'organization': 'MTB Health Technologies', 'phone': '+91 98765 43210',
                'hashed_password': pwd_ctx.hash(SEED_PASSWORD),
                'security_question': '', 'security_answer_hash': '',
                'avatar_initials': 'MN', 'created_at': now(), 'is_online': False,
            }},
            upsert=True)
    except Exception as e:
        logging.warning('Admin seed deferred (DB unreachable?): %s', e)

async def _repair_organizations():
    """Older records: names with two spaces (their administrator could not manage them), names compared by the old
    rule, and hospitals typed at an SMO's sign-up that never became its sites. Changes nothing the second time."""
    async for row in db.organizations.find({'status': {'$ne': 'merged'}}, {'_id': 0}):
        try:
            name = ' '.join((row.get('name') or '').split())
            key = organization_name_key(name)
            if key and row.get('name_key') != key:
                await db.organizations.update_one({'id': row['id']}, {'$set': {'name_key': key}})
            if name and name != row['name']:
                await db.organizations.update_one({'id': row['id']}, {'$set': {'name': name}})
                await carry_organization_name(row, name)
        except DuplicateKeyError:
            logging.warning('Two organizations share one name; the platform admin can merge them: %s', row['id'])
    async for user in db.users.find({'organization': {'$regex': r'^\s|\s$|\s{2,}'}}, {'_id': 0, 'id': 1, 'organization': 1}):
        await db.users.update_one({'id': user['id']}, {'$set': {'organization': ' '.join(user['organization'].split())}})
    async for row in db.organizations.find({'type': 'smo', 'signup_sites_added': {'$ne': True}}, {'_id': 0}):
        owner = await db.users.find_one({'organization': row['name'], 'profile.hospitals.0': {'$exists': True}}, {'_id': 0},
                                        sort=[('created_at', 1)])
        if owner:
            await _add_signup_sites(row, owner)


async def _migrate_organization_ownership():
    """Give pre-existing organizations an owner without changing dashboards."""
    try:
        await _repair_organizations()
    except Exception as e:
        logging.warning('Organization repair deferred (DB unreachable?): %s', e)
    try:
        organizations = await db.organizations.find(
            {'status': {'$ne': 'merged'}}, {'_id': 0}).to_list(5000)
        for organization in organizations:
            name = (organization.get('name') or '').strip()
            if not name:
                continue
            existing_admin = await db.users.find_one({
                'organization': name,
                'org_admin': True,
                'role': {'$ne': 'patient'},
                'status': {'$nin': NOT_WORKING},
            })
            if existing_admin:
                continue
            owner = await db.users.find_one(
                {
                    'organization': name,
                    'role': {'$nin': ['patient', 'admin']},
                    'status': {'$nin': NOT_WORKING},
                },
                {'_id': 0},
                sort=[('created_at', 1)],
            )
            if not owner:
                continue
            result = await db.users.update_one(
                {'id': owner['id'], 'org_admin': {'$ne': True}},
                {'$set': {'org_admin': True}},
            )
            if result.modified_count:
                await write_audit(
                    owner, 'organization.owner_backfill',
                    f'Assigned original registrant as administrator of "{name}"',
                    target_id=organization['id'], org_id=organization['id'])
    except Exception as e:
        logging.warning(
            'Organization ownership migration deferred (DB unreachable?): %s', e)

@app.on_event('startup')
async def startup():
    if ON_RENDER:
        access_secret = os.environ.get('JWT_SECRET', '').strip()
        refresh_secret = os.environ.get('JWT_REFRESH_SECRET', '').strip()
        if min(len(access_secret), len(refresh_secret)) < 32 or access_secret == refresh_secret:
            raise RuntimeError('Set separate JWT_SECRET and JWT_REFRESH_SECRET values of at least 32 characters on Render')
    if DEV_OTP_MODE:
        logging.warning('⚠️  DEV_OTP_MODE is ON — fixed OTP "%s" accepted for unconfigured channels. NEVER enable in production.', DEV_OTP_CODE)
    # Fire-and-forget: don't await, so the API serves immediately even if Atlas is down.
    manager.start(os.environ.get('CHAT_REDIS_URL'), f'mtb:{DB_NAME}:chat:v1')
    asyncio.create_task(_ensure_chat_indexes())
    asyncio.create_task(audit_trail.ensure_indexes(db))
    asyncio.create_task(_ensure_indexes())
    # Backfill visit_instances for pre-existing patients (idempotent; logs on failure).
    asyncio.create_task(_migrate_visit_instances())
    if not ON_RENDER:
        asyncio.create_task(_ensure_admin_seed())
    # Existing owners keep their normal dashboard and gain the admin-entry card.
    asyncio.create_task(_migrate_organization_ownership())
    # Deliver due scheduled broadcasts exactly once (idempotent claim + fan-out).
    asyncio.create_task(admin_routes.broadcast_worker_loop())
    # Doc s15: turn the schedule projection into actual in-app reminders.
    asyncio.create_task(reminder_worker_loop())

    # P6: apply deferred amendment adoptions at their approved point (plane configured only).
    from app.api.uctsm_amendment_worker import amendment_worker_loop
    from app.api.uctsm_mongo import get_plane_uow
    asyncio.create_task(amendment_worker_loop(
        get_plane_uow, _amendment_decider_still_authorised,
        interval_seconds=_amendment_worker_interval()))

@app.on_event('shutdown')
async def shutdown():
    await manager.stop()
    client.close()