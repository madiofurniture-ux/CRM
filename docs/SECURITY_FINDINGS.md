# Confidentiality and credential findings (2026-10-11)

Scope: the repository `madiofurniture-ux/CRM` at `5c31360` and its Git history, its workflow files, and
its configuration examples. No secret value appears in this document. Nothing was deleted and no Git
history was rewritten.

## 1. Repository visibility and `main`

| Item | State when checked | Done by me | Why not |
|---|---|---|---|
| Visibility | **Public** (created 2026-04-03) | No | The session's GitHub proxy refuses repository-settings writes ("not permitted through this proxy"). |
| `main` protection | **None** (API: "Branch not protected"); `main` auto-deploys to Render and Cloudflare Pages | No | Same refusal. |
| Forks | **1 public fork**: `charithpentapati-debug/madio_CRM`, created 2026-10-08 | No | Not mine to act on. |
| Open branches | 24 on the remote, 12 pull requests ever | n/a | |

**A public fork keeps its own copy.** Making the original private does not make that fork private or
remove its contents. Find out who this person is. If they should not have the data, ask them to delete
the fork (a fork of a public repository cannot simply be set to private by its owner), and treat the data
as already copied either way.

### Manual steps (you have admin; about five minutes)
1. **Make it private:** GitHub → the repository → *Settings* → *General* → scroll to *Danger Zone* →
   *Change repository visibility* → *Make private* → type the name to confirm.
2. **Check the deploy links still work** (a private repository needs the GitHub App installed on it):
   Render → `madio-crm-api` and `madio-crm-api-staging` → *Settings* → *Build & Deploy* shows the repo
   and "Auto-Deploy: Yes"; Cloudflare Pages → the project → *Settings* → *Builds* shows the repo. If
   either says the repository is unreachable, re-authorise the GitHub App for this repository.
3. **Protect `main`:** *Settings* → *Branches* → *Add branch ruleset / protection rule* for `main`:
   * Require status checks to pass: **`test`** and **`frontend`** (both from the workflow *backend tests*).
   * Block force pushes and deletions.
   * Recommended: *Require a pull request before merging* (so Render and Cloudflare never deploy an
     unreviewed push). Leave "include administrators" off if you want to be able to merge in an emergency.
   * Note: branch protection on a **private** repository needs GitHub Pro (personal account) or a paid
     organisation plan. If you are on the free plan, protection is available only while it is public, which
     is another reason to decide on a plan now. Private repositories also have a monthly Actions-minutes
     allowance (2,000 on the free plan); the last run of this workflow took about 1.5 minutes.
4. *Settings* → *Code security* → turn on **Secret scanning** and **Push protection** (free for public;
   part of GitHub Secret Protection for private).
5. *Settings* → *Actions* → *General*: workflow permissions "Read repository contents" only.

## 2. Confidential content that is in the repository (and its history)

