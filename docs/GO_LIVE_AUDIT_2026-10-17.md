# Go-live readiness audit — 2026-10-17

Audited commit: **`origin/main` = `1939264`** ("Hide customer UUID behind a short random public_id in URLs", 2026-10-17).
Release-candidate branch: **`codex/go-live-rc-2026-10-17`** (from `1939264`; fixes in §5). Nothing merged, deployed or migrated;
no production data touched; all tests on synthetic in-memory data. This file supersedes the gate tables in
`GOLIVE_SPRINT_STATUS.md` (Checkpoint 8, 2026-10-11, branch `claude/release-hardening-2026-10`), which stay as historical evidence.

Evidence words: **Verified** = reproduced here (test, code read with line, or platform API output). **Indirect** = inferred from
logs/absence of a warning. **Unverified** = could not be checked from this environment (no production/DB/dashboard access; the
sandbox cannot reach `*.onrender.com`, `crm.madio.in`, `staging.madio.in`).

## 1. Branch / commit / deployment map (verified 2026-10-17)

| Ref | SHA | Relation to `main` |
|---|---|---|
| `main`, `preview`, `leads-and-ui-changes` | `1939264` | identical |
| `codex/finance-tally-push`, `codex/crm-ux-slices`, `codex/configurable-forms`, `codex/modernize-crm-ui` | `7f592e0`, `e493bf3`, `8cd9dcb`, `f5aa69d` | fully merged (0 commits ahead) |
| `claude/design-system-extraction-5rcdhw` (PR **#15**, open) | `5262f7a` | **18 commits not in main**: Business Setup, industry packs, plans, platform console, one-command install |
| `feat/project-petty-cash-ledger` (PR **#12**, open) | `ff55a51` | project-scoped petty-cash ledger, not in main |
| `claude/madio-crm-go-live-px66h5` (PR **#11**, open) | — | admin PIN-reset tool, not in main |
| `feature-flags-infra` | `4efa96a` | 1 commit not in main (per-tenant feature flags) |
| `staging` | `0134463` | stale (165 behind); not used by any service |

| Service | Tracks | Live commit | Evidence |
|---|---|---|---|
| Render `madio-crm-api` (production API) | `main` | **`1939264`** (live 11:34 UTC) | Render deploy list |
| Netlify `madiocrm` (crm.madio.in until 2026-10-18) | `main` | **`d48a45a` (published 2026-10-15 18:32)** | Netlify deploy API |
| Cloudflare Pages (**crm.madio.in, production** from 2026-10-18) | `main` (to confirm) | Unverified (no Cloudflare access) | owner, 2026-10-18 |
| Render `madio-crm-api-staging` | `preview` | `1939264`-era preview; CORS_ORIGINS set 2026-10-16 | Render service + deploy list |
| Cloudflare Pages (`staging.madio.in`: front end only, branch previews) | `preview` / every branch | Unverified; its API is `madio-crm-api-staging` (the 2026-10-16 login fix was CORS on that API) | owner + Render |

**CI:** "backend tests" (backend suite + HTTP/e2e/isolation + frontend tests + build) **green on `1939264`** for main, preview and
leads-and-ui-changes. `main` branch protection: **off** (`GET /branches/main` → `protected: false`).

## 2. Severity-ranked issue register

| # | Sev | Finding | Where / evidence | Business impact | Fix | Regression test | Owner/infra? | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | **P0** | Record timelines for **quotes and projects** had no permission or scope check, and the project timeline **returned the whole project, costing/incentive/petty-cash budget included**. Any signed-in user of the company could write notes, move a quote's follow-up date/confidence, and read project financials. | `POST /api/log/{quote|project}/{id}` (`server.py`, `append_log`). **Verified**: `tests/test_timeline_authz.py` fails on `1939264` (200 where 403 expected), passes on the RC. | Financial confidentiality (F22) bypass; unauthorised edits to sales data. | Same rights, own/team scope and redaction as the record (done, §5). | `tests/test_timeline_authz.py` | No | **Fixed on RC** |
| 2 | **P0** | Cloudflare Pages `/api` proxy hard-coded the **production** API, so every branch preview built without `REACT_APP_BACKEND_URL` is a working front end for live data. | `frontend/functions/api/[[path]].js`. **Verified** (code). | Tests, demos or a leaked preview URL act on production records. | Proxy reads `BACKEND_URL` from Cloudflare env and **refuses (503) when unset** (done, §5). | `frontend/functions-tests/proxy.test.mjs` (in CI) | **Yes**: in Cloudflare Pages set `BACKEND_URL` for **both** environments before merging the RC: Production = `https://madio-crm-api.onrender.com` (crm.madio.in is now served by Cloudflare, 2026-10-18; without it production `/api` returns 503), Preview = the staging API | **Fixed on RC**; owner step pending |
| 3 | **P0** | Credentials exposed: staging role PINs printed in Render logs and (2026-10-16) pasted into a chat; earlier SharePoint client secret pasted in chat (see `SECURITY_FINDINGS.md`). | Render logs `madio-crm-api-staging` 2026-10-15 18:18 UTC. **Verified** (staging PINs). Rotation of the SharePoint secret: **Unverified**. | Anyone with those values can sign in to staging / read SharePoint. | Change every staging PIN; rotate the SharePoint secret; prefer `SEED_PINS` so PINs are never generated into logs. | Manual check | **Yes** | Open |
| 4 | **P1** | **Production frontend and API are out of step**: Netlify last published `d48a45a` (2026-10-15) while Render runs `1939264`. Seven-plus releases (lead form, visitor form, Tally push, sales-journey menu, public ids…) are live in the API but not in the UI users see. | Netlify deploy API vs Render deploy list. **Verified**. Cause **Unverified** (build failures, locked publishing or paused builds). | Users miss fixes; any future API change that needs the new UI breaks production. | Owner: check Netlify → Deploys for failed/locked builds and re-enable auto-publish, or deploy the matching commit. | Post-deploy smoke (`tests/staging_smoke.py`) against both | **Yes** | **Changed 2026-10-18**: crm.madio.in now served by Cloudflare Pages. Owner: confirm its Production build is `main` at the API's commit with the production API, then stop Netlify builds so `madiocrm.netlify.app` (old `d48a45a`, production API) is not a second front door |
| 5 | **P1** | `main` is unprotected and auto-deploys to production (Render + Cloudflare Pages). Any push to `main` ships without review. | GitHub API `protected: false`; `render.yaml` / Render `autoDeploy: yes`. **Verified**. | Accidental or unreviewed production releases. | Branch protection **cannot be enabled on this plan** (2026-10-18: GitHub answers "Upgrade to GitHub Pro or make this repository public to enable this feature" for both protection and rulesets on a private repo). Options: GitHub Pro (~US$4/month) then protect `main` (PR + `test`/`frontend` checks); or free: Render → Settings → Auto-Deploy **"After CI checks pass"**, Cloudflare Pages production deploys only from `main` with preview deploys kept on the staging API, and release by PR only. | — | **Yes** | Blocked (plan) |
| 6 | **P1** | Anyone with **project edit** can change `value`, `paid`, `estimated_value`, `customer`, `division` via `PUT /projects/{id}`; only cost/margin/incentive/petty-cash are gated. | `update_project` (`server.py`), reproduced 2026-10-14 (audit of `8cd9dcb`), code unchanged. **Verified**. | Contract value and paid amount can be changed by site staff. | Gate money fields behind `_may_see_project_financials` (or finance approve); decide which roles may change customer/division. | Extend `test_project_financial_scope` | Decision: which roles | Open |
| 7 | **P1** | Posted money can be **hard-deleted** (`DELETE /payments/{id}`, `DELETE /cashbook-entries/{id}`): no reversal record, no reason. | `server.py` (lines ~9818, ~4466). **Verified** (code). | Untraceable correction of receipts and cash. | Reversal model (mark reversed + reason + who), delete only drafts. | New reversal tests | Decision (see `PHASE0_AUDIT.md`) | Open |
| 8 | **P1** | Login is a **4-digit PIN** for every role, including admin and finance; throttling (6 tries / 15 min per username) is **in memory and resets on every restart**, and production restarts often (Render free plan). | `server.py` login throttle; `auth.py`; Render logs show restarts. **Verified** (code), restart reset **Indirect**. | Online guessing of an admin PIN is practical over days; lockout also usable to block staff. | Longer PIN or password for admin/finance roles; persist lockout (Mongo); paid instance. | Throttle-survives-restart test | Policy decision | Open |
| 9 | **P1** | Production API on **Render free plan**: sleeps when idle, ~60 s cold start (a keep-alive workflow pings it), in-memory state lost on restart. | Render service `plan: free`; restart logs. **Verified**. | Slow first load; lost throttle state; no instance guarantees. | Paid instance before go-live. | — | **Yes** | Open |
| 10 | **P1** | Restore never rehearsed against a real backup; backups not proven running. | `tools/db_backup.py`, `tools/restore_drill.py`, `docs/BACKUP_RESTORE.md`. **Unverified**. | Unknown recovery time / data loss on incident. | Nightly no-cost workflow on RC (`.github/workflows/db-backup.yml`): backup, verify, restore into a throwaway MongoDB, AES-256 encrypt, copy to SharePoint `CRM Backups/madio/db/`, prune 14 daily + 12 monthly (`docs/BACKUP_RESTORE.md`). Owner adds a read-only Atlas user + secrets; runs after merge to `main`. | `test_db_backup.py`, `test_backup_offsite.py` | **Yes** (secrets) | **Built on RC**; owner setup pending |
| 11 | **P2** | Money arithmetic is float end to end (invoices, payments, balances). | `lifecycle.money`, `invoice_totals`. **Verified**. New Tally export and ageing use paise. | Paisa drift in totals and reconciliation. | Additive minor-unit fields; decision pending (`PHASE0_AUDIT.md`). | Paise property tests | Decision | Open |
| 12 | **P2** | Uniqueness enforced only in code, not by database indexes: `invoice_no`, `project_no`, `payment_id`, `payments.request_id`. Concurrent requests can still duplicate. | `server.py` startup indexes (~14615-14692) lack these. **Verified** (code). | Rare duplicate numbers/payments under concurrency. | Add unique partial indexes after a duplicate scan of production data (migration). | Index-creation test + duplicate-scan script | Yes (prod scan) | Open |
| 13 | **P2** | Staging uploads are **switched off** (no storage configured); production shows no such warning (storage configured — **Indirect**). | Staging startup log "File uploads are switched off". | Document/photo flows cannot be tested on staging. | Configure a staging SharePoint folder or persistent disk. | `GET /api/admin/storage/status` | **Yes** | Open |
| 14 | **P2** | Open PRs not on `main`: **#15** (Business Setup, industry packs, plans, platform console — 18 commits), **#12** (project petty-cash ledger), **#11** (PIN-reset tool), `feature-flags-infra`. Business Setup / industry packs therefore **do not exist in production**. | GitHub PR list; `git rev-list`. **Verified**. | Features assumed in plans are absent. | Review each PR on its own, merge in order, rerun this audit. | Their own suites | Review | Open |
| 15 | **P2** | Staging isolation: the `madio-crm-api-staging` DB/secret values cannot be read here; the code refuses to boot with `APP_ENV=staging` unless `DB_NAME` contains "staging". | `render.yaml`, `server.py`. **Indirect**. | If staging pointed at the production cluster, staging tests would touch live data. | Owner confirms staging `MONGO_URL` is a different cluster/DB. | `tests/staging_smoke.py` isolation step | **Yes** | Not verified |
| 16 | **P3** | Only customers have a public id; quotes, projects, sales, invoices still use the database UUID in URLs. | commit `1939264` message. **Verified**. | UUIDs are unguessable; low risk, cosmetic consistency. | Extend `public_id` as needed. | — | No | Open |
| 17 | P3 | `GET /auth/roles` lists all usernames without sign-in (by design for the login tiles). | `server.py` `login_roles`. **Verified**. | Helps guessing (see #8). | Acceptable once #8 is fixed. | — | Decision | Fixed: lists nobody (docs/LOGIN_SECURITY.md) |

Not audited in depth this pass (**NOT VERIFIED**): Analytics figure correctness, Studio image/document behaviour on production
storage, full mobile/accessibility sweep of every screen (finance and navigation screens were checked 2026-10-14/16 on a local
build), console errors on production, production CORS value, production performance.

## 3. Go-live checklist (state of `1939264` + RC, 2026-10-17)

| Gate | Status | Evidence |
|---|---|---|
| Backend suite | **PASS** | 1833 passed on the RC (1831 on `1939264`), in-memory DB |
| Frontend tests (CI mode) | **PASS** | 15 suites / 99 tests on `1939264` (`CI=true npm test -- --watchAll=false`) |
| Production build | **PASS** | `CI=true craco build` compiled |
| Tenant-scope audit + isolation tests | **PASS** | `test_tenant_scope_audit.py`, `test_isolation_check.py` |
| CI on candidate commit | see §5 | |
| Authorization on record timelines | **FAIL on main → fixed on RC** | #1 |
| Preview ↔ production isolation | **FAIL on main → fixed on RC; owner step BLOCKED** | #2 |
| Frontend/API version match in production | **FAIL** | #4 |
| Branch protection / release control | **FAIL** | #5 |
| Secret / PIN rotation | **BLOCKED** (owner) | #3 |
| Backup + restore drill | **BLOCKED** (owner secrets; nightly workflow built on RC) | #10 |
| Staging isolation | **NOT VERIFIED** | #15 |
| Production storage | **NOT VERIFIED** (indirect PASS) | #13 |
| Role migration (no roleless accounts in production) | **NOT VERIFIED** (no `ALLOW_ROLELESS_ACCOUNTS` warning in production logs: indirect) | Render logs 2026-10-17 |
| Financial integrity (reversals, minor units, uniqueness) | **FAIL** (design decisions) | #6, #7, #11, #12 |
| Mobile / accessibility (all screens) | **NOT VERIFIED** | |

## 4. Remediation plan (dependency order)

1. **Owner, now:** rotate staging PINs and the SharePoint secret (#3); set Cloudflare `BACKEND_URL` for Preview before merging the RC (#2);
   confirm Cloudflare builds crm.madio.in from `main` and stop the old Netlify site (#4); branch protection needs GitHub Pro: otherwise set Render auto-deploy to "After CI checks pass" (#5);
   add the backup secrets (#10, `docs/BACKUP_RESTORE.md`); set Cloudflare `BACKEND_URL` for Production too (#2).
2. **Merge the RC** (`codex/go-live-rc-2026-10-17`) through a PR once CI is green and step 1's `BACKEND_URL` is set.
3. **Decisions** (owner + finance): money-field gating on projects (#6), reversal model (#7), login strength (#8), minor units (#11).
4. **Implement** #6 → #7 → #12 (with a read-only duplicate scan of production first) → #8, each with its regression test.
5. **Infra:** paid Render instance (#9), staging storage (#13), confirm staging DB isolation (#15), backup + restore drill (#10).
6. **Feature PRs** #11, #12, #15, `feature-flags-infra`: review and merge one at a time; rerun this audit after each.
7. Full mobile/accessibility and Analytics correctness pass; production smoke (`tests/staging_smoke.py`) after each release.

## 5. Changes on the release-candidate branch

* `server.py` `append_log`: quote timeline needs Quotes view + own/team scope (edit to change follow-up/confidence); project
  timeline needs Projects view + participant scope; project responses go through `_shape_project` (no financials without the right).
* `frontend/functions/api/[[path]].js`: backend from `BACKEND_URL`; 503 when unset or not https.
* CI: runs `frontend/functions-tests/proxy.test.mjs`.
* Tests: `backend/tests/test_timeline_authz.py` (fails on `1939264`, passes on the RC), proxy test.

## 6. Branch review and release merge (2026-10-18)

Every remote branch was compared with `main` (`1939264`). Result:

| Branch / PR | Commits not in `main` | Decision |
|---|---|---|
| `codex/go-live-rc-2026-10-17` | this release | **Release.** Timeline authz, proxy guard, backups, CI/CD, login lockout persisted (#8), project money gate (#6), proxy host fallback |
| `claude/modest-pasteur-mlsd7k` | 3 (vendor/cash links: PO ↔ sales order, PO ↔ vendor order, receipt ↔ wallet, payout ↔ PO) | **Merged into the release** (5 files had conflicts, resolved keeping both sides; `test_vendor_cash_links.py` passes). Closes the CLAUDE.md spine rule "Vendor PO linked to a Sales Order" |
| `feature-flags-infra` | 1 (per-tenant feature flags) | **Merged into the release** (clean; admin-only Master Data screen) |
| `claude/design-system-extraction-5rcdhw` (PR #15) | 18 (Business Setup, industry packs, plans, platform console) | **After go-live.** Roadmap step 3 (SaaS), 8 conflicting files incl. `server.py`/`models.py`; review on its own against the released `main` |
| `feat/project-petty-cash-ledger` (PR #12) | 5 | **Close.** Superseded: petty cash is read-only history (Cashbook wallets replaced it); Command Centre already on `main` |
| `claude/madio-crm-go-live-px66h5` (PR #11) | 47 (old stack, no common base) | **Close.** Superseded by `backend/tools/reset_user_pin.py` |
| `worktree-e2e-qa-fixes`, `worktree-madio-canonical-crm-v1`, `worktree-hashed-enchanting-pinwheel` | 1–2 each | Already on `main` in later form (cashbook mask, IST week planner, brand colours, canonical CRM v1) |
| 12 branches 221 commits behind (`claude/crm-auth-*`, `pr/production-merge`, `production`, `New`, `conflict_*` …) | pre-restore web stack | **Archive/delete** after go-live; nothing to carry over |
| `staging` | 0 ahead, 181 behind | Unused (staging deploys from `preview`); delete |

Release order: release branch → `preview` (staging.madio.in + staging API) → check → `main` (crm.madio.in + production API).
Checks on the merged release: backend 1869 passed, frontend 15 suites / 99 tests, `CI=true` production build, proxy test.
