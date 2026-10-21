"""Sign-in for the HTTP scripts (test_api_e2e, test_tenant_isolation_api, staging_smoke).

Staff sign in with a password; an account still on its 4-digit PIN signs in with it once and must then
choose a password before its session can do anything else (docs/LOGIN_SECURITY.md). The scripts do the
same as a person: try the password, else the PIN, and choose a password when asked.

`creds` is {"username", "password"?, "pin"?}. The password chosen is creds["password"] when given (CI
passes E2E_ADMIN_PASSWORD so the next script on the same server can sign in), else a random one; it is
remembered in `remembered` for later sign-ins of the same run."""
import secrets


def random_password() -> str:
    return "Qk" + secrets.token_hex(6) + "x9"


def signin(post, creds: dict, remembered: dict):
    """`post(path, body, token) -> (status, data)`. Returns the (status, data) of the session finally opened."""
    user = creds["username"]
    tries = [x for x in (remembered.get(user), creds.get("password"), creds.get("pin")) if x]
    status, data, used = 0, None, ""
    for secret in dict.fromkeys(tries):
        status, data = post("/api/auth/login", {"username": user, "password": secret}, None)
        if status == 200:
            used = secret
            break
    if status == 200 and isinstance(data, dict) and data.get("must_set_password"):
        new = creds.get("password") if creds.get("password") and creds["password"] != used else random_password()
        status, data = post("/api/auth/set-password", {"current": used, "new_password": new}, data["token"])
        if status == 200:
            remembered[user] = new
    elif status == 200:
        remembered[user] = used
    return status, data
