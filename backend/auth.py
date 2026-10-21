"""PIN-based authentication, JWT, and dependency."""
import logging
import os
import secrets
import bcrypt
import jwt
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException, Request, Depends

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 7


# A literal default here is the same as no signing key at all: this repo is
# public, so anyone could read it and mint a token for any user in any tenant.
# When JWT_SECRET is unset we generate a random one per process instead. That
# fails safe — nobody can forge a token — at the cost of sessions not surviving
# a restart, which is the visible nudge to set the variable properly.
_EPHEMERAL_SECRET = secrets.token_urlsafe(48)
_warned = False


def _secret() -> str:
    global _warned
    env = os.environ.get("JWT_SECRET", "").strip()
    if env:
        return env
    if not _warned:
        _warned = True
        logging.getLogger("madio").warning(
            "JWT_SECRET is not set — using a random per-process key. Tokens will "
            "be invalidated on every restart. Set JWT_SECRET in the environment."
        )
    return _EPHEMERAL_SECRET


def check_secret_config() -> None:
    """With REQUIRE_JWT_SECRET=1 (set by docker-compose.yml) refuse to start
    without a real signing key, rather than run on a per-process one that
    signs everyone out on every restart."""
    if os.environ.get("REQUIRE_JWT_SECRET", "").strip().lower() not in ("1", "true", "yes"):
        return
    env = os.environ.get("JWT_SECRET", "").strip()
    if len(env) < 32:
        raise RuntimeError("JWT_SECRET must be set to a random value of at least 32 characters "
                           "(python3 -c \"import secrets; print(secrets.token_urlsafe(48))\").")



def hash_pin(pin: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pin.encode("utf-8"), salt).decode("utf-8")


def verify_pin(pin: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pin.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def create_token(user_id: str, username: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),       # whole seconds: compared with the user's pin_changed_at
        "exp": now + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS),
    }
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


async def get_current_user(request: Request) -> dict:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = auth_header[7:]
    payload = decode_token(token)

    db = request.app.state.db
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "pin_hash": 0})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    # Deactivating someone (Role Manager) must end their access at once, including a
    # token they already hold. Accounts from before the flag existed have no `active`
    # key and stay usable; only an explicit False locks one out. 401, not 403, so
    # the app signs them out cleanly instead of showing "not permitted" on every screen.
    if user.get("active") is False:
        raise HTTPException(status_code=401, detail="This account has been deactivated. Ask an administrator.")
    # A PIN is changed because it leaked, a phone was lost or someone left, so a token
    # issued before the change must stop working with it. (A token with no iat predates
    # this check; it survives only until the PIN is next changed.)
    changed = user.get("pin_changed_at")
    if changed and int(payload.get("iat") or 0) < int(changed):
        raise HTTPException(status_code=401, detail="Your PIN was changed. Sign in again with the new PIN.")
    await enforce_subscription(db, user, request.method)
    return user


_READ_METHODS = {"GET", "HEAD", "OPTIONS"}


async def enforce_subscription(db, user: dict, method: str = "GET") -> None:
    """The company's plan decides what this request may do (plans.py): a
    suspended company is refused, an ended trial is read-only."""
    import plans
    tid = str(user.get("tenant_id") or "")
    if not tid:
        return
    tenant = await db.tenants.find_one({"id": tid}, {"_id": 0, "plan": 1, "status": 1,
                                                       "trial_ends_at": 1, "max_users": 1})
    if not tenant:
        return
    st = plans.state(tenant)
    if not st["can_read"]:
        raise HTTPException(status_code=403, detail={"message": st["reason"], "code": "tenant_suspended"})
    if not st["can_write"] and method.upper() not in _READ_METHODS:
        raise HTTPException(status_code=402, detail={"message": st["reason"], "code": "trial_ended"})


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
