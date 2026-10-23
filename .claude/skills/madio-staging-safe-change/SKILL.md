---
name: madio-staging-safe-change
description: Safe, repeatable workflow for one small change to the MADIO CRM, from the Git state through tests, a staging deploy and a report, without touching production. Use for any code change, fix or improvement in this repository, especially one that writes data or deploys to staging.madio.in.
---

# MADIO CRM: one safe change, verified on staging

This repository is a live CRM that holds real customers, leads, quotations, orders, stock and money.

| Environment | Site | Branch |
|---|---|---|
| Staging | https://staging.madio.in | `preview` |
| Production | https://crm.madio.in | `main` |

Production belongs to the owner. You change code, prove it, and put it on staging. Nothing reaches production
unless the owner explicitly approves that exact action.

`CLAUDE.md` holds the project rules: tenancy, divisions, the quotation engine, dates, test commands. This skill adds
the workflow around a change. Where they overlap, follow both. Where they appear to differ, stop and ask.

## Stop conditions

Stop and report to the user (do not work around it) when any of these is true:

1. **Staging isolation is uncertain.** You cannot show that the target is staging and shares no database,
   credentials, file storage or messaging with production (step 7). "It is probably staging" is not enough.
2. **The operation is destructive or irreversible**, for example:
   - deleting or overwriting data;
   - a migration or backfill on a real database;
   - a data reset or go-live load;
   - `git push --force`, rewriting history, deleting branches;
   - deleting files you did not create.
3. **Uncommitted or unpushed changes you did not make**, or changes that conflict with the task, are in the working
   tree or on the branch.
4. **Deployment evidence is missing.** You cannot show which commit staging runs, or that it reports
   `environment: staging`. Report "not verified" rather than "deployed".
5. **Anything would touch production:**
   - pushing or merging to `main`;
   - a production deploy or redeploy;
   - production environment variables or settings;
   - production data or migrations;
   - running scripts against crm.madio.in or its API.
6. **The fix needs a secret or real customer data** you were not given, or the only way forward is to read or
   print one.
7. **The change touches more than one module** and the user has not yet seen the impact list (`CLAUDE.md`).

## The workflow

### 1. Baseline: preserve existing work

Before editing anything, record:

- `git status`, `git branch --show-current`, `git log --oneline -5`;
- `git fetch` and compare the branch with `origin/<branch>`, `origin/preview` and `origin/main`.

Rules:

- Work on the branch the session or the user names; do not invent one.
- Never discard, stash-and-forget, reset or overwrite changes you did not make.
- If the tree is dirty or the branch has diverged in a way you do not understand, stop (condition 3).
- Note the last green CI run for the current commit, and whether `main` and `preview` hold anything this branch
  lacks.

### 2. Understand before proposing

- Read the code you are about to change and its callers: models (`backend/models.py`), the route and its normalizer
  in `backend/server.py`, the pure module (e.g. `lifecycle.py`, `work_schedule.py`), and the screen in
  `frontend/src/pages/`.
- Read the matching `docs/*.md` named in `CLAUDE.md` and the existing tests for that area.
- Reproduce the problem first (a failing test, a local request, or a local browser run), so the fix is proven,
  not assumed.

### 3. Pick one small, high-impact change

- Do one improvement per run unless the user explicitly asks for more.
- Prefer, in order:
  1. data-integrity or security bugs;
  2. wrong numbers or lost records;
  3. broken everyday flows;
  4. clarity for the sales team.
- State the issue, why it matters, and what you will not change.
- If several issues compete, name the others as follow-ups; do not fix them silently.
- If a decision belongs to the owner (business rule, wording customers see, who may see what), ask with options
  and a recommendation.

### 4. Protect data integrity

Check the change against the records it can affect, and keep the rules in `CLAUDE.md`. In particular:

- **Leads and customers:** phone uniqueness; `customer_id` / `project_id` links (`relations.py`); visitor-to-lead
  conversion stays idempotent.
- **Several divisions:** `divisions` and `division` stay in step (`_shape_divisions`); per-division presets,
  numbering and reports keep working.
- **Quotations and orders:** totals follow the lines; GST and division money rules; approvals; conversion locks.
- **Inventory and purchasing:** every stock movement goes through `_post_stock_move`; reservations and issues
  balance; landing prices stay hidden from non-cost staff.
- **Deliveries and goods receipts:** status steps and the step tasks stay consistent (`docs/STOCK_FLOW.md`).
- **Scheduling and tasks:** one `tasks` collection; reminders follow moved tasks.
- **Finance:** P&L before GST; payments, balances and cashbooks reconcile; Tally records stay read-only.

Every query goes through `tenancy.scope` / `tenancy.stamp`, and no record is read across companies. Older records
must keep working: values left unchanged are not re-validated, and new fields need safe defaults.

### 5. Implement with regression tests

- Keep the diff minimal and in the style of the surrounding code.
- Do not rename or restructure outside the task.
- Add a test that fails before the change and passes after it. Put it in `backend/tests/`, using synthetic data
  and an in-memory database (`mongomock_motor`).
- Cover the edges that matter:
  - another company cannot see or change the record;
  - permission refusals;
  - old records without the new field;
  - repeated calls.
- For a screen change, add or extend a frontend test where one exists.
- Update the matching `docs/*.md`, and `CLAUDE.md` when a new module or rule appears.

### 6. Run the checks

- Backend: `python -m pytest tests -q` from `backend/`. Report the counts; a skipped test is reported with its reason.
- Frontend: `CI=true npm run build` from `frontend/`, and the frontend tests if the change touches the UI.
- For a UI change, run the app locally (in-memory server, `backend/tests/run_local_server.py`) and exercise the
  flow in a browser at desktop and phone width. Check for page errors and failed API calls.
