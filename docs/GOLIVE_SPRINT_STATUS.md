# Go-live sprint status: release hardening

> **Status 2026-10-17:** historical record of the release-hardening sprint (Checkpoint 8, 2026-10-11, branch `claude/release-hardening-2026-10`, since merged). The current gate status and issue register for `main` = `1939264` are in [`GO_LIVE_AUDIT_2026-10-17.md`](GO_LIVE_AUDIT_2026-10-17.md).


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

## Release gates (as of Checkpoint 8)

Status words: **PASS** = evidence in this file; **PASS in code** = tested here, not yet seen on a deployed server;
**OPEN** = needs the owner; **NOT VERIFIED** = no evidence yet. A gate is never PASS on intention.

| # | Gate | Status | Evidence | Owner action |
|---|---|---|---|---|
| 1 | Backend regression suite | **PASS** | 1,580 passed locally as CI runs it; CI runs the whole suite on every push (run `38126386283` on `2e80f23` green; run `38128995598` on `b4822f2` green) | none |
| 2 | CI: HTTP e2e + tenant isolation + staging smoke (steps 1 to 18) | **PASS** | e2e 125/0/0, isolation 36 isolated / 0 leaking, smoke 91/0 against an in-memory server | none |
| 3 | Tenant-safety guard (no unscoped query) | **PASS** | guard step exit 0; static audit of every query is a test | none |
| 4 | Frontend production build | **PASS** | `CI=true npm run build` exit 0; `frontend` CI job green | confirm which host serves production |
| 5 | Auth, Roles, inactive users, sessions | **PASS in code** | F14 fixed: no valid Role, no module access; migration previewed (`docs/ROLE_MIGRATION_PREVIEW.md`) but **not applied** | approve and run the migration at deploy (or set the bridge first) |
| 6 | Tenant isolation coverage | **PASS** | 36 / 0 / 0 / 0; project-keyed records follow project visibility | none |
| 7 | Document storage and file access | **PASS in code; production setting NOT VERIFIED** | uploads refused where storage would be lost; types served safely | connect SharePoint (own test folder on staging) and check Admin > Storage status |
| 8 | Truthful message statuses | **PASS in code** | *Not sent* unless the provider accepted it | none until WhatsApp is connected |
| 9 | Quotes, orders, payments, stock, project costing | **PASS in code** | one order per quote under a double press; payments follow money; stock floor; F22 fixed (Checkpoint 8) | confirm the project ownership rule |
| 10 | HR / payroll permissions | **PASS in code** | 25 HTTP tests; payroll and leave are Role Manager rows | none |
| 11 | Deploy config, feature flags | **PARTIAL** | module lists tested against each other; `/api/ready` shows the running commit and the Role-less bridge; module switches still hide screens only (F26) | verify Render environment values (list in `docs/STAGING_SMOKE_PLAN.md` A3) |
| 12 | Backup tool and recovery | **TOOLS DONE; RECOVERY NOT VERIFIED** | `db_backup.py` and `restore_drill.py` pass 19 tests on in-memory databases only. **No real isolated restore has succeeded.** Procedure: `docs/STAGING_SMOKE_PLAN.md` Part C | approve credentials and an isolated database, run the drill |
| 13 | Staging smoke test and isolation | **NOT VERIFIED** (plan, script and isolation check ready; waiting for approval) | script passes locally and in CI; not run on staging (unreachable, needs approval) | approve a staging deploy of the exact commit |
| 14 | Live catalogue data (TREZURE import / re-price) | **NOT DONE, not authorised** | the staging steps use a synthetic vendor only | separate approval after inspecting live data |
| 15 | Repository confidentiality | **PARTLY RESOLVED, still OPEN** | verified 2026-10-11: repository **private**. Still open: `main` protection cannot be enforced on the free plan (GitHub 403); the detached public fork is unverified; no evidence the SharePoint secret was rotated (Checkpoint 10) | upgrade to GitHub Pro or set Render to deploy after CI passes; delete the fork; rotate the secret and show non-secret proof |

