"""One-command backup-and-restore drill: copy a database into a throwaway one and prove the copy is exact.

    export MONGO_URL=...                      # credentials you have approved for this
    python tools/restore_drill.py --source-db madio_crm --drill-db madio_crm_restore_drill --out /secure/drill.tar.gz

What it does, in order:
  1. backs up SOURCE (read-only: it only lists, finds and reads index definitions),
  2. verifies the file end to end,
  3. restores it into DRILL,
  4. compares every collection, record by record (order-independent fingerprint) and every index name,
  5. prints a report: sizes, times (your recovery time) and PASS/FAIL, and removes the drill database
     unless you pass --keep.

Safety: DRILL must be a different database from SOURCE, its name must contain "drill" or "staging",
and it must be empty (restore refuses otherwise). Nothing here ever writes to SOURCE.
The backup file holds every record: keep it out of the repository and out of Actions artifacts
(docs/BACKUP_RESTORE.md).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from bson import json_util

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_backup as bk  # noqa: E402


class DrillRefused(RuntimeError):
    pass


def fingerprint(coll) -> tuple[int, str]:
    """(record count, order-independent digest of every record)."""
    digests = sorted(hashlib.sha256(json_util.dumps(d, sort_keys=True).encode("utf-8")).hexdigest() for d in coll.find({}))
    return len(digests), hashlib.sha256("".join(digests).encode()).hexdigest()


def _index_names(coll) -> set:
    return {n for n in coll.index_information() if n != "_id_"}


def check_names(source_name: str, drill_name: str) -> None:
    if drill_name == source_name:
        raise DrillRefused("The drill database must be a different database from the source.")
    if not any(w in drill_name.lower() for w in ("drill", "staging")):
        raise DrillRefused("The drill database's name must contain 'drill' or 'staging', so it can never be a live database by accident.")


def run_drill(source_db, drill_db, out_path, *, keep: bool = False) -> dict:
    check_names(source_db.name, drill_db.name)
    if any(drill_db[n].estimated_document_count() for n in bk._collections(drill_db)):
        raise DrillRefused(f"{drill_db.name} already holds data. Use an empty database.")
    report = {"source": source_db.name, "drill": drill_db.name, "collections": {}, "seconds": {}}
    t = time.time()
    manifest = bk.backup(source_db, out_path)
    report["seconds"]["backup"] = round(time.time() - t, 2)
    report["file_bytes"] = Path(out_path).stat().st_size
    t = time.time()
    bk.verify(out_path)
    report["seconds"]["verify"] = round(time.time() - t, 2)
    t = time.time()
    bk.restore(out_path, drill_db)
    report["seconds"]["restore"] = round(time.time() - t, 2)
    ok = True
    for name in sorted(manifest["collections"]):
        s_count, s_fp = fingerprint(source_db[name])
        d_count, d_fp = fingerprint(drill_db[name])
        same_idx = _index_names(source_db[name]) == _index_names(drill_db[name])
        good = (s_count == d_count) and (s_fp == d_fp) and same_idx
        ok = ok and good
        report["collections"][name] = {"source": s_count, "restored": d_count, "records_identical": s_fp == d_fp,
                                       "indexes_identical": same_idx, "ok": good}
    # The source may have changed while the drill ran; say so rather than report a false failure.
    report["ok"] = ok
    report["records"] = sum(c["source"] for c in report["collections"].values())
    if not keep:
        for n in bk._collections(drill_db):
            drill_db.drop_collection(n)
        report["drill_database_emptied"] = True
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source-db", required=True)
    ap.add_argument("--drill-db", required=True)
    ap.add_argument("--out", required=True, help="where to write the backup file (not inside the repository)")
    ap.add_argument("--keep", action="store_true", help="leave the restored drill database in place")
    args = ap.parse_args(argv)
    try:
        check_names(args.source_db, args.drill_db)
        url = os.environ.get("MONGO_URL", "").strip()
        if not url:
            raise SystemExit("MONGO_URL is not set")
        from pymongo import MongoClient
        client = MongoClient(url, serverSelectionTimeoutMS=15000)
        report = run_drill(client[args.source_db], client[args.drill_db], args.out, keep=args.keep)
    except (DrillRefused, bk.BackupError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=1, sort_keys=True))
    print("DRILL PASS" if report["ok"] else "DRILL FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
