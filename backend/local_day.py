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


def zone(name) -> ZoneInfo | None:
    try:
        return ZoneInfo(str(name)) if name and len(str(name)) < 64 else None
    except Exception:                       # unknown or malformed name
        return None


def begin(name):
    """The time zone of the request that starts now; ``end`` takes the answer."""
    return _zone.set(zone(name))


def end(token) -> None:
    _zone.reset(token)


def fallback(name) -> None:
    """Used when the request itself did not say (an older app)."""
    if name and _zone.get() is None:
        _zone.set(zone(name))


def today() -> date:
    return datetime.now(_zone.get() or timezone.utc).date()


def start_of_today() -> datetime:
    """Today as visit days are stored: midnight UTC of that date."""
    day = today()
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