| Path | What it is | First added | Notes |
|---|---|---|---|
| `backend/data/inventory.json` | 643 stock items with **landing cost**, MRP, margin and vendor for each | `c661833` (2026-09-09) | Landing price is the figure the CRM hides from sales staff (`_can_see_cost_prices`). |
| `backend/data/sales.json` | 80 sales rows: **customer names**, product, **purchase cost**, rate, vendor | `c661833` | Personal data and margin. |
| `backend/data/vendors.json` | 25 supplier records (contacts) | `c661833` | Supplier names are admin/accounting-only in the CRM. |
| `MADIO_CRM_v16.html`, `MADIO_CRM_v16 (3).html` (older), `index.html` | The legacy single-file app, which embeds data | `c661833` or earlier (a copy named `(3)` is older) | Customer names and localities. Not served by the frontend host as configured (`netlify.toml` builds `frontend/`); Cloudflare Pages' build root could not be checked. |
| `.reports/backend.log` | A local server log | | Contains a Windows user-profile path (the developer's account name). Low. |
| `.gradle/**` (binary caches) | Android build caches | | No business data; should not be tracked. |
| `.claude/settings.json` | Editor permissions | | No secrets (keys: `enabledPlugins`, `permissions`). |
| `backend/tools/migrate_from_sheets.py` | Reads a Google Apps Script web app URL (a "capability URL"), key from the environment | | The URL is public in the repository; confirm the script rejects calls without its API key, or retire it. |

These files are needed by `seed.py` to load a fresh database, so I did not remove them: removing them
from the current tree would not remove them from history, and it would break a fresh install.

## 3. Credential scan (all branches, all reachable history, current tree)

Patterns searched, counted without printing values: private keys; AWS access keys; GitHub tokens;
Slack tokens; Google API keys; Anthropic and OpenAI-style keys; MongoDB URIs with an embedded password;
Azure client-secret shape (the SharePoint secret's family); three-part JWTs; and
`NAME = "long literal"` assignments for secret-like names.

| Result | Detail |
|---|---|
| Private keys, cloud keys, tokens, JWTs, Azure-secret shapes | **0 matches** in any commit |
| MongoDB URI with a password | 1 match: `DEPLOY.md` uses the placeholder form `mongodb+srv://USER:…@cluster.xxxx.mongodb.net` (a template, not a credential) |
| Secret-name assignments | 120 matches, all variable names (`os.environ.get("SHAREPOINT_CLIENT_SECRET")`, `SHEETS_API_KEY` read from the environment, test dummies such as `"s-1"`) |
| The previously exposed SharePoint client secret | **Not in the repository or its history** (no Azure-secret-shaped string anywhere) |
| Workflow files | No `secrets.*` references and no `pull_request_target`; the e2e job generates throwaway PINs per run |
| Actions logs of the release run | Could not be downloaded through the proxy (the log endpoint returned an error), so **not scanned**; the workflow prints no environment values |
| Config examples | `render.yaml` marks every secret `sync: false` or `generateValue`; `docs/SHAREPOINT.md` and `DEPLOY.md` describe where to put values, none contain one |

Limits of this scan: it finds known shapes, not every possible secret; dangling objects and anything
GitHub holds outside Git (closed-PR comments, deleted branches' cached views) were not searched. The
PINs in `SEED_PINS` are never committed (the code says so and the scan found none).

## 4. The SharePoint client secret: treat as compromised

It was pasted into a chat transcript, so it exists outside your control even though it is not in Git.
Do not send the replacement to anyone, including me.

### Rotation and redeploy checklist
1. **Create the new secret.** Azure portal (Microsoft Entra ID) → *App registrations* → the CRM's app →
   *Certificates & secrets* → *New client secret* → choose an expiry (6 to 12 months) → copy the **Value**
   immediately (it is shown once). Store it in your password manager only.
2. **Put it where the server reads it.** Render → `madio-crm-api` → *Environment* → edit
   `SHAREPOINT_CLIENT_SECRET` → *Save*. Do the same on `madio-crm-api-staging` if it has the setting.
   Saving restarts the service. Never put it in a file, the repository, a chat, or a GitHub secret you
   do not need.
3. **Check it works.** Sign in as an administrator → Admin → Storage status (`GET /api/admin/storage/status`)
   should show `"ok": true` with `STORAGE_BACKEND` = `sharepoint`.
4. **Retire the old secret.** Back in Azure, delete the **old** secret (the one pasted in chat) once step 3
   passes. Until you do, it still works.
5. **Look for misuse during the exposure window.** Entra → *Enterprise applications* → the app →
   *Sign-in logs* → *Service principal sign-ins*: look for IP addresses or times you do not recognise.
   SharePoint admin → *Reports* / site *Audit log*: look for file reads, downloads or deletions you did not
   make by that app.
6. **Reduce what it can do.** If the app has tenant-wide *Sites.ReadWrite.All*, replace it with
   *Sites.Selected* granted to the one site (`MadioFurniture`), so a future leak reaches one site only.
7. **Rotate the rest if the repository's data copy worries you:** the Atlas database user's password
   (then update `MONGO_URL`), `JWT_SECRET` (signs everyone out), any WhatsApp token, and the 4-digit PINs
   of administrator accounts (F15). None was found in the repository; this is precaution.

## 5. History: nothing rewritten; plan if you approve it

Making the repository private stops new readers. It does not recall copies already taken (the fork above,
clones, caches). Purging files from history is possible but is destructive and shared history changes for
everyone, so it needs your explicit approval. Plan, if you give it:
1. Freeze pushes; tell collaborators. Merge or close open pull requests.
2. **Recovery copy first:** `git clone --mirror` the repository to an offline, encrypted location. Verify it
   by cloning from it. Keep it until step 6 is signed off.
3. Rewrite with `git filter-repo --invert-paths` for the paths in section 2 (data files, legacy HTML,
   `.reports`, `.gradle`), in a fresh mirror clone, never the working repository.
4. Force-push all branches and tags; ask GitHub Support to purge cached views and pull-request refs.
5. Every collaborator re-clones (their old clones still contain the data).
6. Re-run the full suite and CI; redeploy; confirm Render and Cloudflare build from the rewritten `main`.
The fork and any earlier clones keep the data regardless, so a rewrite protects against future discovery,
not past copies.

## 6. Findings register

| # | Finding | Severity | Status |
|---|---|---|---|
| SF-1 | Repository is public and holds landing costs, customer names and supplier contacts | High | **Resolved: verified private** on 2026-10-11 (GitHub API `private: true`). Data copied while it was public stays copied (SF-3) |
| SF-2 | `main` is unprotected and auto-deploys | High | **Open: cannot be enforced on the current plan.** GitHub answers "Upgrade to GitHub Pro or make this repository public" for branch protection and rulesets on a private repository. The earlier `nEW` ruleset can no longer be read or enforced. Options below |
| SF-3 | A public fork of the repository exists (created 2026-10-08) | High | **Open: not verified.** The parent now lists 0 forks, but GitHub *detaches* public forks when a repository goes private: the copy normally still exists, public, under its owner's account. I cannot read it (outside this session's scope). Identify the owner and have them delete it, then check `github.com/charithpentapati-debug/madio_CRM` while signed out |
| SF-4 | SharePoint client secret exposed in chat | High | **Open: no evidence of rotation.** Render shows no environment-change deploy on either service since 2026-10-09 (checked again after the repository went private: no events at all since 2026-10-10 07:00). Provide non-secret proof (section 4) |
| SF-5 | No credential found in Git or in the workflow files | | Verified for the patterns above |
| SF-6 | Release-run Actions logs not retrievable here | Info | Not scanned |
| SF-7 | `migrate_from_sheets.py` embeds a capability URL | Low | Open: confirm key enforcement or retire |
| SF-8 | `.gradle/` and `.reports/` are tracked | Low | Open: untrack with your approval |
| SF-9 | Customer personal data was publicly readable | Legal | Take advice on whether notification duties apply to you (India's DPDP Act and your contracts); I cannot advise on this |

### Protecting `main` when GitHub will not (SF-2)
GitHub withholds branch protection and rulesets from private repositories on the free plan. Pick one:
1. **GitHub Pro** (about US$4 a month for the account that owns the repository): then *Settings > Branches* (or *Rules > Rulesets*)
   for `main`: require status checks `test` and `frontend`, block force pushes and deletion, and (recommended) require a pull request.
2. **No upgrade:** Render > `madio-crm-api` > *Settings > Build & Deploy* > **Auto-Deploy: After CI Checks Pass** (instead of *On Commit*), and the
   same for the staging service. A red push to `main` is then never deployed. It does not stop a push, so keep to the rule "work on a branch, merge
   after green CI" and keep the number of people with write access small (*Settings > Collaborators*).
3. After either: re-run the check in `docs/GOLIVE_SPRINT_STATUS.md` Checkpoint 10 (it prints the protection response).
Also confirm the private repository is still connected: Render (*Settings > Build & Deploy* shows the repository and no "cannot access" notice)
and Cloudflare Pages (*Settings > Builds*). If either lost access, re-authorise the GitHub App for this repository.
