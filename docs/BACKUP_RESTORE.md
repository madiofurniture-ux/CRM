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

A backup holds every customer, price, cost and salary record. The repository is **public**:

* never commit a backup, and never upload one as a GitHub Actions artifact;
* keep it in a place only the owner can open (a company OneDrive/SharePoint folder with
  restricted access, or an encrypted drive), and encrypt it first: `gpg -c file.tar.gz`
  or a password-protected 7-Zip archive. Keep the password in a password manager, not beside the file;
* keep the environment values (`MONGO_URL`, `JWT_SECRET`, `SHAREPOINT_*`, `WHATSAPP_*`) in the
  password manager too: a restored database is useless without a way to run the server.

## Suggested routine (owner decides)

| What | When | Keep |
|---|---|---|
| `backup` + `verify`, from the office PC or any machine that can reach Atlas | nightly, or at least before every deploy and every go-live data load | 7 daily, 4 weekly, 12 monthly |
| Copy of the SharePoint `CRM Images and content` folder | follows SharePoint's own retention; confirm it is on | per company policy |
| Restore drill | once before go-live, then quarterly | note the date and the record counts |

Take it at a quiet hour: collections are copied one after another, so a backup taken while
people are saving is consistent within each collection but not guaranteed across them.
Memory: a collection is held in memory while it is written, which is fine for this business's
size (the whole database is expected to be well under a few hundred MB).

**Atlas:** which tier the cluster is on is not visible from the repository. The free M0 tier
has no backups at all; paid tiers have snapshots you can restore from the Atlas console. Check
the cluster's **Backup** tab; if it says nothing is taken, this tool is the only copy.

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
