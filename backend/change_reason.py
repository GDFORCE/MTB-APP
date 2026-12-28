"""Why somebody was deactivated, removed or made an administrator (2026-12-28, owner, no. 301). The list "Who may still get
in?" that came every 3 months (no. 300) was taken out the same day: the owner does not want it."""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field

MIN_LETTERS, MAX_LENGTH = 3, 1000
OLDER_APP = "Not asked: an older version of the app was used"


def why(given: Optional[str]) -> str:
    """The reason for Deactivate, Remove and Make admin. Only administrators and MTB read it, in the audit trail."""
    if given is None:                           # an older app cannot ask; closing an unsafe account must still work there
        return OLDER_APP
    text = given.strip()
    if sum(c.isalpha() for c in text) < MIN_LETTERS:
        raise HTTPException(422, "Please say why. A few words are enough.")
    return text


class WhyIn(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=MAX_LENGTH)
