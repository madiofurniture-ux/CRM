# Go-live sprint status: release hardening

The persistent checkpoint for the release-hardening sprint. Each checkpoint says
what changed, which tests actually ran, what is still unverified, and the
single next action. A gate is only marked **PASS** with evidence in this file.

- **Working branch:** `claude/release-hardening-2026-10`, cut from `8adf68d`
  (the verified state of `main` on 2026-10-11). Nothing here is merged to `main`.
- **Not done without explicit approval:** merging, pushing to `main`,
  deploying, or touching production data (including importing the TREZURE
  brochure or re-pricing the live Virtual Catalogue).
- **Test data:** synthetic only. The sandbox cannot reach the production
  hosts (`crm-9p8.pages.dev`, `madio-crm-api.onrender.com`, `crm.madio.in`:
  the egress proxy refuses the connection), so nothing below was run against
  live data.

## Release gates

| # | Gate | Status | Evidence | Next |
|---|---|---|---|---|
| 1 | Backend regression suite | **PASS locally, not in CI** | 1,413 passed (Python 3.11, `requirements.txt` + `mongomock_motor` only; 926 before Phase 3.1). CI's "Unit tests" step runs 2 of the test files (66 tests). | 3.4: run the whole suite in CI |
| 2 | CI: HTTP e2e + tenant isolation | **PASS** | GitHub Actions run `38106562133` on `b17aac1` (branch `claude/release-hardening-2026-10`): every step success, log ends `isolated 36 leaking 0 unproven 0 write-leaks 0`. Run `38104338114` on `3e6e4d8` was the first green run of this workflow ever (201 earlier runs, none green). | Merge needs approval (not requested) |
| 3 | Tenant-safety guard (no unscoped `find({})`) | **PASS** | CI step run locally: exit 0. | n/a |
| 4 | Frontend production build | **PASS locally** | `CI=true craco build` at `8adf68d` compiled with no warnings. Cloudflare Pages check run on `8adf68d`: "Deployed successfully". | 3.4: confirm which host serves production |
| 5 | Auth, role/module permissions, inactive users | **PASS for what is listed in Checkpoint 3; one decision open (F14)** | Deactivated accounts locked out; the role matrix enforced on money and workflow routes; roles/teams admin-only to change; PIN change ends sessions; 487 new tests, each gate mutation-checked. Accounts with **no Role** are still governed only by the screens their `pages` list shows (F14). | Owner decision F14 |
| 6 | Tenant isolation coverage | **PASS** | HTTP job: 36 isolated, 0 leaking, 0 unproven, 0 write-leaks (was 20 / 0 / 10 / 0). Static audit of 716 queries on tenant collections: 1 real defect found and fixed; the 30 call sites it cannot prove scoped were read by hand and recorded with their reason (29 list entries); a new unscoped query now fails the build (`test_tenant_scope_audit.py`). | n/a |
| 7 | Persistent document storage and file access | **PASS in code; production setting UNVERIFIED** | On a host that wipes its disk (Render sets `RENDER=true`) the CRM now refuses an upload (503) instead of losing it; S3 (unfinished) and a mistyped backend are refused too; a file follows its record and only PDFs/images open in the browser (Checkpoint 4). Whether `STORAGE_BACKEND=sharepoint` and the `SHAREPOINT_*` values are set on Render is not readable from here (the Render API returns no environment). | **Owner: open Admin → Storage status after deploy** |
| 8 | Truthful email / WhatsApp / SMS statuses | **PASS in code** | SMS and e-mail log "Not sent" (no provider); WhatsApp logs "Not sent" with no credentials, "Sent" only when the Cloud API accepted it, "Failed" with the provider's error; click-to-chat logs "Opened in WhatsApp". 17 tests. | Real delivery receipts are not tracked (documented) |
| 9 | Quotation approvals, order conversion, payments, stock, project costing | NOT STARTED | Existing unit tests only. | Phase 3.3 |
| 10 | HR / payroll permissions | NOT STARTED | | Phase 3.3 |
| 11 | Deploy config, feature-flag consistency | NOT STARTED | | Phase 3.4 |
| 12 | Backup / restore readiness | NOT STARTED | | Phase 3.4 |
| 13 | Staging smoke test | **BLOCKED** | No staging environment is known, and production is unreachable from the sandbox. | Needs a staging URL from the owner |
| 14 | Live catalogue data (TREZURE import / re-price) | **NOT DONE, not authorised** | Needs the live version confirmed, existing data inspected, and the operation reviewed and approved. | Owner approval |

