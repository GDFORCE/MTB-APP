"""None of the last 10 passwords, the current one included (owner, 2026-12-28). Only hashes are kept, on the user, and they are
never sent out (``server.USER_SECRETS``). Passwords from before this are not known: the list starts with the current one."""
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

KEPT = 10
USED = "You used this password before. Please choose another one."


async def refuse_used(pwd_ctx, user: dict, password: str) -> None:
    hashes = [h for h in [user.get("hashed_password"), *reversed(user.get("old_passwords") or [])] if h][:KEPT]
    # Each comparison takes a good part of a second on purpose, so the other requests must not wait for it.
    if await run_in_threadpool(lambda: any(pwd_ctx.verify(password, h) for h in hashes)):
        raise HTTPException(400, USED)


def after_change(user: dict) -> dict:
    """What to store beside the new password: the one it replaces joins the list."""
    return {"old_passwords": [*(user.get("old_passwords") or []), *([user["hashed_password"]] if user.get("hashed_password") else [])][-(KEPT - 1):]}
