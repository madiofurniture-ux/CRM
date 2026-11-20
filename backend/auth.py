"""Sign-in: passwords (PINs only to switch over), Google sign-in, JWT, and the current-user dependency.

Staff sign in with a username (or email) and a password of 10+ characters with letters and numbers
(`password_problem`). Accounts from before passwords still have a 4-digit PIN: it works once, and the
session it opens can do nothing but choose a password (`password_setup_required`), which deletes the
PIN. Sign in with Google matches a verified Google email to a staff account's email
(`verify_google_credential`). docs/LOGIN_SECURITY.md."""
import logging
import os
import re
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



# Never sent to a client: the hashes, and the Google account id an account is bound to.
SECRET_FIELDS = ("pin_hash", "password_hash", "finance_privacy_pin_hash", "google_sub")
NO_SECRETS = {"_id": 0, **{f: 0 for f in SECRET_FIELDS}}

PASSWORD_MIN = 10
PASSWORD_MAX = 64
# The passwords people pick first when told "letters and numbers". Compared lower-case.
COMMON_PASSWORDS = {
    "password1", "password12", "password123", "password1234", "passw0rd123", "qwerty1234", "qwerty12345",
    "qwertyuiop1", "abcd123456", "abc1234567", "abcdef1234", "a123456789", "1234567890a", "1q2w3e4r5t",
    "iloveyou123", "welcome123", "welcome1234", "admin12345", "admin123456", "letmein123", "changeme123",
    "madio12345", "madio123456", "madio2024", "madio2025", "madio2026", "madiocrm123", "hyderabad123",
    "kondapur123", "furniture123", "india12345", "india123456",
}

# A PIN-only account, or one given a temporary password, may sign in, but until it chooses a password its
# session opens only these. ALLOW_PIN_SESSIONS=1 is the emergency switch back to the old behaviour (PIN
# sessions work as before); tests/conftest.py turns it on for the suite unless a module sets STRICT_PASSWORDS.
PASSWORD_SETUP_PATHS = {"/api/auth/me", "/api/auth/set-password", "/api/auth/logout",
                        "/api/bootstrap"}     # answers with the profile only until the password is chosen
PIN_SESSIONS_ALLOWED = os.environ.get("ALLOW_PIN_SESSIONS", "").strip().lower() in ("1", "true", "yes")


def password_problem(password: str, username: str = "", name: str = "") -> str:
    """Why this password is refused, or "" when it is acceptable."""
    pw = password or ""
    if len(pw) < PASSWORD_MIN:
        return f"Use at least {PASSWORD_MIN} characters."
    if len(pw) > PASSWORD_MAX or len(pw.encode("utf-8")) > 72:      # bcrypt reads 72 bytes at most
        return f"Use at most {PASSWORD_MAX} characters."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Use both letters and numbers."
    low = pw.lower()
    if low in COMMON_PASSWORDS or len(set(low)) < 4:
        return "That password is too easy to guess. Choose another."
    for part in [username] + re.split(r"\s+", name or ""):
        part = (part or "").strip().lower()
        if len(part) >= 3 and part in low:
            return "Don't use your name or username in the password."
    return ""


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    return verify_pin(password, hashed)


# Checked against when no account matches, so a wrong username takes as long as a wrong password.
_DUMMY_HASH = bcrypt.hashpw(b"no-such-account", bcrypt.gensalt()).decode("utf-8")


def burn_check(secret: str) -> None:
    verify_pin(secret or "x", _DUMMY_HASH)


def password_setup_required(user: dict, claims: dict | None = None) -> bool:
    """True while this session must choose a password before it may do anything else: it was opened
    with a PIN, the account was given a temporary password, or (an older session) the account still
    has no password and no Google sign-in. A Google sign-in never needs one."""
    if PIN_SESSIONS_ALLOWED:
        return False
    amr = (claims or {}).get("amr")
    if amr == "google":
        return False
    if amr == "pin" or user.get("must_change_password"):
        return True
    return not user.get("password_hash") and not user.get("google_sub")


def public_user(doc: dict) -> dict:
    """An account as the app may see it: no hashes, plus whether it has a password / Google linked."""
    out = {k: v for k, v in doc.items() if k != "_id" and k not in SECRET_FIELDS}
    if "password_hash" in doc or "pin_hash" in doc:
        out["has_password"] = bool(doc.get("password_hash"))
    if "google_sub" in doc or "password_hash" in doc or "pin_hash" in doc:
        out["google_linked"] = bool(doc.get("google_sub"))
    return out


GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ["accounts.google.com", "https://accounts.google.com"]
_google_jwks = None


def verify_google_credential(credential: str, client_id: str) -> dict:
    """The claims of a Google Identity Services ID token, after checking Google's signature, that it was
    issued to this app (audience), is unexpired, and carries a verified email. Raises ValueError otherwise.
    Blocking (fetches Google's keys, cached): call it in a thread."""
    global _google_jwks
    if not client_id:
        raise ValueError("Google sign-in is not configured")
    try:
        if _google_jwks is None:
            _google_jwks = jwt.PyJWKClient(GOOGLE_CERTS_URL, cache_keys=True, lifespan=3600)
        key = _google_jwks.get_signing_key_from_jwt(credential).key
        claims = jwt.decode(credential, key, algorithms=["RS256"], audience=client_id, issuer=GOOGLE_ISSUERS,
                            options={"require": ["exp", "iat", "sub", "aud", "iss"]}, leeway=30)
    except Exception as e:                      # bad signature, wrong app, expired, unreachable key server
        raise ValueError(f"Google credential rejected: {type(e).__name__}") from e
    if not claims.get("email") or claims.get("email_verified") not in (True, "true"):
        raise ValueError("Google account email is not verified")
    return claims


def hash_pin(pin: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pin.encode("utf-8"), salt).decode("utf-8")


def verify_pin(pin: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pin.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def create_token(user_id: str, username: str, role: str, amr: str = "", sid: str = "") -> str:
    """`amr` is how the session was opened: "password", "pin" (may only choose a password), "google",
    "switch" (linked-account switch). `sid` is its row in `sessions` (signed-in devices, sessions.py)."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),       # whole seconds: compared with the user's pin/password_changed_at
        "exp": now + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS),
    }
    if amr:
        payload["amr"] = amr
    if sid:
        payload["sid"] = sid
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


# Filled in by server.py: each one adds what the app works out about the signed-in person on every request
# (their special access from Roles and permission sets). Nothing stored on the account can stand in for it.
USER_ENRICHERS: list = []


async def get_current_user(request: Request) -> dict:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = auth_header[7:]
    payload = decode_token(token)

    db = request.app.state.db
    doc = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "finance_privacy_pin_hash": 0})
    if not doc:
        raise HTTPException(status_code=401, detail="User not found")
    # Deactivating someone (Role Manager) must end their access at once, including a
    # token they already hold. Accounts from before the flag existed have no `active`
    # key and stay usable; only an explicit False locks one out. 401, not 403, so
    # the app signs them out cleanly instead of showing "not permitted" on every screen.
    if doc.get("active") is False:
        raise HTTPException(status_code=401, detail="This account has been deactivated. Ask an administrator.")
    # A PIN or password is changed because it leaked, a phone was lost or someone left, so a token
    # issued before the change must stop working with it. (A token with no iat predates
    # this check; it survives only until the PIN or password is next changed.)
    changed = max(int(doc.get("pin_changed_at") or 0), int(doc.get("password_changed_at") or 0))
    if changed and int(payload.get("iat") or 0) < changed:
        raise HTTPException(status_code=401, detail="Your sign-in details were changed. Sign in again.")
    # "Sign out everywhere" (the person, or an administrator for them): every token issued before it ends.
    everywhere = int(doc.get("sessions_revoked_at") or 0)
    if everywhere and int(payload.get("iat") or 0) < everywhere:
        raise HTTPException(status_code=401, detail="You were signed out on all devices. Sign in again.")
    if payload.get("sid"):
        import sessions
        why = await sessions.check(db, str(payload["sid"]), doc["id"])
        if why:
            raise HTTPException(status_code=401, detail=why)
    setup = password_setup_required(doc, payload)
    request.state.token_claims = payload
    if setup and request.url.path not in PASSWORD_SETUP_PATHS:
        raise HTTPException(status_code=403, detail="Choose your new password first.")
    user = public_user(doc)
    user.pop("has_password", None)
    user.pop("google_linked", None)
    user["must_set_password"] = setup
    user.pop("special_access", None)
    for enrich in USER_ENRICHERS:
        await enrich(user)
    return user


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
