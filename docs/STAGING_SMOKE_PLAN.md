# Staging deployment checklist and 20-step smoke test

The smoke test has not yet been run on staging: it writes records, so it waits for the isolation checks (A3). The automated
half (steps 1 to 18) runs on every commit in CI against a throwaway in-memory server, so the script itself is known to
work. **Production is never touched.**

**Commit under test:** the commit on `preview`. Print it with `git rev-parse origin/preview`. It must have passed CI
("backend tests": `test` and `frontend`) on that exact commit before it reached `preview`.

## Part A. Staging deployment checklist

### A1. What exists
| Part | What | How it deploys |
|---|---|---|
| Staging API | Render service `madio-crm-api-staging` (`srv-daa8o5qjnfac73fs23bg`, free plan, one instance, `https://madio-crm-api-staging.onrender.com`, health check `/api/health`) | Auto-Deploy on, branch `preview` (`render.yaml`): every push to `preview` deploys at once, without waiting for CI. |
| Staging database | `DB_NAME=madio_crm_staging`; `MONGO_URL` is set in the Render dashboard, not in the repository | `server.py` refuses to start with `APP_ENV=staging` unless `DB_NAME` contains `staging`. Which cluster and login it uses is proven only by A3.2. |
| Staging site | `staging.madio.in`, Cloudflare Pages project `crm-staging`, through its Git connection | Builds every push to `preview`. The app calls `/api` on its own address; `frontend/functions/api/[[path]].js` forwards it to `BACKEND_URL`, or to the staging API when that is unset (A3.12). |
| Production (not used here) | `madio-crm-api` and `crm.madio.in`, from `main` | Nothing in this plan pushes to `main` or changes production. |

The GitHub **deploy staging** workflow (`docs/CI_CD.md`, Pages project `madio-crm-staging`) is not the deploy path until the owner adds
its secrets. Until then it reports "not configured yet … Nothing deployed", and its success is not deploy evidence.

### A2. Approval and deploy
| # | Do | Evidence |
|---|---|---|
| A2.1 | CI is green on the exact commit: `test` and `frontend` | GitHub check runs on the sha |
| A2.2 | The owner approves deploying this commit to **staging only** | your message |
| A2.3 | Fast-forward `preview` to the commit: no force-push, no merge of unrelated work. The push is the deploy (A1). | `git rev-parse origin/preview` equals the sha |
| A2.4 | Render deploy for that sha is `live` | Render → `madio-crm-api-staging` → *Deploys* (or the Render tools) |
| A2.5 | The "Cloudflare Pages: crm-staging" check on the sha succeeded | GitHub check run |
| A2.6 | `GET https://madio-crm-api-staging.onrender.com/api/ready` reports `environment` = `staging` and `mongo` = `ok`. If `READY_TOKEN` is set on the staging service, send it as `X-Ready-Token`: `commit` must then equal the first 12 characters of the sha and `roleless_access` must be `false`. | ready response |
| A2.7 | Through the site: `https://staging.madio.in/api/health` reports `environment` = `staging` | health response |