## Checkpoint 1: current state (read-only), 2026-10-11

| Claim from the previous session | Result | Evidence |
|---|---|---|
| Work is on `main` at `8adf68d` | Verified | `HEAD`, `origin/main` and `origin/claude/madio-crm-context-q7nc4m` all `8adf68d`; tree clean. |
| `8adf68d` contains the catalogue changes | Partly: it is docs only | The code is in `09b6166..8adf68d` (5 commits, 30 files, +3,096 / -172). |
| 926 tests pass, 17 of them new | Verified | 17 added `test_*` functions in that range; 926 passed at `HEAD`. |
| Render deploy live | Verified | Render API: deploy `dep-db4tqpn40ujc73bubup0` for `8adf68d` is `live`; service `madio-crm-api`, plan `free`, auto-deploys `main`. |
| Frontend deployed | Build verified, serving not | Cloudflare Pages check run on `8adf68d`: success (preview `c7753c42.crm-9p8.pages.dev`). No Netlify status on the commit. The production hostname is unconfirmed. |
| HTTP scripts fail on `main` before these changes | Verified, and stronger | `backend tests` failed on all 201 runs since 2026-08-11. It has never passed. Failing step: "HTTP / tenant-isolation tests". |
| They fail in inventory / stock-movement setup | Not what CI shows | In CI the first script stops at its first request (`admin can log in got 401`) and the second never runs. The inventory and stock-movement failures only appear once PINs are seeded. |
| TREZURE seeded in the live CRM | Not done | No import or re-price was run. |

Release and gap documents are stale (see F4). `docs/GOLIVE_SPRINT_STATUS.md` (this file) did not exist.

## Checkpoint 2: the red CI HTTP job, 2026-10-11

### Root causes

Every cause is in the job's setup or in test fixtures that drifted from the
application's own rules. No application code changed.

| # | Symptom | Root cause | Introduced | Fix |
|---|---|---|---|---|
| 1 | `admin can log in got 401`; e2e aborts, isolation never runs (every CI run) | The job never seeds PINs and `seed.py` (by design) never hardcodes one, so the scripts' `admin / 1234` does not exist | The workflow has never set `SEED_PINS` | Job makes throwaway PINs per run (`SEED_PINS`, `E2E_ADMIN_PIN`, `E2E_USER_PIN`); the isolation script now reads the same env vars; both scripts run and the step fails if either fails |
| 2 | `POST /api/inventory` 422 `vendor_code Field required`, then `KeyError: 'id'` crash that hid everything after it | `vendor_code` is mandatory on create (`InventoryCreate`; pinned by `test_models.py`; the inventory form enforces it). The e2e payload omitted it | 2026-09-09 (`c661833`) | Payload sends a **decoy** `vendor_code`, so the check also proves the server derives it from `vendor_id`; a failed create now reads as a FAIL |
| 3 | Isolation seed: `stock_movements POST failed (400)` | A movement must name an existing product in the tenant ("Product (SKU) not found in inventory"). The seed used a made-up SKU | 2026-10-01 (`e91887b`, inventory hardening) | Seed an inventory item first. Also makes `/api/inventory` read and cross-tenant PUT/DELETE isolation provable (was unproven) |
| 4 | `conversion carries the visitor's remarks forward plus a note ... got Sofa` | The check expects `lead.remarks` to be a list of two entries. It is a plain string (`LeadBase`); history is served as `remarks_history`. The check could never have passed against the code it was written with | 2026-09-09 | Asserts what the API returns (remark = the requirement; first `remarks_history` entry = the requirement). The unimplemented carry-forward is recorded as F1 |
| 5 | `workflow list covers every entity got 200 11` | Hardcoded `== 7`; the app declares 11 (`tenancy.WORKFLOW_ENTITIES`) | Entities grew from 7 (09-30) to 11 (by 10-04) | Compares with the declared list (stricter than a count) |

### Baseline: the original scripts on older commits

Run with `SEED_PINS=Admin:1234,MF:2222` so login works, using each commit's own scripts.

