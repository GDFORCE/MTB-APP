"""Phone push notifications through Expo's push service (2026-12-21).

The app registers each phone's Expo push token (``POST /api/push/register``); the server sends here, Expo passes the
message to Google (Android) or Apple (iOS), and the phone shows it while the app is closed.

Kept synchronous and free of the database so it is testable on its own: ``send`` takes the messages and returns, per
message, whether Expo accepted it and whether the token is dead (the phone uninstalled the app or turned
notifications off), so the caller can drop that token.

Settings:
- ``PUSH_SEND`` (default ``1``): ``0`` turns sending off everywhere (local runs, tests); in-app notifications are
  unaffected.
- ``EXPO_ACCESS_TOKEN`` (optional): only needed when the Expo project has "enhanced push security" turned on.
- ``EXPO_PUSH_URL`` (optional): Expo's send endpoint, overridable for tests.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any, Callable, Iterable, Optional

EXPO_PUSH_URL = os.getenv("EXPO_PUSH_URL", "https://exp.host/--/api/v2/push/send")
#: Expo accepts at most 100 messages per request.
BATCH = 100
TOKEN_RE = re.compile(r"^(ExponentPushToken|ExpoPushToken)\[[^\]]+\]$")

log = logging.getLogger(__name__)


def enabled(env=os.environ) -> bool:
    return str(env.get("PUSH_SEND", "1")).strip().lower() not in ("0", "false", "no", "off")


def valid_token(token: Any) -> bool:
    return isinstance(token, str) and bool(TOKEN_RE.match(token.strip()))


def message(token: str, title: str, body: str, data: Optional[dict] = None, *, high: bool = False,
            channel: str = "default") -> dict:
    """One Expo push message. ``channel`` is the Android notification channel the app creates (default / urgent)."""
    return {"to": token, "title": title[:120], "body": body[:240], "data": data or {}, "sound": "default",
            "priority": "high" if high else "default", "channelId": channel}


def _post(messages: list[dict], timeout: float) -> list[dict]:
    import requests

    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if os.getenv("EXPO_ACCESS_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['EXPO_ACCESS_TOKEN']}"
    response = requests.post(EXPO_PUSH_URL, json=messages, headers=headers, timeout=timeout)
    response.raise_for_status()
    return (response.json() or {}).get("data") or []


def send(messages: Iterable[dict], *, post: Optional[Callable[[list[dict], float], list[dict]]] = None,
         timeout: float = 10.0) -> list[dict]:
    """Send ``messages``; one outcome per message, in order: ``{"token", "ok", "dead", "error"}``.

    A request that fails as a whole (network, Expo down) marks every message in it not ok and not dead, so no token
    is dropped for a server-side problem. Never raises."""
    messages = list(messages)
    post = post or _post
    out: list[dict] = []
    for start in range(0, len(messages), BATCH):
        chunk = messages[start:start + BATCH]
        try:
            tickets = post(chunk, timeout)
        except Exception as error:  # noqa: BLE001 - a push failure never breaks the caller
            log.warning("Expo push request failed: %s", error)
            out += [{"token": m["to"], "ok": False, "dead": False, "error": str(error)[:200]} for m in chunk]
            continue
        for i, m in enumerate(chunk):
            ticket = tickets[i] if i < len(tickets) and isinstance(tickets[i], dict) else {}
            if ticket.get("status") == "ok":
                out.append({"token": m["to"], "ok": True, "dead": False, "error": None})
            else:
                detail = (ticket.get("details") or {}).get("error") or ""
                out.append({"token": m["to"], "ok": False, "dead": detail == "DeviceNotRegistered",
                            "error": (detail or ticket.get("message") or "no ticket")[:200]})
    return out
