"""The sponsor a CRO runs a trial for (owner, 2026-12-28, no. 139): only a name to show, typed by the CRO.

It is stored as ``sponsor_shown``, apart from ``sponsor_name``, which is the organization that added the trial and decides who
may open it (``trial_access.is_sponsor``, ``sponsored_by``). Nothing about access may ever read ``sponsor_shown``.

For readers ``shown`` puts the names where the app looks for them: ``sponsor_name`` is the typed sponsor (empty when the CRO
gave none) and ``cro_name`` the CRO. A trial that no CRO added is given back as it is.
"""
from __future__ import annotations

from typing import Any, Dict, List

import trial_access


async def _cros(db: Any, trials: List[dict]) -> set:
    names = list({name for t in trials if (name := trial_access.sponsor_of(t))})
    return set(await db.organizations.distinct("name", {"type": "cro", "name": {"$in": names}})) if names else set()


def _typed(trial: dict) -> str:
    return " ".join((trial.get("sponsor_shown") or "").split())


async def names(db: Any, trials: List[dict]) -> Dict[str, dict]:
    """{trial id: {sponsor_name, cro_name}} of the trials a CRO added."""
    cros = await _cros(db, trials)
    return {t["id"]: {"sponsor_name": _typed(t), "cro_name": trial_access.sponsor_of(t)}
            for t in trials if trial_access.sponsor_of(t) in cros}


async def shown(db: Any, trials: List[dict]) -> List[dict]:
    """The trials as they are answered to the app. Ask everything about access before this."""
    said = await names(db, trials)
    return [{**{k: v for k, v in t.items() if k != "sponsor_shown"}, **said.get(t["id"], {})} for t in trials]


def allowed(user: dict, values: dict) -> dict:
    """Only a CRO says for which sponsor it runs a trial; from anybody else the field is left out."""
    if user.get("role") == "cro":
        return {**values, **({"sponsor_shown": _typed(values)} if "sponsor_shown" in values else {})}
    return {k: v for k, v in values.items() if k != "sponsor_shown"}
