# Sign-in: passwords, Google, and the switch from PINs

**Code:**
- `backend/auth.py`: password rule, hashing, Google token check, session limits.
- `server.py` "Auth" block: `/auth/login`, `/auth/set-password`, `/auth/google`, `/auth/config`.
- `frontend/src/pages/Login.jsx`.
- `components/auth/*`: Choose / Change password.
- `lib/password.js`.

**Tests:**
- `backend/tests/test_login_security.py`.
- `frontend/src/components/auth/PasswordForm.test.jsx`.

## What staff see

- **The login screen** asks for a **username or email** and a **password**. It no longer shows a tile for every account, which used to tell anyone which usernames to guess.
- **Passwords** need at least 10 characters with both letters and numbers. The server also refuses:
  - common ones ("Password123", "madio12345"…);
  - ones made of a few repeated characters;
  - ones containing the person's name or username.

  The form shows a live checklist.
- **Sign in with Google** appears once `GOOGLE_CLIENT_ID` is set (see below). It works only for a Google account whose verified email is the **Email** on an active staff account (Role Manager → Edit user).
  - The first Google sign-in binds that Google account to the staff account. After that, another Google account with the same address can't open it.
  - Changing the email in Role Manager removes the binding.
- **Change password:** account menu (top right) → Change password. Every other device signed in as that person is signed out.
- **Forgot password:** an administrator sets a **temporary password** in Role Manager. The person signs in with it and must choose their own straight away. Their other sessions end.

## The switch from PINs (go-live)

Accounts created before this change have a 4-digit PIN and no password.

1. The person types their username and **their PIN in the password box**.
2. The session that opens can do only one thing: choose a password. The server answers 403 "Choose your new password first." to every other request, and the app shows the **Choose your password** screen.
   - A session already open on a phone from before the change gets the same screen at the next page load.
3. Once they save a password, **the PIN is deleted** and stops working. Their other sessions end.

Role Manager marks accounts still on a PIN as **PIN only**. Those accounts can still be guessed at 4 digits, behind the lockout of 6 failed tries per 15 minutes, until they switch. So:
- chase them;
- or give them a temporary password, which deletes the PIN at once.

**Shared role logins** (MF, MAP, Accounting…): whoever signs in first chooses the password. Everyone else on that login is signed out and needs the new password from them. Better: give each person their own login.

**Emergency switch:** `ALLOW_PIN_SESSIONS=1` on the API lets PIN sessions work as before. Use it only if the switch-over itself breaks, and remove it afterwards. The test suite runs with it on (`tests/conftest.py`) except `test_login_security.py`.

## Signed-in devices and shared computers

**Code:** `backend/sessions.py`, the "Signed-in devices" block in `server.py`, `components/auth/DevicesDialog.jsx`
and `IdleSignOut.jsx`. **Tests:** `test_login_security.py`, `IdleSignOut.test.jsx`.