- Re-read your own diff for anything CI or a reviewer would reject.

Commit only when everything is clean. Use small commits with clear messages, and never commit a secret, a
backup, a real file the user shared, business data, or `frontend/wrangler.toml`.

### 7. Confirm staging isolation before anything writes to staging

Before any write to the staging environment (a smoke run, test records, uploads, sending anything), show that
staging is isolated. Use the repository's own checks:

- `/api/health` through https://staging.madio.in reports `environment: staging`; `/api/ready` also shows the
  database is reachable.
- The owner's isolation proof (`docs/STAGING_SMOKE_PLAN.md` A3, `backend/tools/isolation_check.py --compare`):
  - `ISOLATION PASS`;
  - a different database and credentials, signing key, file storage folder;
  - messaging variables unset.

  What the tool does:
  - It only reads the environment variables of the shell it runs in: no network, no database, no writes except
    the JSON file named by `--out`.
  - It prints flags, non-secret names, and 10-character fingerprints, never values.

  How it must be run:
  - The owner runs it where each environment's variables are set: the Render service's shell, if its plan offers
    one, or their own machine with that environment's variables exported in a private shell.
  - Run `--production --out production.json` there first, then `--compare production.json` with staging's
    variables.
  - Keep both JSON files out of the repository and delete them afterwards.
  - You cannot run it yourself: never ask for, fetch or handle the variable values. Ask the owner for the final
    PASS/FAIL lines only.
- Staging holds no production data.

If any part cannot be shown (for example, staging is unreachable from this environment, or the proof is
missing or stale), stop (condition 1). Say which part is unproven. You may still push code to `preview`; you may
not write data to staging.

### 8. Put it on staging (never production)

How deploys actually start (check this again if `render.yaml`, the workflows or the hosting settings change):

- **A push is a deploy.**
  - Render auto-deploys the staging API on every commit to `preview`, and the production API on every commit to
    `main`. It does not wait for CI.
  - Cloudflare Pages' Git connection builds `preview` for the staging site and `main` for crm.madio.in.
- **Other branches** get a Cloudflare preview build on the production Pages project.
  - Don't use those preview addresses for testing.
  - Their `/api` proxy refuses when no backend is configured, but that is a dashboard setting you cannot see.
- **The GitHub workflows are not the deploy path.** **deploy staging** and **deploy production** exist, but report
  "not configured yet … Nothing deployed" until the owner adds their secrets (`docs/CI_CD.md`). Their success is
  not deploy evidence.
- **Pull request or fast-forward:** `docs/CI_CD.md` describes a pull request into `preview`. A merged pull request
  and a fast-forward are both a push to `preview` and deploy the same way. The owner has authorised the fast-forward
  route in this project, so use it unless the user asks for a pull request.

Steps:

- Push the tested commit to the working branch and wait for "backend tests" to pass on that exact commit.
  Because a push to `preview` deploys at once, nothing untested may reach it.
- Update `preview` only by fast-forwarding it to that green commit, and only if it fast-forwards.
  - Never force-push.
  - Never merge unrelated work.
  - Do not open a pull request unless the user asks.
- Gather evidence:
  - the staging API's Render deploy for that commit is `live` (Render dashboard, or the Render tools when
    connected);
  - the "Cloudflare Pages: crm-staging" check on that commit says the deploy succeeded;
  - `/api/health` through https://staging.madio.in reports `environment: staging`;
  - `version.json` exists only when the GitHub pipeline deploys.
- With isolation confirmed (step 7), run `backend/tests/staging_smoke.py`.
  - Point `--base` at the staging API address: `api_url` in `.github/workflows/deploy-staging.yml`. Do not use
    https://staging.madio.in: the script refuses any host containing `madio.in`.
  - It needs the staging-only passwords in `E2E_ADMIN_PASSWORD` / `E2E_USER_PASSWORD`, set by the owner in the
    shell, never in chat.
  - It writes only synthetic "ZZ Smoke" records and refuses production.
- Then check the changed flow by hand with synthetic data: invalid phone numbers (`90000000xx`) and names
  starting "ZZ".
- If you cannot reach staging, report the deploy as **not verified** and list what the user should check.

### 9. Production is the owner's decision

- Never push or merge to `main`, run or re-run **deploy production**, roll production back or forward, change
  production settings or environment variables, or run migrations or scripts against production — unless the owner
  explicitly approves that exact action in this conversation.
- An approval covers only the action and commit named. It does not carry over to the next change.
- When approved, follow the repository's release practice:
  1. fast-forward only;
  2. CI green on the exact commit;
  3. record the current production deploy as the rollback point;
  4. watch the deploy and its logs, and report what you saw.

### 10. Report

End every run with:

- **Baseline:** branch, starting commit, working-tree state, CI state, what `main` and `preview` held.
- **Selected issue:** what, why it matters, how it was reproduced, what was deliberately left out.
- **Changed files:** each with a one-line reason.
- **Test evidence:** the commands and their results (counts, failures, skips with reasons), plus browser checks.
- **Staging verification:**
  - commit deployed and deploy run result;
  - environment reported;
  - isolation proof status;
  - smoke and manual checks;
  - or exactly what is **not verified** and why.
- **Remaining risks and follow-ups:** what could still go wrong, decisions the owner must make, issues seen but not
  fixed.

## Secrets and customer data

- Never print, log, paste or commit a credential, token, connection string, PIN, password or environment value.
  Describe a setting by name and whether it is set, not by its value.
- Use synthetic data in tests and on staging. Files or data the user shares (vendor PDFs, sheets, customer lists)
  stay in the scratchpad: never commit them or copy them into staging.
- Do not quote real customer names, phones or amounts in commits, docs, test fixtures or reports.
