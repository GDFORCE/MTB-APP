"""Patients under 18 who have an own sign-in, from before 28 December 2026 (no. 257). It only lists them, by subject
number, and changes nothing. Read the online database only after the owner's yes.

    python -X utf8 minors.py            the database in MONGO_URL / DB_NAME (read only)"""
from __future__ import annotations

import asyncio
import os
from datetime import date
from typing import Any, List

from patient_details import ADULT, age_on


async def with_own_sign_in(db: Any, today: date) -> List[dict]:
    trials = {t["id"]: t.get("protocol_id") or t.get("title") or "" async for t in db.trials.find({}, {"_id": 0, "id": 1, "protocol_id": 1, "title": 1})}
    out = []
    async for p in db.patients.find({"user_id": {"$nin": [None, ""]}, "guardian": None}, {"_id": 0, "subject_id": 1, "dob": 1, "trial_id": 1, "site": 1}):
        age = age_on(p["dob"], today) if p.get("dob") else None
        if age is not None and age < ADULT:
            out.append({"patient": p.get("subject_id") or "", "age": age, "trial": trials.get(p.get("trial_id"), ""), "hospital": p.get("site") or ""})
    return sorted(out, key=lambda r: (r["trial"], r["patient"]))


async def main() -> None:
    from motor.motor_asyncio import AsyncIOMotorClient
    rows = await with_own_sign_in(AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]], date.today())
    print(f"{len(rows)} patient(s) under {ADULT} with an own sign-in")
    for r in rows:
        print(f"  {r['trial']} · {r['patient']} · {r['age']} years · {r['hospital']}")


if __name__ == "__main__":
    asyncio.run(main())