- **Every sign-in is a row in `sessions`** (password, PIN, Google or company switch).
  - The token carries its id as `sid`.
  - A row holds: device (from the browser's User-Agent, e.g. "Chrome on Android"), IP, when it signed in and when it
    was last active (written at most every 5 minutes), and whether it is a shared computer.
  - `auth.get_current_user` asks `sessions.check` on every request. The answer is cached for a minute, so this costs
    no extra database read.
- **Account menu → Signed-in devices** lists the person's live sessions. Each can be signed out.
  **Sign out of all other devices** ends every other session. It also ends tokens from before this list existed
  (`users.sessions_revoked_at`), and this device gets a fresh token.
- **Log out** now ends the session on the server too (`POST /auth/logout`), so a copied token stops working.
- **Administrators:** Role Manager → Edit user → **Sign out everywhere**
  (`POST /auth/users/{id}/sign-out-everywhere`, same company only, audited). Use it for a lost phone or someone leaving.
- **Shared computers:**
  - Ticking **This is a shared computer** at sign-in marks the session shared. The browser remembers the tick.
  - The session ends after the company's limit without use. Role Manager → Shared computers
    (`/admin/security-settings`, 1–24 hours, default 4).
  - The browser enforces it while a tab is open (`IdleSignOut`, activity shared across tabs). The server enforces it
    on the session's next request, which covers a closed tab or a copied token.
  - The sign-in screen then says why the person was signed out.
  - Personal phones and laptops are never timed out.
- `sessions` is sign-in state like `users` and `login_throttle`. Rows are read and written only by the signed-in
  person's own id (or an administrator of the same company), and each row carries `tenant_id`.

## Setting up Sign in with Google (once, by the owner)

1. Go to [Google Cloud console](https://console.cloud.google.com/) → APIs & Services → **OAuth consent screen**.
   - Choose External.
   - App name "MADIO CRM", with support and developer email.
   - Scopes: only the defaults (`openid`, `email`, `profile`).
   - Publish the app. Sign-in-only apps with the default scopes need no Google review.
2. Go to **Credentials** → Create credentials → **OAuth client ID** → type **Web application**.
   - **Authorised JavaScript origins:** `https://crm.madio.in` and `https://staging.madio.in`.
   - No redirect URIs are needed, because the button uses Google Identity Services pop-up / One Tap.
3. Copy the **Client ID** (`…apps.googleusercontent.com`). It is public, since it ships in the page, and there is **no client secret** to store.
4. On Render, set `GOOGLE_CLIENT_ID` on `madio-crm-api` (and `madio-crm-api-staging` to try it there first). The service restarts, and the login screen shows the Google button.
5. In Role Manager, put each person's Gmail address in **Email**.

## How it is enforced (server)

- **`POST /auth/login`** `{username, password}`:
  - `username` may be the username or the account's email, case-insensitive and matched literally.
  - `pin` is still accepted as the field name, for older app copies.
  - Errors are always "Invalid username or password". An unknown name costs the same bcrypt time as a wrong password.
  - Each failure counts against the account and the source IP (`login_throttle`, persisted).
  - The token carries `amr`: `password`, `pin`, `google` or `switch`.
- **`auth.password_setup_required`:**
  - true for an `amr=pin` session;
  - true for an account with `must_change_password` (a temporary password);
  - true for an old session of an account with neither a password nor Google.

  `get_current_user` then allows only `/api/auth/me` and `/api/auth/set-password`.
- **`POST /auth/set-password`** `{current, new_password}`:
  - `current` is always required: the PIN or the password.
  - It sets `password_hash` and `password_changed_at`, removes `pin_hash` and `must_change_password`, and writes to the audit log.
  - Tokens issued before `pin_changed_at` / `password_changed_at` are refused.
- **`POST /auth/google`** `{credential}`:
  - Checks Google's signature (keys from `googleapis.com/oauth2/v3/certs`, cached), the audience (our client id), the issuer and expiry, and `email_verified`.
  - An email on several accounts signs in only when they are linked accounts (`linked_user_ids`), with the owner's company first. Otherwise it answers 409, and the person uses their username.
- **`GET /auth/config`** (public) returns `{google_client_id, password_min_length}`.
- **`GET /auth/roles`** now returns `[]`.
- **Secrets never leave the server.** `auth.SECRET_FIELDS` covers `pin_hash`, `password_hash`, `finance_privacy_pin_hash` and `google_sub`. Every user listing goes through `auth.public_user` / `auth.NO_SECRETS`, and `/auth/users` shows `has_password` and `google_linked` instead.
- **Administrators:**
  - `POST /auth/users` takes a temporary `password`. A PIN is still accepted, and that person then chooses a password at first sign-in.
  - `PUT /auth/users/{id}` with `password` sets a temporary password. A `pin` is refused once the account has a password.
- **New companies** (`POST /tenants`) still get a one-time admin PIN, and that admin chooses a password at first sign-in.

## Test scripts

`tests/e2e_signin.py` signs the HTTP scripts in the way a person does: password, else the PIN once and then a new password.
- **CI** passes `E2E_ADMIN_PASSWORD` / `E2E_USER_PASSWORD`, so the scripts that run later on the same server sign in with the password.
- **The staging smoke job** needs the GitHub secrets `STAGING_E2E_ADMIN_PASSWORD` and `STAGING_E2E_USER_PASSWORD`; without them it is skipped. On its first run it switches the staging PIN accounts to those passwords.
- **`tools/role_migration_report.py`** reads `CRM_ADMIN_PASSWORD`.