| Commit | Date | e2e | Isolation |
|---|---|---|---|
| `c661833` | 09-09 | server cannot start (`NameError: Literal` in `models.py`) | not run |
| `518d701` | 09-11 | 55 pass / 4 fail, then crash | seed fails: `leads` 400 |
| `6d14ec7` | 09-30 | 55 pass / 4 fail, then crash | **passes** (18 isolated, 12 unproven) |
| `22d1a77` | 10-04 | 77 pass / 2 fail, then crash | seed fails: `stock_movements` 400 |
| `1d362c2` | 10-10 (before the catalogue commits) | 77 pass / 2 fail, then crash | seed fails: `stock_movements` 400 |

The failures at `1d362c2` are identical to those at `8adf68d`: none comes from the catalogue work.

### Result after the fix (commit `3e6e4d8`)

Run in a CI-parity environment (Python 3.11.15, `backend/requirements.txt` +
`mongomock_motor`), with the workflow's own step text extracted from
`.github/workflows/backend-tests.yml` and run under `bash --noprofile --norc -e -o pipefail`:

| CI step | Result |
|---|---|
| Guard against unscoped tenant queries | exit 0 |
| Unit tests (`test_lifecycle.py`, `test_tenancy.py`) | 66 passed |
| HTTP / tenant-isolation tests | exit 0: e2e **118 passed / 0 failed / 0 skipped**; isolation **20 isolated, 0 leaking, 10 unproven, 0 write-leaks** |
| Full suite (not run by CI today) | 926 passed |

**GitHub confirmation:** run `38104338114` (branch push of `3e6e4d8`): every step
succeeded, including "HTTP / tenant-isolation tests"; its log ends with
`isolated 20   leaking 0   unproven 10   write-leaks 0`.

### The fixed tests still catch real breaks

Three deliberate breaks, made only in a scratch worktree, all failed the step:

| Break | Caught by |
|---|---|
| Server trusts the client's `vendor_code` | e2e: `inventory item resolves vendor + vendor_code` and the regular-user view (the old payload, without a decoy, could not detect this) |
| Conversion drops the visitor's requirement | both new conversion checks |
| Tenant scoping removed for `inventory` | isolation: `LEAK /api/inventory`, `WRITE-LEAK inventory PUT/DELETE`, and the record vanished (coverage that did not exist before) |

### Reproduce

```bash
python3 -m venv /tmp/civenv && /tmp/civenv/bin/pip install -r backend/requirements.txt mongomock_motor
cd backend && source /tmp/civenv/bin/activate
export E2E_ADMIN_PIN=<4 digits> E2E_USER_PIN=<4 digits> SEED_PINS="Admin:$E2E_ADMIN_PIN,MF:$E2E_USER_PIN"
python tests/run_local_server.py --port 8899 &
python tests/test_api_e2e.py --base http://127.0.0.1:8899
python tests/test_tenant_isolation_api.py --base http://127.0.0.1:8899
```

## Open findings

| # | Finding | Impact | Status |
|---|---|---|---|
| F1 | Converting a visitor to a lead does not copy the visitor's own remark entries (e.g. "Wants a quote") into the lead's `remarks_history`; only the requirement is carried. The old e2e check described the copy, but it was never built. | Low: nothing is lost (the visitor keeps them, and the lead links back by `visitor_id`), but the lead's timeline starts without them. Not money, security or stock. | **Product decision needed.** Not changed in this sprint. |
| F2 | CI runs 2 of 74 test files; the other 924 tests (incl. all permission, quote, payment and stock tests) never run in CI. | A regression there would ship green. | Phase 3.4 |
| F3 | 10 endpoints were "unproven" for tenant isolation (architects, tasks, invoices, meets, petty-cash, outstanding, reports, alerts, dashboard stats, payroll): the test tenant had no record there. | Isolation held by design but was not demonstrated. | **Resolved** in Phase 3.1: all proven (see Checkpoint 3). |
| F4 | `DIFFERENTIAL_GAP_ASSESSMENT.md` (09-18), `MODULE_READINESS_MATRIX.md` (09-19), `V1_1_RELEASE_NOTES.md` (09-18, "589 passing") predate about three weeks of work (and parts contradict `BRANCH_REVIEW_2026-10.md`). `GO_LIVE_V1_CHECKLIST.md` still has unchecked deploy boxes. | Misleading as a current gap list. | Treat as history; re-derive gates here. |
| F5 | A git stash from earlier work ("go-live sealed-file auto-load", touching `go_live_import.py`, `requirements-prod.txt`, `server.py`, `test_go_live_import.py`) exists. | None. | Untouched; owner to decide. |
| F6 | Render service is on the `free` plan: ephemeral disk, one instance. A `keep backend alive` workflow pings it. | Uploaded files are lost on restart or redeploy unless `STORAGE_BACKEND` is `s3` / `sharepoint`. | Gate 7 |

