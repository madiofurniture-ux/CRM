"""Stronger sign-in for go-live (docs/LOGIN_SECURITY.md).

- Staff sign in with a username or the email on their account, plus a password of 10+ characters with
  letters and numbers.
- An account that still has a 4-digit PIN signs in with it once; that session can do nothing but choose a
  password, and the PIN then stops working.
- Sign in with Google matches a verified Google email to a staff account's email.
- The login screen no longer lists the accounts.

Runs with the production rule (STRICT_PASSWORDS): PIN sessions are limited. Synthetic users only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

STRICT_PASSWORDS = True
TENANT = server.DEFAULT_TENANT
PIN = "4321"
GOOD = "Sofa2026Blue"


def _user(uid, username, role="user", **extra):
    return {"id": uid, "tenant_id": TENANT, "username": username, "name": username.title(), "role": role,
            "pin_hash": auth.hash_pin(PIN), "icon": "XX", "color": "#333333", "pages": None,
            "created_at": "2026-01-01T00:00:00+00:00", **extra}


@pytest.fixture()
def env(monkeypatch):
    db = AsyncMongoMockClient()["login_security"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    server._login_fails.clear()
    server._login_fails_by_user.clear()
    asyncio.run(db.users.insert_many([
        _user("a1", "boss", "admin", email="Boss@Example.com"),
        _user("u1", "worker", email="worker@example.com"),
        _user("u2", "gone", active=False, email="gone@example.com"),
        _user("o1", "other-admin", "admin", tenant_id="othercorp"),
    ]))
    return TestClient(server.app), db


def login(api, username, secret, field="password"):
    return api.post("/api/auth/login", json={"username": username, field: secret})


def bearer(token):
    return {"Authorization": "Bearer " + token}


def switch_over(api, username, new=GOOD):
    """Sign in with the PIN and choose a password; returns the new session token."""
    r = login(api, username, PIN, field="pin")
    assert r.status_code == 200, r.text
    r = api.post("/api/auth/set-password", json={"current": PIN, "new_password": new}, headers=bearer(r.json()["token"]))
    assert r.status_code == 200, r.text
    return r.json()["token"]


# ── password rules ────────────────────────────────────────────────────────
@pytest.mark.parametrize("pw, why", [
    ("Short1", "at least 10"),
    ("abcdefghijk", "letters and numbers"),
    ("12345678901", "letters and numbers"),
    ("Password123", "too easy"),
    ("aaaa111aaaa1", "too easy"),
    ("worker2026xyz", "name or username"),
    ("x" * 70 + "1", "at most"),
])
def test_weak_passwords_are_refused(pw, why):
    assert why in auth.password_problem(pw, "worker", "Worker Kumar")


def test_a_good_password_passes():
    assert auth.password_problem(GOOD, "worker", "Worker Kumar") == ""


# ── PIN → password switch-over ───────────────────────────────────────────
def test_a_pin_session_can_only_choose_a_password(env):
    api, _ = env
    r = login(api, "worker", PIN, field="pin")
    assert r.status_code == 200
    body = r.json()
    assert body["must_set_password"] is True and body["user"]["must_set_password"] is True
    h = bearer(body["token"])
    assert api.get("/api/auth/me", headers=h).json()["must_set_password"] is True
    for path in ("/api/leads", "/api/customers", "/api/auth/users", "/api/tenants/me"):
        r = api.get(path, headers=h)
        assert r.status_code == 403 and "password" in r.json()["detail"].lower(), (path, r.status_code)


def test_choosing_a_password_retires_the_pin_and_opens_the_app(env):
    api, db = env
    pin_token = login(api, "worker", PIN, field="pin").json()["token"]
    r = api.post("/api/auth/set-password", json={"current": PIN, "new_password": GOOD}, headers=bearer(pin_token))
    assert r.status_code == 200, r.text
    assert r.json()["must_set_password"] is False
    token = r.json()["token"]
    assert api.get("/api/leads", headers=bearer(token)).status_code == 200
    stored = asyncio.run(db.users.find_one({"id": "u1"}))
    assert "pin_hash" not in stored and stored["password_hash"] != GOOD
    # The PIN no longer works, the password does.
    assert login(api, "worker", PIN, field="pin").status_code == 401
    assert login(api, "worker", PIN).status_code == 401
    assert login(api, "worker", GOOD).status_code == 200
    # Older clients send the secret as "pin": the password still works there.
    assert login(api, "worker", GOOD, field="pin").status_code == 200


def test_set_password_needs_the_current_secret_and_a_strong_password(env):
    api, _ = env
    h = bearer(login(api, "worker", PIN, field="pin").json()["token"])
    assert api.post("/api/auth/set-password", json={"current": "0000", "new_password": GOOD}, headers=h).status_code == 400
    r = api.post("/api/auth/set-password", json={"current": PIN, "new_password": "abc"}, headers=h)
    assert r.status_code == 400 and "10" in r.json()["detail"]
    assert api.post("/api/auth/set-password", json={"new_password": GOOD}, headers=h).status_code == 400


def test_an_old_session_of_a_pin_account_is_limited_too(env):
    # A token from before passwords (no "amr" claim) for an account that still has only a PIN.
    api, _ = env
    old = bearer(auth.create_token("u1", "worker", "user"))
    assert api.get("/api/leads", headers=old).status_code == 403
    assert api.get("/api/auth/me", headers=old).status_code == 200


def test_changing_the_password_ends_other_sessions(env):
    api, _ = env
    token = switch_over(api, "worker")
    other = bearer(auth.create_token("u1", "worker", "user", "password"))
    # Simulate a session issued before the next change.
    import time as _t
    _t.sleep(1.1)
    r = api.post("/api/auth/set-password", json={"current": GOOD, "new_password": "Chair2027Red"}, headers=bearer(token))
    assert r.status_code == 200
    assert api.get("/api/leads", headers=other).status_code == 401
    assert api.get("/api/leads", headers=bearer(r.json()["token"])).status_code == 200
    assert api.post("/api/auth/set-password", json={"current": "Chair2027Red", "new_password": "Chair2027Red"},
                    headers=bearer(r.json()["token"])).status_code == 400          # same password again


# ── sign in by email ──────────────────────────────────────────────────────
def test_sign_in_with_the_email_on_the_account(env):
    api, _ = env
    switch_over(api, "boss")
    assert login(api, "boss@example.com", GOOD).status_code == 200
    assert login(api, "BOSS@EXAMPLE.COM", GOOD).status_code == 200
    r = login(api, "boss@example.com", "Wrong2026Pass")
    assert (r.status_code, r.json()["detail"]) == (401, "Invalid username or password")
    assert login(api, "nobody@example.com", GOOD).status_code == 401
    assert login(api, "b.*@example.com", GOOD).status_code == 401          # typed text is never a pattern


def test_the_same_answer_for_unknown_accounts_and_wrong_passwords(env):
    api, _ = env
    for who in ("worker", "nobody", "gone"):
        r = login(api, who, "Wrong2026Pass")
        assert (r.status_code, r.json()["detail"]) == (401, "Invalid username or password"), who
    r = login(api, "gone", PIN, field="pin")
    assert r.status_code == 403 and "token" not in r.text


def test_failed_passwords_lock_the_account(env, monkeypatch):
    api, _ = env
    monkeypatch.setattr(server, "LOGIN_MAX_ATTEMPTS", 3)
    for _ in range(3):
        assert login(api, "worker", "Wrong2026Pass").status_code == 401
    assert login(api, "worker", PIN, field="pin").status_code == 429


# ── administrators ────────────────────────────────────────────────────────
def test_admin_gives_a_temporary_password_that_must_be_changed(env):
    api, db = env
    admin = bearer(switch_over(api, "boss"))
    r = api.put("/api/auth/users/u1", json={"password": "Temp2026Start"}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["has_password"] is True and "password_hash" not in r.text and "pin_hash" not in r.text
    assert login(api, "worker", PIN, field="pin").status_code == 401           # the PIN is gone
    r = login(api, "worker", "Temp2026Start")
    assert r.status_code == 200 and r.json()["must_set_password"] is True
    h = bearer(r.json()["token"])
    assert api.get("/api/leads", headers=h).status_code == 403
    r = api.post("/api/auth/set-password", json={"current": "Temp2026Start", "new_password": GOOD}, headers=h)
    assert r.status_code == 200 and r.json()["must_set_password"] is False
    assert not asyncio.run(db.users.find_one({"id": "u1"})).get("must_change_password")
    # A weak temporary password and a PIN for a password account are refused.
    assert api.put("/api/auth/users/u1", json={"password": "short"}, headers=admin).status_code == 400
    assert api.put("/api/auth/users/u1", json={"pin": "1111"}, headers=admin).status_code == 400


def test_admin_creates_people_with_a_temporary_password(env):
    api, _ = env
    admin = bearer(switch_over(api, "boss"))
    r = api.post("/api/auth/users", json={"username": "newbie", "name": "New Person", "password": "Temp2026Start",
                                          "role": "user"}, headers=admin)
    assert r.status_code == 200, r.text
    assert "password_hash" not in r.text and r.json()["has_password"] is True
    assert login(api, "newbie", "Temp2026Start").json()["must_set_password"] is True
    assert api.post("/api/auth/users", json={"username": "x2", "name": "X", "password": "weak", "role": "user"},
                    headers=admin).status_code == 400
    assert api.post("/api/auth/users", json={"username": "x3", "name": "X", "role": "user"},
                    headers=admin).status_code == 400


def test_user_listings_never_carry_secrets(env):
    api, _ = env
    admin = bearer(switch_over(api, "boss"))
    rows = api.get("/api/auth/users", headers=admin).json()
    text = str(rows)
    assert "pin_hash" not in text and "password_hash" not in text and "google_sub" not in text
    flags = {u["username"]: u["has_password"] for u in rows}
    assert flags["boss"] is True and flags["worker"] is False
    me = api.get("/api/auth/me", headers=admin).json()
    assert not set(me) & set(auth.SECRET_FIELDS)


def test_the_login_screen_lists_nobody(env):
    api, _ = env
    assert api.get("/api/auth/roles").json() == []


# ── Sign in with Google ───────────────────────────────────────────────────
@pytest.fixture()
def google(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client.apps.googleusercontent.com")
    tokens = {}

    def fake_verify(credential, client_id):
        assert client_id == "test-client.apps.googleusercontent.com"
        if credential not in tokens:
            raise ValueError("bad token")
        return tokens[credential]
    monkeypatch.setattr(auth, "verify_google_credential", fake_verify)
    return tokens


def test_config_offers_google_only_when_set_up(env, monkeypatch):
    api, _ = env
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    assert api.get("/api/auth/config").json()["google_client_id"] == ""
    assert api.post("/api/auth/google", json={"credential": "x"}).status_code == 404
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "abc.apps.googleusercontent.com")
    cfg = api.get("/api/auth/config").json()
    assert cfg == {"google_client_id": "abc.apps.googleusercontent.com", "password_min_length": 10}


def test_google_sign_in_matches_the_staff_email_and_binds_the_account(env, google):
    api, db = env
    google["tok-worker"] = {"email": "Worker@Example.com", "email_verified": True, "sub": "g-111"}
    r = api.post("/api/auth/google", json={"credential": "tok-worker"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["username"] == "worker" and body["must_set_password"] is False
    assert api.get("/api/leads", headers=bearer(body["token"])).status_code == 200    # no password needed
    assert asyncio.run(db.users.find_one({"id": "u1"}))["google_sub"] == "g-111"
    assert "google_sub" not in r.text
    # Another Google account with the same email (e.g. re-created) can't take the bound account over.
    google["tok-imposter"] = {"email": "worker@example.com", "email_verified": True, "sub": "g-999"}
    assert api.post("/api/auth/google", json={"credential": "tok-imposter"}).status_code == 403


def test_google_sign_in_refuses_unknown_unverified_inactive_and_bad_tokens(env, google):
    api, _ = env
    google["tok-stranger"] = {"email": "stranger@gmail.com", "email_verified": True, "sub": "g-2"}
    r = api.post("/api/auth/google", json={"credential": "tok-stranger"})
    assert r.status_code == 403 and "isn't on a staff account" in r.json()["detail"]
    google["tok-gone"] = {"email": "gone@example.com", "email_verified": True, "sub": "g-3"}
    assert api.post("/api/auth/google", json={"credential": "tok-gone"}).status_code == 403
    assert api.post("/api/auth/google", json={"credential": "forged"}).status_code == 401


def test_admin_changing_the_email_unbinds_google(env, google):
    api, db = env
    google["tok-worker"] = {"email": "worker@example.com", "email_verified": True, "sub": "g-111"}
    assert api.post("/api/auth/google", json={"credential": "tok-worker"}).status_code == 200
    admin = bearer(switch_over(api, "boss"))
    assert api.put("/api/auth/users/u1", json={"email": "worker.new@example.com"}, headers=admin).status_code == 200
    assert "google_sub" not in asyncio.run(db.users.find_one({"id": "u1"}))
    assert api.post("/api/auth/google", json={"credential": "tok-worker"}).status_code == 403   # old email gone


def test_google_with_an_email_on_two_unlinked_accounts_is_refused(env, google):
    api, db = env
    asyncio.run(db.users.update_one({"id": "a1"}, {"$set": {"email": "worker@example.com"}}))
    google["tok"] = {"email": "worker@example.com", "email_verified": True, "sub": "g-5"}
    assert api.post("/api/auth/google", json={"credential": "tok"}).status_code == 409


def test_real_verifier_rejects_garbage_without_network():
    with pytest.raises(ValueError):
        auth.verify_google_credential("not-a-jwt", "")


# ── the real Google check, with a key made here instead of Google's ───────
def _rsa_token(claims, key):
    import jwt as _jwt
    return _jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})


@pytest.fixture()
def rsa(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa as _rsa
    key = _rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class FakeJWKS:
        def get_signing_key_from_jwt(self, token):
            return type("K", (), {"key": key.public_key()})()
    monkeypatch.setattr(auth, "_google_jwks", FakeJWKS())
    return key


def test_google_credential_check_verifies_signature_audience_and_email(rsa):
    import time as _t
    now = int(_t.time())
    good = {"iss": "https://accounts.google.com", "aud": "cid", "sub": "g-1", "email": "a@example.com",
            "email_verified": True, "iat": now, "exp": now + 600}
    assert auth.verify_google_credential(_rsa_token(good, rsa), "cid")["email"] == "a@example.com"
    for bad in ({**good, "aud": "someone-else"}, {**good, "iss": "https://evil.example"},
                {**good, "exp": now - 600}, {**good, "email_verified": False}):
        with pytest.raises(ValueError):
            auth.verify_google_credential(_rsa_token(bad, rsa), "cid")
    from cryptography.hazmat.primitives.asymmetric import rsa as _rsa
    other = _rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(ValueError):                                   # signed by someone other than Google
        auth.verify_google_credential(_rsa_token(good, other), "cid")


def test_the_production_install_has_what_google_sign_in_needs():
    # Render installs requirements-prod.txt, not requirements.txt. Without `cryptography`, PyJWT cannot check
    # RS256 and every Google sign-in failed on staging with MissingCryptographyError.
    prod = (Path(__file__).resolve().parents[1] / "requirements-prod.txt").read_text().lower()
    names = {line.split("#")[0].strip().split("[")[0].split(">")[0].split("=")[0].split("<")[0].strip()
             for line in prod.splitlines()}
    assert {"pyjwt", "cryptography", "bcrypt"} <= names


# ── signed-in devices and idle sign-out on shared computers (sessions.py) ──
import sessions as sessions_mod  # noqa: E402

PHONE = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36"
COUNTER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"


def _signin(api, ua=PHONE, shared=False, who="worker"):
    r = api.post("/api/auth/login", json={"username": who, "password": GOOD, "shared_device": shared},
                 headers={"User-Agent": ua})
    assert r.status_code == 200, r.text
    return r.json()


def test_each_sign_in_is_a_device_the_person_can_see_and_end(env):
    api, _ = env
    switch_over(api, "worker")
    phone, pc = _signin(api, PHONE), _signin(api, COUNTER)
    rows = api.get("/api/auth/sessions", headers=bearer(phone["token"])).json()
    devices = {r["device"] for r in rows}
    assert {"Chrome on Android", "Chrome on Windows"} <= devices
    assert [r["current"] for r in rows if r["id"] == phone["session"]["id"]] == [True]
    assert "user_agent" not in str(rows)
    # Ending the computer's session signs it out; the phone carries on.
    assert api.delete(f"/api/auth/sessions/{pc['session']['id']}", headers=bearer(phone["token"])).status_code == 200
    r = api.get("/api/leads", headers=bearer(pc["token"]))
    assert r.status_code == 401 and "signed out" in r.json()["detail"].lower()
    assert api.get("/api/leads", headers=bearer(phone["token"])).status_code == 200


def test_someone_else_cannot_end_my_session(env):
    api, _ = env
    switch_over(api, "worker")
    switch_over(api, "boss")
    mine = _signin(api, who="worker")
    boss = _signin(api, who="boss")
    assert api.delete(f"/api/auth/sessions/{mine['session']['id']}", headers=bearer(boss["token"])).status_code == 404
    assert api.get("/api/leads", headers=bearer(mine["token"])).status_code == 200


def test_sign_out_of_all_other_devices_keeps_this_one(env):
    api, _ = env
    switch_over(api, "worker")
    a, b = _signin(api, PHONE), _signin(api, COUNTER)
    old = bearer(auth.create_token("u1", "worker", "user", "password"))      # a token from before the device list
    import time as _t
    _t.sleep(1.1)
    r = api.post("/api/auth/sessions/sign-out-others", headers=bearer(a["token"]))
    assert r.status_code == 200 and r.json()["ended"] >= 1
    fresh = bearer(r.json()["token"])
    assert api.get("/api/leads", headers=fresh).status_code == 200
    assert api.get("/api/leads", headers=bearer(b["token"])).status_code == 401
    assert api.get("/api/leads", headers=old).status_code == 401


def test_admin_signs_a_person_out_everywhere(env):
    api, db = env
    switch_over(api, "worker")
    admin = bearer(switch_over(api, "boss"))
    phone = _signin(api, PHONE)
    import time as _t
    _t.sleep(1.1)
    r = api.post("/api/auth/users/u1/sign-out-everywhere", headers=admin)
    assert r.status_code == 200 and r.json()["ended"] >= 1
    assert api.get("/api/leads", headers=bearer(phone["token"])).status_code == 401
    assert api.post("/api/auth/users/o1/sign-out-everywhere", headers=admin).status_code == 404     # another company
    assert api.post("/api/auth/users/a1/sign-out-everywhere",
                    headers=bearer(_signin(api, who="worker")["token"])).status_code == 403
    assert _signin(api, PHONE)["token"]                                          # they can sign in again


def test_logout_ends_the_session_on_the_server(env):
    api, _ = env
    switch_over(api, "worker")
    s = _signin(api)
    assert api.post("/api/auth/logout", headers=bearer(s["token"])).status_code == 200
    assert api.get("/api/auth/me", headers=bearer(s["token"])).status_code == 401


def test_a_shared_computer_is_signed_out_after_the_idle_limit(env):
    api, db = env
    switch_over(api, "worker")
    admin = bearer(switch_over(api, "boss"))
    assert api.put("/api/admin/security-settings", json={"idle_signout_hours": 2}, headers=admin).json() == \
        {"idle_signout_hours": 2}
    assert api.put("/api/admin/security-settings", json={"idle_signout_hours": 0}, headers=admin).status_code == 422
    pc = _signin(api, COUNTER, shared=True)
    assert pc["session"]["shared"] is True and pc["session"]["idle_hours"] == 2
    phone = _signin(api, PHONE)
    assert phone["session"]["shared"] is False
    h = bearer(pc["token"])
    assert api.get("/api/leads", headers=h).status_code == 200
    # Three hours pass with nobody using the counter PC (and the server restarts: no cached answer).
    asyncio.run(db.sessions.update_many({}, {"$inc": {"last_seen_ts": -3 * 3600}}))
    sessions_mod._cache.clear()
    r = api.get("/api/leads", headers=h)
    assert r.status_code == 401 and "2 hours without use" in r.json()["detail"]
    assert api.get("/api/leads", headers=bearer(phone["token"])).status_code == 200     # phones aren't shared
    assert api.get("/api/auth/me", headers=bearer(phone["token"])).json()["session"]["shared"] is False


def test_device_labels():
    assert sessions_mod.device_label(PHONE) == "Chrome on Android"
    assert sessions_mod.device_label("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit Version/17.0 "
                                     "Mobile/15E148 Safari/604.1") == "Safari on iPhone"
    assert sessions_mod.device_label("") == "Unknown device"
    assert sessions_mod.idle_hours(99) == 24 and sessions_mod.idle_hours("x") == sessions_mod.DEFAULT_IDLE_HOURS
