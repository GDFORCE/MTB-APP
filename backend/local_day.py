"""Which day it is for the person using the app.

The server's clock is UTC, so in India it is still "yesterday" there until 5:30 in the morning. The app sends its time zone
with every request (``X-MTB-Timezone``, read by ``audit_trail.ClientInfoMiddleware``); without it the zone the person's phone
registered for push is used (``server.current_user``), then UTC. Background workers have no request and use UTC here; they
work out each person's own day themselves (``notify_service.local_now``)."""
from contextvars import ContextVar
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

HEADER = "x-mtb-timezone"
_zone: ContextVar = ContextVar("caller_zone", default=None)
_hospital: ContextVar = ContextVar("own_hospital", default=None)   # the zone of the caller's one hospital (hospital_days.py)
_of: ContextVar = ContextVar("zones_of_patients", default=None)    # {patient id: zone}, where several hospitals are read
_moved: ContextVar = ContextVar("moved_day", default=None)      # a tester's own day, on a test system only (system_info.py)


def zone(name) -> ZoneInfo | None:
    try:
        return ZoneInfo(str(name)) if name and len(str(name)) < 64 else None
    except Exception:                       # unknown or malformed name
        return None


def begin(name):
    """The time zone of the request that starts now; ``end`` takes the answer."""
    _moved.set(None)
    _hospital.set(None)
    _of.set(None)
    return _zone.set(zone(name))


def end(token) -> None:
    _moved.set(None)
    _hospital.set(None)
    _of.set(None)
    _zone.reset(token)


def move(day: date) -> None:
    _moved.set(day)


def today_in(zone_: ZoneInfo) -> date:
    return _moved.get() or datetime.now(zone_).date()


def at_hospital(zone_: ZoneInfo | None) -> None:
    """``server.current_user``: visits of this person all follow one hospital's clock, whatever their phone says."""
    _hospital.set(zone_)


def know(zones: dict) -> None:
    _of.set({**(_of.get() or {}), **zones})


def fallback(name) -> None:
    """Used when the request itself did not say (an older app)."""
    if name and _zone.get() is None:
        _zone.set(zone(name))


def now() -> datetime:
    """The caller's clock, for times printed for them (a report's "Made by ... on ...")."""
    return datetime.now(_zone.get() or timezone.utc)


def today() -> date:
    """The day visits are read on: the caller's hospital's, else their phone's."""
    return today_in(_hospital.get() or _zone.get() or timezone.utc)


def start_of_today() -> datetime:
    """Today as visit days are stored: midnight UTC of that date."""
    return _start(today())


def start_for(patient_id) -> datetime:
    """The same for one patient's visits: their hospital's day where it is known (``hospital_days.load``)."""
    zone_ = (_of.get() or {}).get(patient_id)
    return _start(today_in(zone_)) if zone_ else start_of_today()


def _start(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
