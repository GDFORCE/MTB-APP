"""A small in-memory stand-in for the Mongo collections and the auth dependencies the brief routes use in tests.

Moved here from the retired test_program_routes.py when the old pipelines were removed."""

import copy
from types import SimpleNamespace

from fastapi import Header, HTTPException


def _match(doc, flt):
    for key, want in flt.items():
        if isinstance(want, dict) and "$exists" in want:
            if (key in doc) != want["$exists"]:
                return False
        elif doc.get(key) != want:
            return False
    return True


class Coll:
    def __init__(self):
        self.docs = []

    async def find_one(self, flt, projection=None, sort=None):
        hits = [d for d in self.docs if _match(d, flt)]
        return copy.deepcopy({k: v for k, v in hits[0].items() if k != "_id"}) if hits else None

    async def replace_one(self, flt, doc, upsert=False):
        for i, d in enumerate(self.docs):
            if _match(d, flt):
                self.docs[i] = copy.deepcopy(doc)
                return SimpleNamespace(matched_count=1)
        if upsert:
            self.docs.append(copy.deepcopy(doc))
        return SimpleNamespace(matched_count=0)

    async def update_one(self, flt, update, upsert=False):
        for d in self.docs:
            if _match(d, flt):
                d.update(copy.deepcopy(update.get("$set") or {}))
                return SimpleNamespace(matched_count=1)
        if upsert:
            self.docs.append({**flt, **copy.deepcopy(update.get("$setOnInsert") or {}),
                              **copy.deepcopy(update.get("$set") or {})})
        return SimpleNamespace(matched_count=0)


    def find(self, flt, projection=None):
        hits = [copy.deepcopy({k: v for k, v in d.items() if k != "_id" or not projection or projection.get("_id", 1)})
                for d in self.docs if _match(d, flt)]
        async def to_list(length=None):
            return hits if length is None else hits[:length]
        return SimpleNamespace(to_list=to_list)

    async def delete_one(self, flt):
        for i, d in enumerate(self.docs):
            if _match(d, flt):
                del self.docs[i]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)


class DB:
    def __init__(self):
        for name in ("trial_programs", "trial_flowmaps", "trial_kit_models", "patients", "trials",
                     "trial_briefs", "trial_brief_history", "patient_brief_revisions", "trial_drafts"):
            setattr(self, name, Coll())

    def __getitem__(self, name):
        return getattr(self, name)


def roles(*names):
    def dependency(x_role: str = Header("sponsor")):
        if x_role not in names:
            raise HTTPException(403, "Insufficient role")
    return dependency


def current_user(x_role: str = Header("sponsor"), x_user: str = Header("u1")):
    return {"id": x_user, "role": x_role}