### A3. Isolation: confirm each before running anything that writes
| # | What must be separate | How to confirm | Evidence |
|---|---|---|---|
| **Data** | | | |
| A3.1 | Database | `DB_NAME` contains `staging` (the server enforces it). `/api/ready` reports `environment: staging`. | ready response |
| A3.2 | Database credentials | The staging `MONGO_URL` user can reach **only** the staging database: Atlas → *Database Access* → that user's role is `readWrite` on `madio_crm_staging` and nothing else. Prefer a different cluster. Prove it: with the staging credentials in `mongosh`, `use madio_crm; db.leads.countDocuments()` must answer *not authorized*. | Atlas screenshot + the refusal |
| A3.3 | No production data | `GET /api/dashboard/stats` before the run shows zeros, or you restored a backup yourself (then say so and treat it as confidential). Never copy production into staging by any other route. | stats response |
| **Credentials** | | | |
| A3.4 | `JWT_SECRET` | Different from production (the blueprint uses `generateValue`; do not paste production's). A token from one environment is useless on the other. | Render environment page (value hidden) |
| A3.5 | PINs and test passwords | `SEED_PINS` are throwaway values used nowhere else, and so are the staging test accounts' passwords. The smoke script signs in with `E2E_ADMIN_PASSWORD` / `E2E_USER_PASSWORD`, or `E2E_ADMIN_PIN` / `E2E_USER_PIN` for an account still on its PIN (accounts `E2E_ADMIN_USER` / `E2E_USER_USER`, default `admin` / `mf`). Set them only in your own shell (Part B). | n/a |
| A3.6 | CORS | `CORS_ORIGINS` is the staging frontend's URL only. | Render environment page |
| **Storage** | | | |
| A3.7 | Files | Either `STORAGE_BACKEND` is **unset** (uploads are refused with "File storage isn't set up", the safe default) or it is `sharepoint` with **a separate test folder** (`SHAREPOINT_FOLDER` = e.g. `CRM Staging Test`, ideally its own app registration and secret). `GET /api/admin/storage/status` must show a folder different from `CRM Images and content`. After the run, list the production folder in SharePoint: nothing new from today. | status response + folder listing |
| **Messaging** | | | |
| A3.8 | WhatsApp | `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_TENANT_ID`, `WHATSAPP_VERIFY_TOKEN` all **unset**. Then no message can leave, the inbound webhook is off (it answers refused), and the notification log reads *Not sent*. If you want to test real sending: use Meta's test number and only your own phone numbers. | Render environment page; step 16 |
| A3.9 | SMS / e-mail | The CRM has no SMS or e-mail provider: both can only ever log *Not sent*. | step 16 |
| A3.10 | Customer numbers | The smoke script uses invalid numbers (`90000000xx`) and "ZZ Smoke" names, so nothing it creates can reach a real customer. | n/a |
| **Other** | | | |
| A3.11 | Tally, Google Sheets | No Tally connector key and no `SHEETS_API_KEY` on staging. | Render environment page |
| **Routing** | | | |
| A3.12 | Frontend API (Cloudflare) | The staging site's `/api` reaches the staging API and nothing else. The `/api` function (`frontend/functions/api/[[path]].js`) uses `BACKEND_URL` when set; when it is unset, `staging.madio.in` falls back to `https://madio-crm-api-staging.onrender.com`. It refuses only the one exact production address, `https://madio-crm-api.onrender.com`, so any other route to production would pass it unnoticed. In Cloudflare → the Pages project that serves `staging.madio.in` (today `crm-staging`; `madio-crm-staging` once the GitHub pipeline deploys it, `docs/CI_CD.md`) → *Settings* → *Variables and secrets* (older dashboards: *Environment variables*), check both the **Preview** and **Production** environments. The *Production branch* setting decides which one serves the custom domain, so both must pass. `BACKEND_URL` must be either **unset** or exactly `https://madio-crm-api-staging.onrender.com`. Anything else fails this row, including a custom domain, another `onrender.com` service, an IP address, or an http address. Then `https://staging.madio.in/api/health` must report `environment: staging`. | owner's dashboard check (the variable's name and value; it is not a secret) + the health response |

**One command proves most of this without exposing a secret** (`backend/tools/isolation_check.py`, 4 tests). Run it inside each
environment (Render shell, or locally with that environment's variables exported). It prints only non-secret values, true/false for
whether each integration variable is set, and a 10-character fingerprint of the values that must differ:

```bash
# on production (it only reads environment variables):
python tools/isolation_check.py --out production.json --production
# on staging:
python tools/isolation_check.py --out staging.json --compare production.json
```
Expected: every staging check PASS, "nothing shared", last line `ISOLATION PASS`. It fails if staging shares the database host and user,
the signing key, the SharePoint app or secret, the WhatsApp token, the database name or the SharePoint folder with production, if
the database name lacks "staging", if any WhatsApp variable is set, or if the Role-less bridge is on. Keep both JSON files out of the
repository. It covers rows A3.1, A3.2 (host and user), A3.4, A3.6, A3.7, A3.8 and A3.11; A3.2's "not authorized" proof, A3.3, A3.5 and
A3.12 (Cloudflare, outside Render) stay manual.

Stop if any row cannot be confirmed. Tell me which one and I will not proceed.

## Part B. The 20 steps

Run the automated steps (1 to 18) with one command; do 19 and 20 by hand.

```bash
cd backend
# staging-only values, typed into your own shell; never in chat, a file in the repository, or production's
export E2E_ADMIN_PASSWORD=<staging admin password>  E2E_USER_PASSWORD=<staging mf password>
# optional: E2E_ADMIN_USER / E2E_USER_USER (default admin / mf); READY_TOKEN (the staging service's) for the extra /api/ready checks
python tests/staging_smoke.py --base https://madio-crm-api-staging.onrender.com
```
For an account still on its 4-digit PIN, also export `E2E_ADMIN_PIN` / `E2E_USER_PIN`. The script signs in with the PIN once
and then sets the account's password, as a person would (`tests/e2e_signin.py`). It uses the matching `E2E_*_PASSWORD` when exported;
otherwise it picks a random password that it never prints, and that account is locked to you afterwards. So export the password you want
alongside the PIN.
It writes only "ZZ Smoke" records. It **refuses** a production address, and any server that reports `environment: production`
unless it is on this machine with `--local-test`. Expected last line: `SMOKE PASS (steps 1-18)`. Paste the whole output as evidence.

| # | Area | What is checked | Expected | By |
|---|---|---|---|---|
| 1 | Health | `/api/health`, `/api/ready`: database ok, storage reported, the Role-less bridge off | all true | script |
| 2 | Login | Administrator signs in; wrong PIN refused | token; 401/403 | script |
| 3 | Role access | The seeded `mf` login with no Role signs in but is closed (`needs_role`, 403 on leads, no migration access) | closed | script |
| 4 | Role migration | Preview lists the account with flags and permissions and changes nothing; POST without `apply:true` applies nothing | no Role created | script |
| 5 | Role migration | Applied to **one** account with Delete left out: it opens its screens, cannot delete, has no payroll | as stated | script |
| 6 | Role access | A narrow Role (leads only) is refused quotes, payments, reports, payroll and catalogue import; cannot create an administrator or rewrite its own Role | 403 each | script |
| 7 | Catalogue import and pricing | A synthetic vendor and a pasted list become a review; suggested price = vendor price x markup; commit makes MV- items; the picker finds them as virtual; re-import updates in place (no duplicates); a person without cost authority cannot import and sees no cost | as stated | script |
| 8 | Quote creation | A 40% discount needs approval and cannot be typed approved; a catalogue item added as a line is priced from the catalogue (before GST) and the quote subtotal follows it | as stated | script |
| 9 | Conversion | Converting around a pending approval is refused; Approve signs off and makes no order; pressing Convert again returns the **same** order; exactly one order; a converted quote cannot be rejected | 400, 200, same id, 1, 409 | script |
| 10 | Payment recording | Zero, negative and orphan payments refused; a real payment sets paid, balance and status; staff cannot type "paid in full" | as stated | script |
| 11 | Inventory | A stock item; issuing more than on hand is refused; a valid issue lowers the quantity | 400 then qty 3 | script |
| 12 | Project workflow: scope | Two own-scope people, an unassigned project and each other's projects: they see theirs and unassigned ones; the other's project is 404 on every route and cannot be changed | as stated | script |
| 13 | Project money | An administrator sees profit and margin; a Projects-only Role sees payment status but no cost, margin, incentive or petty-cash budget, and cannot edit costing; a negative cost is refused | as stated | script |
| 14 | Project workflow | The division checklist loads, a stage ticks, a daily site log is accepted, an impossible stage is refused, a service ticket is raised | 200/400 | script |
| 15 | Documents | An HTML upload is stored and **downloads** (never renders) and a Role without the Documents grant cannot open it; or, with storage unset, the upload is refused with a clear reason | as stated | script |
| 16 | Customer communication | Moving a project to Execution logs an installation message; every status is honest (*Sent* only if WhatsApp accepted it, otherwise *Not sent* or *Failed* with a reason); SMS and e-mail are never *Sent* | as stated | script |
| 17 | Payroll / own records | An ordinary Role cannot read or run payroll; attendance lists only its own; Data Centre counts are administrator-only | 403 | script |
| 18 | Sessions | After an administrator resets a PIN, that person's old session stops working; the new PIN works | 401 then sign-in | script |
| 19 | Backup / restore | `tools/restore_drill.py` against the staging database (Part C) | `DRILL PASS` | **you** |
| 20 | Regression scripts | `python tests/test_api_e2e.py --base <staging>` then `python tests/test_tenant_isolation_api.py --base <staging>` | e2e 0 failed; isolation 36 isolated / 0 leaking | **you** |

Also look at the staging UI once, as a human: sign in as `mf` before and after the migration ("No Role assigned" then the normal
screens), open a project as the Projects-only Role (no Profitability block), and open the catalogue and a quote.
**Never run step 20 or the script against production**: they create records.

## Part C. Real-database restore drill (isolated database, approved credentials)
1. **Approve** the credentials in writing and say which cluster and database. Use an Atlas user that can read the source and
   `readWrite` on the drill database only. Put `MONGO_URL` in your shell or the Render shell, **never in chat or a file in the repository**.
2. Choose names: source `madio_crm_staging` (first run) and drill `madio_crm_staging_restore_drill` (must contain `drill`, must not exist yet or be empty).
3. Run, with the output file **outside the repository** and not in an Actions artifact:
   ```bash
   cd backend
   python tools/restore_drill.py --source-db madio_crm_staging --drill-db madio_crm_staging_restore_drill --out /secure/place/drill.tar.gz
   ```
4. Expected: every collection `ok: true`, `records_identical: true`, `indexes_identical: true`, last line `DRILL PASS`, plus the seconds taken
   (your recovery time) and the file size. Save the output.
5. Then, with the same command and `--source-db madio_crm` (**read-only on the source**; production is only read) once you approve it,
   into a `..._drill` database. Delete the drill database afterwards; encrypt or delete the backup file.
6. Record: date, source, record count, seconds, file size, result. Only then can the backup gate be marked verified.

## Pass, fail and roll back
**Pass** = A3 all confirmed with evidence, steps 1 to 20 ticked with output, no 5xx in the Render logs for the session, CI green on the same commit.
Anything else is a fail; send me the failing row and its output.
**Roll back:** Render → `madio-crm-api-staging` → *Deploys* → roll back to the previous live deploy, and Cloudflare → `crm-staging` →
*Deployments* → roll back to the previous one. The next push to `preview` deploys again, so fix forward with a new commit by the same
route (A2). `preview` is never force-pushed.
Production is unaffected throughout.

**Stop and ask:** I will not deploy, apply the migration on production, merge, or touch production data without your explicit approval.
