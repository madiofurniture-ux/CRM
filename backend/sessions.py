"""Signed-in devices: one row per sign-in (`sessions`), so a person can see where they are signed in, sign one
device out, or sign out everywhere (a lost phone, someone leaving), and so a session opened on a shared computer
(the showroom counter PC) ends after a set time without use. docs/LOGIN_SECURITY.md.

A session's id travels in the token as `sid`. `auth.get_current_user` asks `check()` on every request; the answer
is cached here for a minute, so a request costs no extra database read, and `last_seen` is written at most every
five minutes. Tokens from before sessions existed carry no `sid`: they keep working until they expire, or until the
person signs out everywhere (`users.sessions_revoked_at`), which ends every token issued before it.

Like `users` and `login_throttle`, this is sign-in state, not business data: rows are read and written by the id of
the signed-in person only (each row also carries the person's tenant_id)."""
from __future__ import annotations

import re
import secrets
import time
from datetime import datetime, timezone

SESSION_DAYS = 7                      # the token's own lifetime (auth.ACCESS_TOKEN_EXPIRE_DAYS)
DEFAULT_IDLE_HOURS = 4                # shared computers: signed out after this long without use
IDLE_HOURS_MIN, IDLE_HOURS_MAX = 1, 24
TOUCH_EVERY = 300                     # seconds between last_seen writes
CACHE_FOR = 60                        # seconds a check() answer is trusted

_cache: dict = {}                     # sid -> {"user_id", "revoked", "last_seen", "shared", "idle", "at"}


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def idle_hours(value) -> int:
    """A company's shared-computer limit, kept within 1–24 hours."""
    try:
        h = int(value)
    except (TypeError, ValueError):
        return DEFAULT_IDLE_HOURS
    return min(max(h, IDLE_HOURS_MIN), IDLE_HOURS_MAX)


def device_label(user_agent: str) -> str:
    """"Chrome on Android", "Safari on iPhone", … from a browser's User-Agent; "Unknown device" otherwise."""
    ua = str(user_agent or "")
    if not ua:
        return "Unknown device"
    if re.search(r"iPhone", ua):
        os_name = "iPhone"
    elif re.search(r"iPad", ua):
        os_name = "iPad"
    elif re.search(r"Android", ua):
        os_name = "Android"
    elif re.search(r"Windows", ua):
        os_name = "Windows"
    elif re.search(r"Mac OS X|Macintosh", ua):
        os_name = "Mac"
    elif re.search(r"CrOS", ua):
        os_name = "Chromebook"
    elif re.search(r"Linux", ua):
        os_name = "Linux"
    else:
        os_name = ""
    if re.search(r"Edg/", ua):
        browser = "Edge"
    elif re.search(r"OPR/|Opera", ua):
        browser = "Opera"
    elif re.search(r"SamsungBrowser", ua):
        browser = "Samsung Internet"
    elif re.search(r"Firefox/|FxiOS", ua):
        browser = "Firefox"
    elif re.search(r"Chrome/|CriOS", ua):
        browser = "Chrome"
    elif re.search(r"Safari/", ua):
        browser = "Safari"
    elif re.search(r"python|curl|okhttp|Go-http", ua, re.I):
        browser = "App or script"
    else:
        browser = "Browser"
    return f"{browser} on {os_name}" if os_name else browser


def new_session(user: dict, *, ip: str, user_agent: str, amr: str, shared: bool, hours: int) -> dict:
    now = time.time()
    return {"id": secrets.token_urlsafe(18), "user_id": user["id"], "tenant_id": user.get("tenant_id", ""),
            "created_at": _iso(now), "last_seen": _iso(now), "last_seen_ts": int(now),
            "expires_ts": int(now + SESSION_DAYS * 86400), "ip": str(ip or "")[:64],
            "user_agent": str(user_agent or "")[:300], "device": device_label(user_agent), "amr": amr or "",
            "shared": bool(shared), "idle_seconds": idle_hours(hours) * 3600 if shared else 0, "revoked_at": ""}