**Not production-ready**: gates 12, 13, 14 and 15 have no passing evidence.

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
| F2 | CI ran 2 of 74 test files; the other 924 tests (incl. all permission, quote, payment and stock tests) never ran in CI. | A regression there would ship green. | **Fixed** (Checkpoint 6). |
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
| F14 | **FIXED (Checkpoint 7).** An account with **no Role** (every account that existed before Roles) is governed only by its `pages` list, and the `pages` list is enforced by the screens, not by the API. A page-restricted login (reception, say) can call any route a full-access user can. Giving the account a Role makes the matrix govern it everywhere. | Medium: insider-only (needs a token and a tool), but it is the remaining gap between what the screens promise and what the API allows. | **Fixed**: no valid Role, no module access; migration preview/apply and a logged bridge switch (`docs/ROLE_MIGRATION.md`). |
| F15 | Logins are 4-digit PINs. The lockout (6 tries per 15 minutes per username) is held in the process's memory, so it resets on every restart or sleep of the free Render instance, and `GET /api/auth/roles` lists every username (and which is "Full access") for the login tiles. | Medium: an admin PIN is guessable over days. | **Fixed (Oct 2026):** passwords of 10+ letters and numbers or Sign in with Google; a PIN works once, only to choose a password; the lockout is persisted (`login_throttle`); `/auth/roles` lists nobody. See `docs/LOGIN_SECURITY.md`. |
| F16 | The customer notification log recorded "Sent" for SMS and e-mail (never sent) and for WhatsApp when no provider was configured; and every automated WhatsApp send carried a 10-digit number the Cloud API rejects. | Medium: a false record that a customer was told. | **Fixed** (Checkpoint 4). |
| F17 | `POST /api/v1/payments` writes the payment before it checks the order exists, so a 404 leaves an orphan payment in the ledger. | Medium: money records out of step with orders. | **Fixed** (Checkpoint 5). |
| F18 | Quote lines are permission-checked (and add/edit are scoped to the quote's owner) but their list and delete are not owner-scoped for a Role limited to its own records. | Low. | **Open**, with F22. |
| F19 | An uploaded .html or .svg was served with the type the uploader declared, and the app opens files through a blob URL on its own origin: script in an uploaded page ran beside the sign-in token (stored XSS). | **High.** | **Fixed** (Checkpoint 4). |
| F20 | One `documents` grant opened every file in the company, whatever record it belonged to (a payment proof, another rep's lead). | Medium. | **Fixed** (Checkpoint 4). |
| F21 | On Render's free plan an upload was accepted, shown, and lost at the next restart; `STORAGE_BACKEND=s3` could never be read back and needs boto3, which production does not install. | High: silent loss of customer files. | **Fixed** (refused with a reason). |

| F22 | **FIXED (Checkpoint 7).** Projects ignored a Role's scope. The default Salesperson Role is `projects: own` and Sales Manager `team`, but no project route applies it, so they list every project, and through the project page see its costing (estimated and actual cost, gross profit, margin) and payment status. Costing is also readable by any `projects: view` Role by design (Accounts is meant to follow it). Projects have no reliable owner field (`sales_rep_id` is set only when a deal is won, `project_manager` only by hand), so enforcing "own" blind would hide projects from the people running them. | Medium: insider-only; margin visible to people who are not meant to see it. | **Fixed** with the rule: engineer, project manager, sales rep or creator, plus unassigned projects; project money for the authorised only. Owner to confirm the rule. |
| F23 | `projects.paid` can be typed on a project with no sales order; it is the payment figure the project page falls back to. With a sales order, payments are used. | Low. | Open, documented. |
| F24 | The public repository holds confidential business data: `backend/data/inventory.json` (643 items, 580 landing costs, 32 vendors), `sales.json` (80 orders, 43 customer names, purchase costs, vendors), `vendors.json` (25 supplier contacts) and the legacy `MADIO_CRM_v16.html` (customer names, localities). `main` is not protected and auto-deploys. | **High** (commercial confidentiality, personal data). | **Open, owner decision**: make the repository private; branch protection on `main`; history purge if wanted (not done); check whether the frontend host serves `/MADIO_CRM_v16.html` or `/backend/data/*.json` (not reachable from here). |
| F25 | There is no vendor-payments-against-PO feature (value, paid, balance per PO), which the spec lists under the Vendor module. | Medium: a spec gap, not a regression. | Open. |
| F26 | A company's switched-off modules (`tenant.enabled_modules`) and the frontend `featureFlags` hide screens only; the server does not refuse the routes. | Low while the Role matrix guards them. | Open, documented. |
| F27 | Order numbers are "highest + 1" over existing orders. Concurrent conversions are now serialised, but orders typed through `POST /sales`, invoices and quotes still number the same way. | Low. | Open. |
| F28 | Free-plan Render restarts (three instances in about 17 hours of logs); the login lockout lives in memory and resets with each (F15). | Medium. | Open. |
| F29 | No backup existed. | **High.** | **Tool and runbook added**; the drill is the owner's (Checkpoint 6). |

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
| Backend suite, CI-parity venv | **1,454 passed** (1,413 at Checkpoint 3; 41 new: documents 21, storage 13, messages 7) |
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

## Checkpoint 5: quotes, orders, payments, stock, costing, HR (Phase 3.3), 2026-10-11

Commits `2f49a8a`, `ad9ce68`, `8e9fd8c`. Every hole was reproduced by a test against the unchanged code first.

### What changed

| Area | Change |
|---|---|
| HR | Payroll, other people's attendance and leave no longer open to every login. A Role-less account reaches payroll only with the Payroll page (view/create/edit); approving stays with admin, accountant or a Role that grants it. Attendance and leave are your own unless you are HR. |
| Sales | `paid`, `balance`, `status` follow the payments recorded; staff cannot type them (an unchanged resend is fine); a new order starts unpaid; a changed value re-derives the balance. An administrator may correct `paid` (audit-trailed). |
| Payments | 0 or negative refused; an unknown order/invoice refused before anything is written (`POST /v1/payments` used to save, then 404). Split payments checked. Overpayment still allowed. (F17) |
| Quotes | A pending or rejected discount cannot be converted; Approve only signs it off (no order; Convert to Sale makes it); a converted quote answers 409 to a rejection; **converting twice at once, or two quotes at once, no longer makes duplicate orders or order numbers** (forced-interleave tests). |
| Stock | Issues, transfers and negative adjustments cannot go below zero; deleting a receipt already issued is refused. |
| Money requests | Nobody but an administrator approves, rejects or pays out their own request. |
| Project page | The summary returns receipts only with a money grant and quotations only with the Quotes grant. Costing: gates, other-company isolation, negative refusal and arithmetic are now tested. Who may see margin and project scope are decisions (F22). |

### Tests that actually ran

| What | Result |
|---|---|
| New: HR 25, payment integrity 24, money requests 3, project access 19 | 71 added; 6 of the project tests failed before the change |
| Backend suite, CI-parity venv, run as the workflow's step | **1,540 passed** |
| Mutation checks | HR old rule: 3 fail; each money rule removed: 4, 3, 3, 1 fail; order lock removed: 2 fail; receipts / quotes ungated: 3 each |

### Unverified or blocked

- Not run against production data. The order lock covers one server process (the current deployment); a second instance would need a unique index on `sales(tenant_id, quote_id)`, which was not created because it is a schema change on live data.
- Existing orders whose stored `paid` disagrees with their payments are not corrected (data operation, not authorised).

## Checkpoint 6: regression gates, deploy config, backups, staging (Phase 3.4), 2026-10-11

### What changed

| Area | Change |
|---|---|
| CI | `.github/workflows/backend-tests.yml` runs on every push and pull request (it ran only for `backend/**`), runs the whole suite instead of 2 files, and has a `frontend` job doing the production build with `CI=true` (warnings fail). |
| Registries | `test_module_registry.py` fails when the server's module list, routed screens, Role Manager rows and the screens' gated list disagree. It found `discussions` (page shown, then 403) and fixed it. |
| Backup | `backend/tools/db_backup.py` + 9 tests + `docs/BACKUP_RESTORE.md` (F29). |
| Render | Read-only: `madio-crm-api` and `madio-crm-api-staging` exist, both free plan, one instance, auto-deploy `main`. Logs since 09-20 show no missing-`JWT_SECRET` warning, no 500s, and no document uploads in 30 days. |

### Owner actions before go-live

1. **Repository visibility and `main` protection (F24)**: decide before anything else; the data in it is already public.
2. Render environment: confirm `JWT_SECRET`, `CORS_ORIGINS`, `STORAGE_BACKEND=sharepoint` with the four `SHAREPOINT_*`, `WHATSAPP_*` (only if wanted). **Rotate the SharePoint client secret that was pasted in chat earlier.**
3. In Role Manager tick Projects, Documents, Discussions for the Roles that need them; give every non-admin a Role (F14); decide F22.
4. Atlas: check the Backup tab; run the restore drill in `docs/BACKUP_RESTORE.md`.
5. Staging smoke test (gate 13).

### Next action

Owner review of this branch. Merge, deploy and any production data operation (including the TREZURE import and any re-pricing) remain unauthorised.

**The CRM is not declared production-ready.** Gates 13 and 14 have no evidence, gate 12 has no real drill, and F22 and F24 are open decisions.

## Checkpoint 7: confidentiality, F14, F22, recovery tooling (round 2), 2026-10-11

Starting from `5c31360`; commits `7f29b8c` (F14), `0ed6227` (F22) and the documentation and drill commit after them.

### 1. Confidentiality and credentials (`docs/SECURITY_FINDINGS.md`)
* Repository is **public**, `main` has **no protection**, and there is **one public fork** (created 2026-10-08). I have admin rights but the session's GitHub proxy refuses settings writes, so making it private and protecting `main` are **your manual steps**, written out exactly (including the free-plan limit on protecting a private repository and re-checking the Render and Cloudflare links afterwards).
* Sensitive files and when they entered history are listed (landing costs, customer names, supplier contacts, the legacy app). **No history was rewritten and nothing deleted**; a purge plan with a mirror-clone recovery copy is written for your approval.
* Scan of all history and the tree for private keys, cloud keys, tokens, JWTs, Azure-secret shapes, passworded database URIs: **no credential found**. The exposed SharePoint secret is not in Git. Actions logs of the release run could not be downloaded here, so they are not scanned.
* SharePoint secret: rotation and redeploy checklist written (no value requested or printed).

### 2. F14: a non-admin needs a valid Role
No Role, a deleted Role, another company's Role or a switched-off Role: every module is closed; sign-in and the screens say "No Role assigned". `ALLOW_ROLELESS_ACCOUNTS=1` is the logged, `/api/ready`-visible bridge. New non-admins must be given a real Role; a Role cannot be removed from them. `GET/POST /api/admin/role-migration` previews and applies Roles built from each account's page list (view/create/edit/delete, never approve/export; accounts needing review are skipped unless included; audit-trailed). Payroll and leave are now Role Manager rows; the Payroll page alone no longer makes someone HR; the Data Centre counts are admin-only. A sweep of all 170 GET routes as a Role-less account leaves only reference data and the person's own records.

### 3. F22: project money and ownership
Cost and margin, incentive, petty-cash budget and the pulse's site spend are shown, and costing edited, only by administrators, accountants, "Can see landing price" holders and Roles that open the Cashbook. A Role limited to own/team sees projects where it is engineer, project manager, sales rep or creator, plus unassigned projects; others read as absent and cannot be changed. **Why this rule:** `assigned_engineer` is the declared owner field (`workflow_rules.OWNER_FIELD`) but is empty on projects made by conversion or start-project, and `sales_rep_id` is set only when a deal is won, so no single field is reliable. Treating unassigned projects as visible avoids hiding work from the people about to be given it; it does expose unassigned projects' basics (not their money) to scoped Roles. **Please confirm or change this rule.**

### 4. Tests that actually ran
| What | Result |
|---|---|
| Backend suite as CI runs it | **1,569 passed** (1,540 at the start of this round: +31 role-required, +23 project access, +10 restore drill, +1 registry, and the access-matrix files' Role-less-account cases now assert refusal instead of access, which changes their parametrised count) |
| New focused security tests | `test_role_required.py` 31, `test_project_access.py` 44, `test_restore_drill.py` 10, registry +1 |
| Mutation checks | F14: 7 of 7 rules fail a test when removed; F22: 10 of 10; drill: 3 of 4 (the fourth is covered by a second layer) |
| CI HTTP step (e2e + isolation) | e2e **125 passed / 0 failed / 0 skipped** (now includes the migration flow); isolation **36 / 0 / 0 / 0** |
| Frontend `CI=true npm run build` | exit 0, "Compiled successfully" |
| Tenant guard step | exit 0 |
| GitHub Actions on the exact release commit | run `38126290668` on `e783f01`: jobs `test` and `frontend` both success. (This note is a later docs-only commit, checked by its own run.) |

### 5. What did not happen, and why
* Repository made private / `main` protected: proxy refusal; manual steps given.
* Real backup-and-restore drill: no MongoDB or Docker daemon here, no approved credentials; tools and one-command script are tested on in-memory databases only.
* Staging deployment and smoke test: needs your approval, and the sandbox cannot reach the service; plan written.
* TREZURE import / re-pricing / any production data change: not authorised, not done.

### 6. Unresolved risks and owner decisions
1. **SF-1..SF-4** (public repo, unprotected `main`, public fork, secret rotation) are open and are the most important items.
2. Run the Role migration at deploy (or set the bridge first), otherwise ordinary staff will see "No Role assigned". Seeded shared logins (`mf`, `map`, `mdw`, `accounting`, `reception`) are ordinary accounts without a Role.
3. Confirm the project ownership rule (section 3). Existing projects have mostly empty owner fields.
4. F15 (4-digit PINs, lockout resets on restart), F25 (no vendor payments against POs), F26 (module switches hide screens only), F27 (order numbers "highest + 1" outside conversion), F28 (free-plan restarts) remain.
5. Uploads on Render stay refused until SharePoint is connected.

### Next action
Do the four manual confidentiality steps in `docs/SECURITY_FINDINGS.md` (about 15 minutes), then tell me whether to (a) deploy this branch to staging and run `docs/STAGING_SMOKE_PLAN.md`, and (b) provide an isolated database and approved credentials for the restore drill.

**The CRM is not production-ready**: gates 12 (no drill on a real database), 13 (staging not run), 14 and 15 (confidentiality) lack evidence or are failing.

## Checkpoint 8: staging readiness, migration preview, F22 verification (round 3), 2026-10-11

### 1. State reconfirmed at the start
Branch `claude/release-hardening-2026-10`, HEAD `2e80f23`, identical to `origin`, working tree clean, CI run `38126386283` success
(`test` and `frontend`). Repository still public, `main` still unprotected, the fork still public: **confidentiality is not resolved**.

### 2. What changed
| Change | Why |
|---|---|
| `tests/staging_smoke.py` (91 checks, steps 1 to 18 of the 20) and its CI step | The staging plan is now a script that has been run, not a list. It refuses production addresses. Running it found a real bug (below). |
| Project-keyed records follow project visibility: daily logs (read and write), service tickets and site surveys (lists and by id) | A scoped person could still read or add site logs and tickets on projects they cannot open. |
| "Unassigned" now means no engineer, manager or sales rep; the creator no longer counts | Projects made in the app record their creator, which silently made every new project "owned" by its creator and hid it from the people about to be given it. Found by the smoke script; unit tests that seeded projects directly had missed it. |
| Role migration reports where a Role reaches beyond the screens (flags), can leave Delete out (`without_delete`), never grants payroll or leave through an unrestricted page list, never delete on payroll or leave, analytics is view-only | The preview showed these as broader than duties. |
| `tools/role_migration_report.py` and `docs/ROLE_MIGRATION_PREVIEW.md` | Preview-only report; nothing applied. |
| `/api/ready` shows `commit` | To confirm the deployed commit equals the approved one. |
| `docs/STAGING_SMOKE_PLAN.md` rewritten: exact-commit deploy checklist, isolation confirmation (data, credentials, storage, messaging), the 20 steps, the real-database drill procedure | Items 2, 5 and 6 of the request. |

### 3. F22 verification (46 tests in `test_project_access.py`, all passing; 17 mutation checks, each making at least one fail)
| Requirement | Tests |
|---|---|
| Own scope | own-scope lists only the projects the person is engineer, manager, sales rep or creator of, plus unassigned; reassignment gives and removes access |
| Team scope | a team-scope Role sees the team's projects and not an outsider's |
| Unassigned projects | visible to every scoped person; a project created in the app stays visible until assigned; the creator keeps it |
| Cross-scope | another person's project is 404 on summary, context, costing, workflow, daily logs; cannot be updated, staged, ticked, logged or ticketed; the other company's projects never appear |
| Unauthorised cost/margin | list, summary, context, journey, costing, division pulse and create hide or refuse cost, margin, incentive, petty-cash budget and site spend for Projects-only Roles; authorised (administrator, accountant, "Can see landing price", Cashbook Role) see them; costing cannot be edited without authority |

### 4. Role migration preview (nothing applied)
Covers the five seeded shared logins (the real accounts cannot be read from here; the report tool renders the real preview when you save it).
* **No account gets more than it could already do through the API** (before F14 any Role-less account could do everything).
* **Against their screens**, the flagged reaches are: Delete on every module (including `reception` deleting leads and visitors and `accounting` deleting sales and invoices), mapped pages that open a whole module (Reports opens all analytics, Outstanding opens all sales), all records rather than own, and sales including customer receipts. **Recommended: apply with `without_delete: true`**, then tick Delete back in Role Manager where a job needs it.
* Unrestricted-page accounts (none among the seeded five) are flagged for review, skipped by default, never given payroll or leave.

### 5. Tests that actually ran
| What | Result |
|---|---|
| Backend suite as CI runs it | **1,580 passed** |
| CI HTTP step locally (extracted from the workflow) | e2e 125 / 0 / 0; isolation 36 / 0 / 0 / 0; smoke 91 / 0 |
| Smoke script with the Role-less bridge left on | fails steps 1 and 3 (it detects a misconfigured server) |
| Smoke script against a production address / a server reporting production | refused (exit 2) |
| GitHub Actions on the code commit `b4822f2` | run `38128995598`: jobs `test` (including the smoke script) and `frontend` both success. A later docs-only note commit is checked by its own run. |

### 6. Remaining owner actions, in order
1. **Confidentiality (gate 15):** make the repository private, protect `main`, deal with the public fork, rotate the SharePoint secret. Steps: `docs/SECURITY_FINDINGS.md`. Tell me when done and I will re-check.
2. **Approve** (a) deploying the exact commit to staging only, with the isolation confirmations in `docs/STAGING_SMOKE_PLAN.md` A3; (b) credentials and an isolated database for the restore drill. Do not send secrets in chat: put them in the shell or Render environment.
3. Run `staging_smoke.py` and steps 19 and 20 on staging; send me the output.
4. Decide the **Role migration** at deploy: apply with `without_delete` (recommended), or set `ALLOW_ROLELESS_ACCOUNTS=1` first. Save the real preview and render it with `tools/role_migration_report.py` before approving.
5. Confirm the **project ownership rule** (engineer, manager, sales rep or creator, plus unassigned).
6. Connect SharePoint on production (uploads are refused until then) and verify Admin > Storage status.
7. Later and separate: F15 PINs, F25 vendor payments against POs, TREZURE import approval.

### 7. Not done, deliberately
No deployment, no migration applied anywhere, no merge, no production access, no history rewrite, no restore against any real database.

## Checkpoint 9: verifying the owner actions (round 4), 2026-10-11

### 1. Owner actions: verified, not assumed
| Claim to verify | Result | Evidence |
|---|---|---|
| Repository is private | **NO.** `private: false`, visibility public | GitHub API, this session |
| `main` is protected | **NO.** Branch protection: "not protected". A repository ruleset named `nEW` exists and is *active* (rules: block deletion, block force-push) but its target list is **empty**, so it applies to no branch (`/rules/branches/main` returns no rules). It looks started but not finished | GitHub API |
| SharePoint client secret rotated | **NOT VERIFIED, and no sign of it.** I cannot see Azure or the Render environment values. Render's event history for production and staging since 2026-10-09 shows **no deploy triggered by an environment change** (`envUpdated: false` on every deploy); changing `SHAREPOINT_CLIENT_SECRET` in Render restarts the service with that flag true. The newest deploys are of `8adf68d`, so none of the hardening is running anywhere yet | Render events, both services |
| Public fork assessed | **NO.** `charithpentapati-debug/madio_CRM` is still public (created 2026-10-08, last pushed 2026-10-08). It is outside this session's repository scope, so I did not read it; who owns it and what it holds is for you to establish | GitHub API (metadata only) |

Nothing sensitive was read or printed in these checks.

### 2. Release branch and CI
Branch `claude/release-hardening-2026-10`, HEAD `bd02b0a` before this round, identical to origin, tree clean, CI run `38129113255` success. This round's changes are committed on top and checked by their own run (below).

### 3. Live Role migration report: blocked on access
I hold no production credentials and the sandbox cannot reach production, so I could not read the real accounts. I made the live read a one-command, read-only operation instead:
`python tools/role_migration_report.py --fetch https://<api> --without-delete` (needs `CRM_ADMIN_USER` / `CRM_ADMIN_PIN` in your shell; one login and one GET; applies nothing; 2 new tests). **Recommendation stands: `without_delete`.** Nothing was applied.

### 4. Staging isolation: blocked on access, method ready
Render's API does not expose environment values, and the staging service is unreachable from here, so I could not verify database, credentials, storage or messaging isolation. `tools/isolation_check.py` (4 tests) does it without exposing a secret: run inside each environment, it prints set/not-set flags and 10-character fingerprints and fails if staging shares a database host/user, signing key, SharePoint app/secret, WhatsApp token, database name or folder with production, if the database is not named staging, if any WhatsApp variable is set, or if the bridge is on. Procedure: `docs/STAGING_SMOKE_PLAN.md` A3.

### 5. Staging deployment: prepared, awaiting approval
Checklist for the exact head is in `docs/STAGING_SMOKE_PLAN.md` Part A. **Not deployed.** The smoke test and the real restore drill have not run and cannot until you approve and set up credentials.

### 6. Tests that ran this round
Backend suite **1,586 passed** (as CI runs it). New: isolation check 4, report tool +2. No other code changed.

### 7. Blockers and the single next action
Blockers: gate 15 (repository public, `main` unprotected, fork, secret), no production access for the live report, no approved staging deploy, no restore credentials.
**Next action (yours):** finish the GitHub settings, rotate the secret, and tell me; then reply with the approvals requested in the report below.

**Not production-ready**: confidentiality, staging, migration and recovery gates are all unverified or failing.

## Checkpoint 10: re-verification after "repository private, main protected" (round 5), 2026-10-11

| Claim | Result | Evidence |
|---|---|---|
| Repository is private | **VERIFIED** | GitHub API: `private: true`, `visibility: private`. My push and fetch access still work |
| `main` is protected | **NOT VERIFIED; cannot be enforced on this plan** | `GET /branches/main/protection`, `/rules/branches/main` and `/rulesets` all answer 403 "Upgrade to GitHub Pro or make this repository public to enable this feature". Whatever was configured is not an enforceable control now. The earlier `nEW` ruleset had an empty target list in any case |
| Deploy links survived going private | **NOT VERIFIED** | Render still lists the repository on both services; no deploy has run since, so access is untested. Owner: check Render and Cloudflare (SECURITY_FINDINGS, "Protecting `main`") |
| Public fork | **NOT VERIFIED** | The parent now reports 0 forks, which is what GitHub shows after detaching, not proof of deletion; outside this session's scope to read |
| SharePoint secret rotated | **NOT VERIFIED** | Render events: nothing at all on either service since 2026-10-10 07:00, so no environment-change deploy |
| Branch head | `d4b7d3e`, identical to origin, tree clean, CI run `38137002755` success (`test` and `frontend`) | GitHub |

Gate 15 is therefore **partly resolved**: the largest exposure (a public repository) is closed, which is real progress, but data copied while it
was public stays copied, the fork must be dealt with, `main` has no enforceable protection, and rotation is unproven.

**Still blocked, unchanged:** live Role report, staging isolation proof, staging deploy and smoke, real restore drill (all need your approval and
credentials; commands in `docs/ROLE_MIGRATION.md`, `docs/STAGING_SMOKE_PLAN.md`).

**Next action (yours):** (1) choose how `main` is guarded: GitHub Pro, or Render "After CI Checks Pass"; (2) delete the fork and show me the signed-out
page is gone; (3) rotate the SharePoint secret and show the Azure secrets list without values; (4) send the approvals listed under Checkpoint 9.
**Not production-ready.**
