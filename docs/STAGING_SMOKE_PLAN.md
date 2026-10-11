# Staging deployment and smoke-test plan

Nothing here has been run: the sandbox cannot reach Render or Cloudflare, and deploying needs your
approval. This is the plan to approve and the checklist to tick. **Production is never touched.**

## What exists
* Render service `madio-crm-api-staging` (id `srv-daa8o5qjnfac73fs23bg`, free plan, one instance,
  `https://madio-crm-api-staging.onrender.com`, health check `/api/health`), auto-deploying branch `main`.
* `server.py` refuses to start when `APP_ENV=staging` and `DB_NAME` does not contain `staging`.

## Prerequisites (owner)
1. **Approve** deploying branch `claude/release-hardening-2026-10` to staging only.
2. Staging data lives in a **different database** from production: `DB_NAME=madio_crm_staging` on a
   different Atlas cluster or at least a different database user that cannot read `madio_crm`.
   `MONGO_URL` for it is set in the Render dashboard, never in a file.
3. Staging environment values (Render → `madio-crm-api-staging` → Environment): `APP_ENV=staging`,
   `DB_NAME`, `MONGO_URL`, `JWT_SECRET` (different from production), `CORS_ORIGINS` = the staging
   frontend URL, `SEED_PINS=Admin:<4 digits>,MF:<4 digits>` (throwaway). Leave `STORAGE_BACKEND`,
   `WHATSAPP_*` unset (so uploads are refused with a clear message and no customer is messaged) unless you
   are testing those, with a **separate test SharePoint folder**.
4. **Synthetic data only.** Do not copy production data into staging. If a realistic copy is needed, restore a
   backup into the staging database yourself (docs/BACKUP_RESTORE.md) and tell me.

## Deploy
1. Render → `madio-crm-api-staging` → *Settings* → *Branch* → `claude/release-hardening-2026-10` → *Save*
   (or *Manual Deploy → Deploy a specific commit* with the commit under test). Note the commit id.
2. Frontend: a Cloudflare Pages **preview** build of the same branch, with `REACT_APP_API_URL` set to the staging
   API. The production Pages project and `crm.madio.in` are not changed.
3. When finished: set the staging branch back to `main`.

## Smoke test (tick each; paste the response or a screenshot as evidence)
| # | Do | Expect |
|---|---|---|
| 1 | `GET /api/health`, `GET /api/ready` | 200; `mongo: ok`; `environment: staging`; `roleless_access: false`; `storage.persistent` as configured |
| 2 | Sign in as Admin | success; `needs_role: false` |
| 3 | Sign in as `mf` (seeded, no Role) | signs in; app shows **"No Role assigned"**; `GET /api/leads` is 403 |
| 4 | Admin: `GET /api/admin/role-migration` | `mf` listed with a proposed Role; nothing changed yet |
| 5 | Admin: `POST /api/admin/role-migration {"apply": true}`; `mf` signs in again | `mf` now opens the screens its page list showed; no approve/export |
| 6 | Role Manager: create a Role with only Leads (view), a user with it | that user cannot open Quotes, Payments, Reports, Payroll (403) |
| 7 | Create a lead → quote with a 40% discount | quote shows approval **pending** |
| 8 | Convert the pending quote | refused (400); Approve converts it; **press Convert twice quickly**: still **one** sales order |
| 9 | Record payments of 0 and −500; one against a made-up order id | all refused; nothing written; a real payment updates paid/balance/status; typing `paid` into the order is refused for staff |
| 10 | Stock: add an item with qty 5, issue 8 | refused with the quantity on hand |
| 11 | Money request: raise one as a finance user with no manager, try to approve it | refused (only an administrator approves their own) |
| 12 | Projects: as two own-scope reps and one all-scope user, open the project list and a project assigned to the other rep | own-scope sees only theirs plus unassigned; the other rep's project is 404 on every route |
| 13 | Project page as a Projects-only Role | payment status visible; **no cost, margin, incentive, petty-cash budget**; no receipts or quotations |
| 14 | Project page as the Accounts Role / administrator | cost and margin visible; costing editable only for them |
| 15 | Upload a document (if SharePoint is set) / upload without it | stored and downloadable / **503** "File storage isn't set up"; an uploaded `.html` downloads, never renders |
| 16 | Trigger a WhatsApp/SMS/email notification | log says `Not sent` (no provider) or `Sent`/`Failed` with a reason, never a false `Sent` |
| 17 | Payroll as an ordinary staff login / the Payroll page only / an administrator | 403 / 403 / 200; own attendance and leave only |
| 18 | Change a user's PIN | that user's existing session stops working (401) |
| 19 | Backup drill (`tools/restore_drill.py`) against the staging database | `DRILL PASS`, counts match, note the seconds (recovery time) |
| 20 | Automated: `python tests/test_api_e2e.py --base <staging>` then `python tests/test_tenant_isolation_api.py --base <staging>` with the staging PINs | 0 failures; isolation 36 isolated / 0 leaking |

**Never run step 20 against production**: it creates records.

## Pass / fail
Pass = every row ticked with evidence, no 5xx in the Render logs for the session, and CI green on the same commit.
Anything else is a fail; send me the failing row and its output.

## Roll back
Render → `madio-crm-api-staging` → *Deploys* → redeploy the previous successful deploy; set the branch back to `main`.
Production is unaffected throughout.