async def open_session(db, user: dict, *, ip: str, user_agent: str, amr: str, shared: bool, hours: int) -> dict:
    row = new_session(user, ip=ip, user_agent=user_agent, amr=amr, shared=shared, hours=hours)
    await db.sessions.insert_one(dict(row))
    _cache[row["id"]] = {"user_id": row["user_id"], "revoked": False, "last_seen": row["last_seen_ts"],
                         "shared": row["shared"], "idle": row["idle_seconds"], "at": time.time()}
    return row


def _remember(row: dict) -> dict:
    if len(_cache) > 20000:
        _cache.clear()
    entry = {"user_id": row.get("user_id", ""), "revoked": bool(row.get("revoked_at")),
             "last_seen": int(row.get("last_seen_ts") or 0), "shared": bool(row.get("shared")),
             "idle": int(row.get("idle_seconds") or 0), "at": time.time()}
    _cache[row["id"]] = entry
    return entry


async def check(db, sid: str, user_id: str) -> str:
    """"" when this session may be used now, else why not (shown to the person on the sign-in screen)."""
    now = time.time()
    entry = _cache.get(sid)
    if not entry or now - entry["at"] > CACHE_FOR:
        row = await db.sessions.find_one({"id": sid, "user_id": user_id},       # sign-in state: the caller's own row
                                         {"_id": 0, "id": 1, "user_id": 1, "revoked_at": 1, "last_seen_ts": 1,
                                          "shared": 1, "idle_seconds": 1})
        if not row:
            return "You were signed out. Sign in again."
        entry = _remember(row)
    if entry["user_id"] != user_id or entry["revoked"]:
        return "You were signed out on this device. Sign in again."
    if entry["shared"] and entry["idle"] and now - entry["last_seen"] > entry["idle"]:
        await revoke(db, {"id": sid, "user_id": user_id}, why="idle")
        hours = entry["idle"] // 3600
        return f"Signed out after {hours} hour{'s' if hours != 1 else ''} without use on a shared computer."
    if now - entry["last_seen"] > TOUCH_EVERY:
        entry["last_seen"] = int(now)
        await db.sessions.update_one({"id": sid, "user_id": user_id},           # sign-in state: the caller's own row
                                     {"$set": {"last_seen": _iso(now), "last_seen_ts": int(now)}})
    return ""


async def revoke(db, query: dict, why: str = "signed_out") -> int:
    """End the sessions matching `query` (always narrowed to one person by the caller)."""
    ids = [r["id"] async for r in db.sessions.find({**query, "revoked_at": ""}, {"_id": 0, "id": 1})]
    if not ids:
        return 0
    await db.sessions.update_many({"id": {"$in": ids}}, {"$set": {"revoked_at": _iso(time.time()), "revoked_why": why}})
    for sid in ids:
        if sid in _cache:
            _cache[sid]["revoked"] = True
    return len(ids)


async def list_for(db, user_id: str) -> list:
    """This person's live sessions, most recently used first."""
    now = int(time.time())
    rows = await db.sessions.find({"user_id": user_id, "revoked_at": "", "expires_ts": {"$gt": now}},
                                  {"_id": 0, "user_agent": 0}).to_list(200)
    out = []
    for r in rows:
        if r.get("shared") and r.get("idle_seconds") and now - int(r.get("last_seen_ts") or 0) > int(r["idle_seconds"]):
            continue                                   # already timed out; ends at its next request
        out.append(r)
    return sorted(out, key=lambda r: -int(r.get("last_seen_ts") or 0))


def public(row: dict, current_sid: str = "") -> dict:
    return {"id": row["id"], "device": row.get("device") or "Unknown device", "ip": row.get("ip", ""),
            "created_at": row.get("created_at", ""), "last_seen": row.get("last_seen", ""),
            "method": {"password": "Password", "pin": "PIN", "google": "Google", "switch": "Company switch"}.get(
                row.get("amr", ""), "Sign-in"),
            "shared": bool(row.get("shared")), "idle_hours": int(row.get("idle_seconds") or 0) // 3600,
            "current": row["id"] == current_sid}
