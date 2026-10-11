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
| 1 | Backend regression suite | **PASS locally, not in CI** | 926 passed (Python 3.11, `requirements.txt` + `mongomock_motor` only). CI's "Unit tests" step runs 2 of 74 test files (66 tests). | 3.4: run the whole suite in CI |
| 2 | CI: HTTP e2e + tenant isolation | **PASS** | GitHub Actions run `38104338114` on `3e6e4d8` (branch `claude/release-hardening-2026-10`): all steps success. First green run of this workflow (201 earlier runs, none green). Also passes locally (Checkpoint 2). | Merge needs approval (not requested) |
| 3 | Tenant-safety guard (no unscoped `find({})`) | **PASS** | CI step run locally: exit 0. | n/a |
| 4 | Frontend production build | **PASS locally** | `CI=true craco build` at `8adf68d` compiled with no warnings. Cloudflare Pages check run on `8adf68d`: "Deployed successfully". | 3.4: confirm which host serves production |
| 5 | Auth, role/module permissions, inactive users | NOT STARTED | | Phase 3.1 |
| 6 | Tenant isolation coverage | **PARTIAL** | 20 endpoints proven isolated, 0 leaking, 0 write-leaks; 10 are "unproven" because the test tenant holds no record there (see F3). | Phase 3.1 |
| 7 | Persistent document storage | **UNVERIFIED** | Render plan is `free` (ephemeral disk). The `STORAGE_BACKEND` value on Render is not readable from here. | Phase 3.2 |
| 8 | Truthful email / WhatsApp / SMS statuses | NOT STARTED | | Phase 3.2 |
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
| F3 | 10 endpoints are "unproven" for tenant isolation (architects, tasks, invoices, meets, petty-cash, outstanding, reports, alerts, dashboard stats, payroll): the test tenant has no record there. | Isolation holds by design (`tenancy.scope`) but is not demonstrated for them. | Phase 3.1 |
| F4 | `DIFFERENTIAL_GAP_ASSESSMENT.md` (09-18), `MODULE_READINESS_MATRIX.md` (09-19), `V1_1_RELEASE_NOTES.md` (09-18, "589 passing") predate about three weeks of work (and parts contradict `BRANCH_REVIEW_2026-10.md`). `GO_LIVE_V1_CHECKLIST.md` still has unchecked deploy boxes. | Misleading as a current gap list. | Treat as history; re-derive gates here. |
| F5 | A git stash from earlier work ("go-live sealed-file auto-load", touching `go_live_import.py`, `requirements-prod.txt`, `server.py`, `test_go_live_import.py`) exists. | None. | Untouched; owner to decide. |
| F6 | Render service is on the `free` plan: ephemeral disk, one instance. A `keep backend alive` workflow pings it. | Uploaded files are lost on restart or redeploy unless `STORAGE_BACKEND` is `s3` / `sharepoint`. | Gate 7 |

## Next action

Phase 3.1: authentication, role/module permissions, tenant isolation and inactive-user access, verifying each item with synthetic data before changing anything.
