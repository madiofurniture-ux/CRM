# Backup and restore

The CRM's business lives in one MongoDB database (`DB_NAME`, MADIO: `madio_crm`).
Uploaded files are **not** in MongoDB: they are in SharePoint (`docs/SHAREPOINT.md`).
Until this tool existed nothing in the repository could take a copy of the data.

## What the tool does

`backend/tools/db_backup.py` (needs `pymongo`, already in `requirements-prod.txt`):

```bash
cd backend
export MONGO_URL=...   DB_NAME=madio_crm        # the same variables the server uses
python tools/db_backup.py backup  /secure/place/madio-2026-10-11.tar.gz
python tools/db_backup.py verify  /secure/place/madio-2026-10-11.tar.gz
python tools/db_backup.py restore /secure/place/madio-2026-10-11.tar.gz --into-db madio_crm_restore
```

* `backup` reads every collection (ObjectIds, dates, nested data and **indexes**, including
  unique ones) into one `.tar.gz` with a manifest of record counts and SHA-256 checksums. It
  never writes to the database. The file is created with owner-only permissions and appears
  under its final name only when complete.
* `verify` re-reads the file and checks every checksum and count. A changed record, a
  manifest that disagrees with the data, or an unexpected file is refused.
* `restore` loads into a database **you name**. It refuses a database that already holds
  data unless `--replace`, and refuses the production `DB_NAME` unless you also pass
  `--replace --confirm-db <name>`. Nothing is loaded if verification fails.

Tested on an in-memory database (`tests/test_db_backup.py`, 9 tests; each deliberate breakage
of the tool is caught). **It has not been run against the real Atlas database**: that is the
drill below.

## Where the file may live

A backup holds every customer, price, cost and salary record. (The repository is private since
October 2026; that does not make it a place for business data.)

* never commit a backup, and never let an **unencrypted** one leave the machine that took it;
* keep it in a place only the owner can open (the restricted SharePoint folder below, or an
  encrypted drive), encrypted: the nightly workflow uses `openssl enc -aes-256-cbc -pbkdf2`; by hand
  `gpg -c file.tar.gz` or a password-protected 7-Zip archive works too. Keep the passphrase in a
  password manager, not beside the file;
* keep the environment values (`MONGO_URL`, `JWT_SECRET`, `SHAREPOINT_*`, `WHATSAPP_*`) in the
  password manager too: a restored database is useless without a way to run the server.

## No-cost automated backup (nightly workflow)

`.github/workflows/db-backup.yml` runs at 02:17 IST every night (and on demand from the Actions tab):

1. `db_backup.py backup` + `verify` against production (read-only);
2. **restore check**: the file is restored into a throwaway MongoDB 7 on the runner, every collection's count
   checked against the manifest. Every night is a small restore drill;
3. encrypted with AES-256 (`BACKUP_PASSPHRASE`), decrypted again and compared byte for byte, then the plain
   copy is shredded;
4. the `.enc` file is copied to the company SharePoint with the existing Graph app registration
   (`backend/tools/backup_offsite.py`), into **`CRM Backups/madio/db/`**: a separate folder from the CRM's
   uploaded files. Old copies are pruned: the newest 14, plus the newest of each of the last 12 months.
   Only files named `madio-crm-YYYY-MM-DD…tar.gz.enc` are ever deleted.

Cost: nothing extra. A run takes about 2 minutes of the private repository's 2,000 free Actions minutes a
month (≈ 60/month); storage is in the Microsoft 365 plan the company already has. A second copy for free:
sync the `CRM Backups` folder to the office PC with OneDrive ("Always keep on this device"), which gives an
on-premises copy too.

Without the secrets the job does nothing and stays green, so it is safe to merge before the setup. Scheduled
workflows only run from `main`: it starts after the release that carries it is merged.

### Why the backups stopped (22 Nov 2026) and how they restart

From 22 Nov every workflow failed within seconds, the backup included (last good backup: 21 Nov, 07:14 IST). The
cause was the **keep-backend-alive** workflow: it pinged the API every 10 minutes, and on a private repository each
run is billed as at least one minute, about 4,300 minutes a month against the 2,000 free. Its schedule is now off,
so a month's use is roughly the backup (≈ 60) plus "backend tests" on each push.

To restart, the owner:

1. **Keeps the API awake another way** (else the first click after 15 idle minutes waits 30–60 s again). Either:
   * a free outside pinger: cron-job.org or UptimeRobot, a check every 10 minutes on
     `https://madio-crm-api.onrender.com/api/` (no sign-in, nothing secret); or
   * Render → `madio-crm-api` → Settings → Instance type → **Starter** (paid; never sleeps, also faster,
     `docs/PERFORMANCE.md`). Then no pinger is needed.
2. **Gets this month's Actions minutes back**: GitHub → Settings → Billing and plans → set a small spending limit
   for Actions (a dollar or two covers the rest of the month), or wait for the monthly reset.
3. Actions → **database backup** → *Run workflow*, and check the new file in SharePoint `CRM Backups/madio/db/`.

Until then a backup can be taken by hand on any PC with the read-only `crm_backup` connection string
(`python tools/db_backup.py backup …`, "What the tool does" above).

### Owner setup (once, about 15 minutes)

