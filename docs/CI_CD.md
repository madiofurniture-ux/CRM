# CI/CD: staging and production pipelines

Two separate pipelines on free plans only (GitHub Free private repository, Cloudflare Pages Free, Render Free):

| | Staging | Production |
|---|---|---|
| Site | `staging.madio.in` | `crm.madio.in` |
| Branch | `preview` | `main` |
| Workflow | `.github/workflows/deploy-staging.yml` | `.github/workflows/deploy-production.yml` |
| Cloudflare Pages project | `madio-crm-staging` (own project) | `madio-crm-production` (own project) |
| API (Render) | `madio-crm-api-staging` (staging database) | `madio-crm-api` |
| Starts | every green push to `preview` | every green push to `main` once `PRODUCTION_AUTO_DEPLOY=true`; or by hand |

Both call the same steps in `.github/workflows/deploy.yml`, so staging rehearses exactly what production will run.

## Flow

```
feature branch ──PR──▶ preview ──(backend tests green)──▶ deploy staging ──▶ staging.madio.in
                         │
                         └──PR "release"──▶ main ──(backend tests green)──▶ deploy production ──▶ crm.madio.in
```

1. Work on a branch, open a pull request into `preview`. "backend tests" runs on it (backend suite, HTTP and
   tenant-isolation tests, staging smoke on an in-memory server, frontend tests, proxy check, production build).
2. Merge: the tests run again on `preview`; when green, **deploy staging** runs on that exact commit.
3. Check staging.madio.in. When happy, open a pull request `preview` → `main`. Merging it is the release approval.
4. Tests run on `main`; when green, **deploy production** runs on that exact commit.
5. Hotfix: pull request straight into `main`, then merge `main` back into `preview` so they don't drift apart.

"backend tests" runs once per change (Dec 2026): on pushes to `main` and `preview`, and on pull requests. A push to
any other branch runs nothing until it has a pull request (it used to run twice, once for the push and once for the
pull request). A newer commit on a pull request cancels the older run; runs on `main` and `preview` are never
cancelled, because the deploy gate needs a passed run on the commit it deploys. pip downloads are cached.

Each deploy run:

1. **gate**: the commit is on the right branch, "backend tests" passed on it, staging's API URL contains
   `staging` and production's does not, the two Pages projects differ. An automatic run whose commit is no longer
   the branch tip is skipped (the newer commit deploys itself). Not configured yet → a notice, nothing deployed.
2. **api**: Render deploy hook with `?ref=<commit>` (Render builds the tested commit, not whatever the branch holds
   by then), waits until the deploy is `live` (Render API) and checks `/api/health` reports `staging` /
   `production`. A failed API deploy stops the run before the front end changes.
3. **web**: builds the React app for that target (`REACT_APP_ENV`, the staging banner), writes `version.json`
   (the commit), writes the project's `wrangler.toml` (its name and `BACKEND_URL`, the API its `/api` proxy
   forwards to) and uploads with Wrangler (Direct Upload). Then it checks the new deployment's own URL and the
   public domain: the page loads, `version.json` is this commit, and **`/api/health` through the site reports the
   expected environment**. Staging reaching production (or the reverse) fails the run.
4. **smoke** (staging only, optional): `tests/staging_smoke.py` against the staging API: synthetic "ZZ Smoke"
   records only; it refuses production addresses.