| F7 | `roles` was writable by any signed-in user: a Role granting only `leads: view` could `PUT` its own Role to grant everything and was then let into every module the matrix guards. | **Critical**: the whole permission system could be rewritten by anyone. | **Fixed** (admin-only to change roles and teams). |
| F8 | Money and workflow routes ignored the matrix: any signed-in role could record or delete payments, re-price or revise quotes, move a project's stage, convert leads, read receivables, reports, the dashboard totals, the alert list and global search. | High: a limited Role could change money. | **Fixed** (Checkpoint 3). |
| F9 | `POST /api/webhooks/whatsapp` was public with no signature check: anyone could write "customer messages" into a journey. | Medium: forged messages in customer timelines, unbounded writes. | **Fixed**: off until `WHATSAPP_APP_SECRET` + `WHATSAPP_TENANT_ID` are set; verifies Meta's HMAC. |
| F10 | The reminder worker read and wrote a lead by id alone, across companies. | Low today (internal task ids), but a cross-tenant write path. | **Fixed**. |
| F11 | Changing a PIN did not end sessions already issued (7-day tokens). | Medium: a leaked or lost-phone session outlived the reset. | **Fixed**. |
| F12 | A deactivated account kept working: sign-in, held tokens, and a deactivated administrator's admin routes. | High. | **Fixed** (`e43bf30`). |
| F13 | `POST /projects/{id}/daily-logs` answered 404 for a project with no `completion_percentage`, which is what `start-project` creates. | Site supervisors could not log on such projects. | **Fixed**. |
| F14 | **Decision needed.** An account with **no Role** (every account that existed before Roles) is governed only by its `pages` list, and the `pages` list is enforced by the screens, not by the API. A page-restricted login (reception, say) can call any route a full-access user can. Giving the account a Role makes the matrix govern it everywhere. | Medium: insider-only (needs a token and a tool), but it is the remaining gap between what the screens promise and what the API allows. | **Open.** Recommendation: before go-live give every non-admin person a Role in Role Manager. Enforcing `pages` in the API for Role-less accounts risks locking people out of pickers that read across pages, so it was not done blind. |
| F15 | Logins are 4-digit PINs. The lockout (6 tries per 15 minutes per username) is held in the process's memory, so it resets on every restart or sleep of the free Render instance, and `GET /api/auth/roles` lists every username (and which is "Full access") for the login tiles. | Medium: an admin PIN is guessable over days. | **Open.** Recommendation: PINs of 6+ digits for admin and accounts; a shared lockout store when the service is no longer single-instance. |
| F16 | The customer notification log recorded "Sent" for SMS and e-mail (never sent) and for WhatsApp when no provider was configured; and every automated WhatsApp send carried a 10-digit number the Cloud API rejects. | Medium: a false record that a customer was told. | **Fixed** (Checkpoint 4). |
| F17 | `POST /api/v1/payments` writes the payment before it checks the order exists, so a 404 leaves an orphan payment in the ledger. | Medium: money records out of step with orders. | Phase 3.3 |
| F18 | Quote lines are permission-checked (and add/edit are scoped to the quote's owner) but their list and delete are not owner-scoped for a Role limited to its own records. | Low. | Phase 3.3 |
| F19 | An uploaded .html or .svg was served with the type the uploader declared, and the app opens files through a blob URL on its own origin: script in an uploaded page ran beside the sign-in token (stored XSS). | **High.** | **Fixed** (Checkpoint 4). |
| F20 | One `documents` grant opened every file in the company, whatever record it belonged to (a payment proof, another rep's lead). | Medium. | **Fixed** (Checkpoint 4). |
| F21 | On Render's free plan an upload was accepted, shown, and lost at the next restart; `STORAGE_BACKEND=s3` could never be read back and needs boto3, which production does not install. | High: silent loss of customer files. | **Fixed** (refused with a reason). |

## Checkpoint 3: authentication, role/module permissions, tenant isolation (Phase 3.1), 2026-10-11

Branch `claude/release-hardening-2026-10`; five commits after `9c19035`, nothing on `main`.

### What changed

| Commit | Change |
|---|---|
| `e43bf30` | **Deactivated accounts**: cannot sign in (403), a token they hold stops working on the next request (401), a deactivated administrator loses the admin routes (the permission engine used to wave admins through before checking `active`), and they are hidden from the login tiles. |
| `3039f32` | **The role matrix reaches the money and workflow routes.** Payments (list, record, order payment, delete), finance payments, outstanding: `sales`, `invoice-gen` or `cashbook`, company-wide totals need an all-records grant, a rep limited to own orders records only against those. Quotes by id / PDF / workspace / follow-ups need `quotes: view` within scope; save-total and revise need `quotes: edit`. Lead→quote, start project, survey→quote, visitor→lead need the modules each touches. Project stage and daily logs need `projects` (already enforced by the delivery routes but not grantable in Role Manager; now it is, and `DEFAULT_ROLES` carry it). Reports, command centre, pipeline and revenue analytics, data health, division pulse need `analytics` or the money modules, company-wide. **`roles` and `teams` are administrator-only to change** (F7). Vendors and floors need `inventory`, commission rules `commissions`, quote lines and D&W openings `quotes` (a line cannot be added to or re-priced on a quote outside the caller's scope). Global search and the customer journey return only what the Role may open. |
| `cf481f2` | The dashboard totals, the alert list, the project list, customer lookups, stakeholder search, stock summary, inventory analytics, notification log and agent conversations are built from what the Role may open, within its own / team / all scope. |
| `f95b422` | **WhatsApp webhook** verifies Meta's signature and is off without its secret (F9); **reminder worker** stays inside its tenant (F10); **static tenant-scope audit** of every query on a tenant collection, as a test; the isolation job now seeds architects, tasks, invoices, meets, petty cash, a payroll period and a sale and quote, and checks the totals endpoints for leaks. |
| `b17aac1` | **A new PIN ends that person's sessions** (F11). |

Administrators and accounts without a Role behave as before, except that only an administrator may change roles and teams.

### Tests that actually ran

| What | Result |
|---|---|
| Backend suite, CI-parity venv (Python 3.11.15, `requirements.txt` + `mongomock_motor`) | **1,413 passed** (926 before; 487 new: role gates 315, reference-data writes 152, inactive users 8, PIN change 4, webhook 4, scope audit 3, reminder worker 1) |
| CI HTTP step as GitHub runs it (extracted from the workflow, `bash -e -o pipefail`) | e2e **118 passed / 0 failed**; isolation **36 isolated, 0 leaking, 0 unproven, 0 write-leaks** |
| GitHub Actions, run `38106562133` on `b17aac1` | every step success |
| Frontend `CI=true npm run build` (after the Role Manager and sign-in context edits) | exit 0 |
| All-GET sweep as a Role that grants only `leads: view` | routes answering 200: 59 → 44; what is left is reference data every screen reads (picklists, tenant config, staff directory, own attendance, workflows) plus money-request and HR routes (Phase 3.3) |

Each gate was mutation-checked by deliberately removing it in a scratch copy and confirming the new tests fail: roles writable by anyone again (19 failures), payment POST ungated (3), quote read ignoring scope (1), an unscoped query added (audit fails), two totals endpoints unscoped (isolation job prints `LEAK` and exits 1).

### What this changes on deploy (owner action)

1. **Role Manager**: MADIO's existing Roles were seeded before `projects` existed, so a Role that should manage projects needs **Projects** ticked (new tenants get it from `DEFAULT_ROLES`). Accounts with no Role are not affected.
2. Anyone whose PIN is changed from now on is signed out; nobody is signed out by the deploy itself.
3. The inbound WhatsApp webhook stays **off** until `WHATSAPP_APP_SECRET`, `WHATSAPP_TENANT_ID` and `WHATSAPP_VERIFY_TOKEN` are set on Render (it was never configured in `render.yaml`).
4. A Role's data scope defaults to "own" in Role Manager. Company-wide reports and totals need a grant with scope **All**.

### Unverified or blocked

- Nothing was run against production (unreachable from here), so which accounts have a Role, which `STORAGE_BACKEND` and `JWT_SECRET` are set on Render, and whether the webhook is subscribed in Meta are unconfirmed.
- Pages other than the ones listed still use the screens' `pages` grant only (F14).

### Next action

Superseded by Checkpoint 4 below.

## Checkpoint 4: documents, storage and message statuses (Phase 3.2), 2026-10-11

Commits `783db63`, `72b3d0a`, `d92f95f` on `claude/release-hardening-2026-10`.

### What changed

| Area | Change |
|---|---|
| Who may open a file | Upload, list, open and delete now need the `documents` grant **and** the module of the record the file hangs off (leads, quotes, sales, projects, customers, architects; the money modules for payments). For leads, quotes and sales the record must be inside the Role's own / team / all scope; outside it, it reads as absent. Administrators and accounts without a Role are not narrowed. |
| What a browser is told | Only PDF, JPEG, PNG, WebP and GIF are served inline; everything else is `application/octet-stream` + attachment + `nosniff`, whatever the uploader declared. An upload whose declared image/PDF type does not match its first bytes is stored as an opaque download. The bytes are never altered. (F19) |
| Where files go | `storage.save` refuses to write to a disk that is about to be wiped: on Render (`RENDER=true`) the local backend answers 503 "File storage isn't set up…" on document uploads, catalogue uploads and generated catalogues. `STORAGE_LOCAL_IS_PERSISTENT=1` says a real disk is mounted; `REQUIRE_PERSISTENT_STORAGE=1` asks for the same refusal anywhere. S3 (unfinished: files could not be read back and boto3 is not installed in production) and a mistyped `STORAGE_BACKEND` are refused with a reason. The server logs "File uploads are switched off" at start-up and `GET /api/ready` shows `storage {backend, persistent}`. (F21) |
| What the message log says | `Sent` = WhatsApp accepted it; `Failed` = refused or raised (with the provider's error); `Not sent` = no provider connected (always the case for SMS and e-mail); `Opened in WhatsApp` = a click-to-chat press. An unknown channel is `Failed`, not sent via WhatsApp under another name. The recipient is sent as `91XXXXXXXXXX` (the CRM stores bare 10 digits, which the API rejects). The Notification Log tab shows the reason beside a failure. (F16) |

### Tests that actually ran

| What | Result |
|---|---|
| Backend suite, CI-parity venv | **1,454 passed** (1,413 at Checkpoint 3; 41 new: documents 22, storage 12, messages 7) |
| CI HTTP step as GitHub runs it | e2e **118 / 0**; isolation **36 / 0 / 0 / 0** |
| Frontend `CI=true npm run build` | exit 0 ("Compiled successfully") |
| Mutation checks | serving the declared type again: 9 failures; opening a file without the record check: 1 failure |
| Secret scan of tracked files and all branches' history | no private keys, database URLs with passwords, cloud keys or tokens; only variable names and test dummies. The SharePoint client secret is not in the repository. |

Two existing tests changed because they pinned the false behaviour (WhatsApp unconfigured returned "Sent"; a click returned "Sent (manual)"); the contract they now assert is stricter. A third (`STORAGE_BACKEND=local` warning) is unchanged.

### What this changes on deploy (owner action)

1. **Uploads on Render are refused until SharePoint is connected.** If production currently has no `STORAGE_BACKEND=sharepoint` with the four `SHAREPOINT_*` values, every attachment upload will answer "File storage isn't set up" after this deploys. That is deliberate (those files were being lost) but it will be noticed. After deploy, open **Admin → Storage status** (`GET /api/admin/storage/status`) and confirm `"ok": true`. Files uploaded earlier to the server disk are already gone after any restart; their rows still exist.
2. WhatsApp: until `WHATSAPP_TOKEN` and `WHATSAPP_PHONE_ID` are set on Render, every automated customer message is logged `Not sent` (previously it said `Sent`). Nothing was being delivered before either.
3. The old "Sent (manual)" rows stay as they are; the screen shows them as neutral.

### Unverified or blocked

- The production values of `STORAGE_BACKEND`, `SHAREPOINT_*`, `WHATSAPP_*` and `JWT_SECRET` (the Render API available here returns no environment; Phase 3.4 will look at the service logs for the start-up warnings).
- A real SharePoint round trip was not run (no credentials, by design); the Graph calls are covered by the existing mocked tests only.
- Delivery and read receipts for WhatsApp are not tracked, so `Sent` never means "delivered".

### Next action

Phase 3.3: quote approvals, order conversion, payment integrity (F17), stock movements, project costing, money-request and HR/payroll permissions.