1. **Atlas → Database Access → Add user** `crm_backup`, built-in role **read** on `madio_crm` only (it cannot
   change data). Network Access must allow GitHub's runners: if the cluster already allows `0.0.0.0/0` for
   Render, nothing to do.
2. **SharePoint**: create the folder `CRM Backups` in the same document library, restricted to the owner
   (and the accountant if wanted). The CRM's app registration already has write access to the library.
3. **GitHub → Settings → Secrets and variables → Actions → New repository secret**:

   | Secret | Value |
   |---|---|
   | `BACKUP_MONGO_URL` | the `crm_backup` user's connection string |
   | `BACKUP_DB_NAME` | `madio_crm` |
   | `BACKUP_PASSPHRASE` | a long random passphrase (≥ 20 characters), saved in the password manager **first** |
   | `SHAREPOINT_TENANT_ID`, `SHAREPOINT_CLIENT_ID`, `SHAREPOINT_CLIENT_SECRET`, `SHAREPOINT_SITE_URL` | the same values as on Render (`SHAREPOINT_LIBRARY` too if it is not `Documents`) |

   Optional repository **variables**: `BACKUP_SHAREPOINT_FOLDER` (default `CRM Backups`), `BACKUP_TENANT`
   (default `madio`), `BACKUP_ARTIFACT=true` to also keep the encrypted file 30 days as a workflow artifact
   (counts against the free 500 MB Actions storage).
4. Actions → **database backup** → *Run workflow*; check the green run and the file in SharePoint. Then do
   the decrypt-and-restore below once on any PC, so you know the passphrase works.

If the passphrase is lost the backups cannot be opened by anyone. Rotate it by changing the secret: older
files keep the old passphrase, so keep both until those files are pruned.

### Restoring from the nightly file

```bash
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in madio-crm-2026-10-19T0217.tar.gz.enc -out madio.tar.gz
cd backend && python tools/db_backup.py verify madio.tar.gz
python tools/db_backup.py restore madio.tar.gz --into-db madio_crm_restore     # then "Recovering production"
```

(On Windows `openssl` comes with Git for Windows: run it in Git Bash.)

## Suggested routine (owner decides)

| What | When | Keep |
|---|---|---|
| Nightly workflow above (backup, verify, restore check, encrypted SharePoint copy) | every night, automatic | 14 daily + 12 monthly |
| `backup` + `verify` by hand | before every deploy and every go-live data load | until the next nightly copy |
| Copy of the SharePoint `CRM Images and content` folder | follows SharePoint's own retention and recycle bin (93 days); confirm versioning is on | per company policy |
| Full restore drill against a real cluster (below) | once before go-live, then quarterly | note the date and the record counts |

Take it at a quiet hour: collections are copied one after another, so a backup taken while
people are saving is consistent within each collection but not guaranteed across them.
Memory: a collection is held in memory while it is written, which is fine for this business's
size (the whole database is expected to be well under a few hundred MB).

**Atlas:** which tier the cluster is on is not visible from the repository. The free M0 tier
has no backups at all; paid tiers have snapshots you can restore from the Atlas console. Check
the cluster's **Backup** tab; if it says nothing is taken, the nightly workflow is the only copy.

## Restore drill (do this once before go-live)

**One command** (`backend/tools/restore_drill.py`, 10 tests): it backs up a source database (read-only),
verifies the file, restores it into a throwaway database, compares every collection record by record and
every index, prints sizes and timings, and empties the throwaway database. It refuses a drill database whose
name does not contain `drill` or `staging`, one that is not empty, or one that is the source.

```bash
cd backend
export MONGO_URL=...                  # credentials you approve for this; for staging use the staging cluster's
python tools/restore_drill.py --source-db madio_crm_staging --drill-db madio_crm_staging_restore_drill \
       --out /secure/place/drill.tar.gz
```
Expected last line: `DRILL PASS`. Run it first against **staging**, then (read-only on the source) against
production into a `..._drill` database. **Status: not yet run against any real MongoDB.** The sandbox has no
MongoDB and no route to Atlas, so it is proven on an in-memory database only; the run on a real cluster needs
credentials you approve.

The manual version, if you prefer to see each step:

1. Take a backup and `verify` it. Note the counts it prints.
2. `restore ... --into-db madio_crm_drill` (a new name, so production is untouched).
3. In Atlas (or `mongosh`) compare a few collection counts (`leads`, `quotes`, `sales`,
   `payments`, `users`) with the manifest. Point a **staging** server at `madio_crm_drill`
   (`APP_ENV=staging` requires the database name to contain `staging`, so name it
   `madio_crm_staging_drill`) and sign in.
4. Drop the drill database. Record the date, the file size, the time it took (that is your
   recovery time) and the age of the backup (that is your data-loss window).

## Recovering production

1. Stop writes: suspend the Render service (or put it in maintenance mode).
2. `restore <file> --into-db <new name>`, check counts, then either point `DB_NAME` at the new
   database in Render, or (if you must reuse the name) `--into-db madio_crm --replace --confirm-db madio_crm`.
3. Redeploy/resume, sign in, spot-check the newest records. People will have to re-enter whatever
   happened after the backup: say so to them.

Sessions survive a restore (tokens are signed with `JWT_SECRET`), but PIN changes made after the
backup are lost with it.