`frontend/wrangler.toml` is generated on the runner and is in `.gitignore`: never commit one (a committed file
would also change the old Git-connected Cloudflare project's settings).

## Render branches (Blueprint)

`render.yaml` is a Render Blueprint. When it changes on `main`, Render applies it to both services, and a service
with no `branch:` is put on the repository's default branch. That moved `madio-crm-api-staging` onto `main` on
21 Oct 2026, so pushes to `preview` stopped deploying to staging. Each service now names its branch (`main`,
`preview`). If staging ever stops following `preview`, set it back: Render → `madio-crm-api-staging` → Settings →
Build & Deploy → Branch → `preview`.

## Rollback

- Front end, fastest: Cloudflare → the project → Deployments → an older one → **Rollback**.
- Whole release (API + front end): Actions → **deploy production** → Run workflow → `ref` = the older commit on
  `main`, `confirm` = `crm.madio.in`. It is re-checked (on `main`, tests passed) and redeployed.
- Render alone: the service → Events → an older deploy → **Rollback**.

The database is not rolled back by any of these: releases must keep reading data written by the previous one.

## What GitHub Free cannot do (and what stands in for it)

- **No branch protection or rulesets** on a private repository ("Upgrade to GitHub Pro or make this repository
  public"). Stand-in: production deploys only from `main`, only commits that passed the tests, only through this
  workflow once Render/Cloudflare auto-deploy is off. Keep write access to the owner (and anyone trusted to
  release): anyone with write access can push to `main` or run the workflow.
- **No deployment environments / required reviewers** on a private repository. Stand-in: secrets named per target
  (`STAGING_*`, `PRODUCTION_*`), the `PRODUCTION_AUTO_DEPLOY` switch, and the typed `crm.madio.in` confirmation for
  manual runs. With GitHub Pro (~US$4/month) add branch protection on `main` (require a pull request and the
  `test` and `frontend` checks).

## Cost

| Item | Free allowance | Use |
|---|---|---|
| GitHub Actions (private) | 2,000 min/month | tests ≈ 4 min per push; a deploy ≈ 8–12 min (most of it waiting for Render's build); nightly backup ≈ 60 min/month |
| Cloudflare Pages | unlimited sites and bandwidth; Functions 100,000 requests/day | each `/api` call counts as one Functions request; ample for one showroom's staff |
| Render | free instances | unchanged |

The "keep backend alive" ping also uses minutes (each run bills at least one minute). If the monthly total gets
close, move that ping to a free uptime monitor (e.g. UptimeRobot, 5-minute checks of `/api/health`) and delete the
workflow.

## One-time setup (owner, about 30 minutes)

Nothing deploys until these are done; until then every run ends green with a notice. Do staging first.

**1. Cloudflare**
- My Profile → API Tokens → Create Token → *Custom*: Account → **Cloudflare Pages → Edit** (only that). Copy it.
- Copy the **Account ID** (Workers & Pages overview, right-hand side).

**2. Render** (for each service, staging first)
- Settings → **Deploy Hook** → copy the URL (it contains a key: treat it as a password).
- Account Settings → **API Keys** → create one (lets the pipeline see when a deploy is live or failed).

**3. GitHub** → Settings → Secrets and variables → Actions

| Secret | Value |
|---|---|
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | from step 1 |
| `RENDER_API_KEY` | from step 2 |
| `RENDER_STAGING_DEPLOY_HOOK` | `madio-crm-api-staging` deploy hook |
| `RENDER_PRODUCTION_DEPLOY_HOOK` | `madio-crm-api` deploy hook |
| `STAGING_E2E_ADMIN_PASSWORD`, `STAGING_E2E_USER_PASSWORD` | optional: staging passwords for the smoke test (never production's); `STAGING_E2E_*_PIN` only for accounts still on a PIN |
| `STAGING_READY_TOKEN`, `PRODUCTION_READY_TOKEN` | optional: the service's `READY_TOKEN`, only needed without `RENDER_API_KEY` |

| Variable | Value |
|---|---|
| `STAGING_SITE_URL` | `https://staging.madio.in`, **after** the domain moves (step 5) |
| `PRODUCTION_SITE_URL` | `https://crm.madio.in`, after the domain moves (step 6) |
| `PRODUCTION_AUTO_DEPLOY` | `true` once a manual production run has passed (step 6) |
| `STAGING_PAGES_PROJECT`, `PRODUCTION_PAGES_PROJECT` | optional: project names (defaults `madio-crm-staging`, `madio-crm-production`) |

**4. Merge the pipeline to `main`.** GitHub starts `workflow_run` workflows and shows "Run workflow" only for
files on the default branch.

**5. Staging cut-over**
- Actions → **deploy staging** → Run workflow (`preview`). It creates the `madio-crm-staging` project, deploys,
  and checks the new `*.pages.dev` deployment.
- Cloudflare: old project → Custom domains → remove `staging.madio.in`; `madio-crm-staging` → Custom domains → add
  `staging.madio.in` (DNS is updated for you when the zone is on Cloudflare). Set `STAGING_SITE_URL`, run again:
  the public check must pass.
- Render `madio-crm-api-staging` → Settings → **Auto-Deploy: Off** (the pipeline deploys it now).

**6. Production cut-over** (pick a quiet hour; the domain move takes a minute)
- Actions → **deploy production** → Run workflow, `ref` `main`, `confirm` `crm.madio.in`. Check the
  `madio-crm-production` `*.pages.dev` deployment works (sign in).
- Move `crm.madio.in` to `madio-crm-production` as above; set `PRODUCTION_SITE_URL`; run once more.
- Render `madio-crm-api` → **Auto-Deploy: Off**. Set `PRODUCTION_AUTO_DEPLOY=true`.

**7. Retire the old front-end deploys**: the old Git-connected Cloudflare project → Settings → Builds → turn off
automatic deployments for production and previews (or delete the project once nothing points at it); Netlify
`madiocrm` → stop builds / unpublish, so `madiocrm.netlify.app` (an old build on the production API) is gone.

**CORS**: both sites call their API through their own `/api` (same origin), so `CORS_ORIGINS` is not needed for
them; leave the current values until the cut-over is done.

## Screen files after a release ("Loading chunk N failed")

Each screen is its own hashed file under `/static/`, cached for a year (`frontend/public/_headers`). Two guards keep a
release from stranding anyone:

- `frontend/functions/static/[[path]].js` answers 404 (no-store) for a `/static/` file the deployment doesn't have.
  Without it Cloudflare Pages sends the index page with status 200, `_headers` marks it immutable, and the browser keeps
  that page as the screen's file for a year: the screen fails on every load, hard refresh included (Quote Builder,
  2026-12-13).
- Screens load through `lazyRetry` (`frontend/src/lib/lazyRetry.js`): a failed download is fetched again with
  `cache: "reload"` (replacing a bad cached copy) and retried three times; only then does `ErrorBoundary` reload the
  page once for a new release.
