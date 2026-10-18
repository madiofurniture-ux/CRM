"""Keep the nightly encrypted database backup off-site, in the company's own SharePoint, and prune old copies.

    python tools/backup_offsite.py upload FILE            # FILE is the encrypted backup (….tar.gz.enc)
    python tools/backup_offsite.py prune [--keep-daily 14] [--keep-monthly 12]

Uses the same Microsoft Graph app registration as file storage (storage.py; SHAREPOINT_TENANT_ID, SHAREPOINT_CLIENT_ID,
SHAREPOINT_CLIENT_SECRET, SHAREPOINT_SITE_URL, SHAREPOINT_LIBRARY). The folder is BACKUP_SHAREPOINT_FOLDER (default
"CRM Backups"), kept apart from the CRM's uploaded files, and inside it <BACKUP_TENANT>/db/ (default "madio").

Only encrypted files are accepted (name ending .enc): a plain backup holds every customer, price and salary record and
must never leave the runner unencrypted. Costs nothing beyond the Microsoft 365 plan the company already has.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

NAME_RE = re.compile(r"^madio-crm-(\d{4}-\d{2}-\d{2})(?:T\d{4})?\.tar\.gz\.enc$")


def _configure() -> tuple[str, str]:
    """Point storage.py's SharePoint settings at the backup folder and return (tenant, subfolder)."""
    os.environ["SHAREPOINT_FOLDER"] = os.environ.get("BACKUP_SHAREPOINT_FOLDER", "").strip() or "CRM Backups"
    tenant = os.environ.get("BACKUP_TENANT", "").strip() or "madio"
    return tenant, f"{tenant}/db"


def plan_retention(names: list[str], today: date, keep_daily: int = 14, keep_monthly: int = 12) -> list[str]:
    """The backup files to delete. Kept: the newest `keep_daily` days, and the newest file of each of the last
    `keep_monthly` months. Files whose names this tool did not write are never touched."""
    dated = sorted(((datetime.strptime(m.group(1), "%Y-%m-%d").date(), n) for n in names if (m := NAME_RE.match(n))),
                   reverse=True)
    keep = {n for _, n in dated[:max(keep_daily, 0)]}
    months_seen: list[tuple[int, int]] = []
    for d, n in dated:
        ym = (d.year, d.month)
        if ym in months_seen:
            continue
        if (today.year - d.year) * 12 + (today.month - d.month) < keep_monthly:
            months_seen.append(ym)
            keep.add(n)                                   # newest file of that month
    return [n for _, n in dated if n not in keep]


def upload(path: str) -> str:
    import storage
    p = Path(path)
    if not p.name.endswith(".enc"):
        raise SystemExit("Refusing to upload an unencrypted file: encrypt it first (name must end in .enc).")
    if not NAME_RE.match(p.name):
        raise SystemExit(f"Unexpected backup file name {p.name!r} (expected madio-crm-YYYY-MM-DD[THHMM].tar.gz.enc).")
    missing = storage.sharepoint_missing()
    if missing:
        raise SystemExit(f"SharePoint is not configured: {', '.join(missing)} missing.")
    tenant, _ = _configure()
    ref = storage.sharepoint_save(tenant, "db", p.name, p.read_bytes())
    return ref


def prune(keep_daily: int, keep_monthly: int, today: date | None = None) -> list[str]:
    import storage
    _, sub = _configure()
    files = storage.sharepoint_list_folder(sub)
    doomed = set(plan_retention([f["name"] for f in files], today or date.today(), keep_daily, keep_monthly))
    for f in files:
        if f["name"] in doomed:
            storage.sharepoint_delete(f["ref"])
    return sorted(doomed)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("upload")
    u.add_argument("file")
    pr = sub.add_parser("prune")
    pr.add_argument("--keep-daily", type=int, default=14)
    pr.add_argument("--keep-monthly", type=int, default=12)
    args = ap.parse_args(argv)
    if args.cmd == "upload":
        upload(args.file)
        print(f"Uploaded {Path(args.file).name} to SharePoint.")
    else:
        gone = prune(args.keep_daily, args.keep_monthly)
        print(f"Pruned {len(gone)} old backup(s)" + (f": {', '.join(gone)}" if gone else "."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
