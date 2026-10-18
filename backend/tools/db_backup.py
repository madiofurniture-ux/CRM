"""Back up and restore the CRM's MongoDB database as one compressed, checksummed file.

    python tools/db_backup.py backup  OUT.tar.gz
    python tools/db_backup.py verify  OUT.tar.gz
    python tools/db_backup.py restore OUT.tar.gz --into-db NAME [--replace] [--confirm-db NAME]

`backup` reads MONGO_URL and DB_NAME (the same variables the server uses) and writes every
collection as newline-delimited extended JSON (ObjectIds, dates and nested documents survive
exactly) plus a manifest of counts, SHA-256 checksums and index definitions. Nothing is written
to the database. `verify` re-reads the file and checks every checksum and count. `restore` loads
a backup into the database you NAME: it will not touch a database that already holds data
unless you say --replace, and if that database is the one in DB_NAME (production) you must also
repeat its name with --confirm-db.

Where the backup file lives is a decision about customer data. It holds every record in the
company, so keep it OUT of this repository and never let it leave a machine unencrypted (the
nightly workflow encrypts it before it is copied anywhere); see docs/BACKUP_RESTORE.md. Uploaded files are not in MongoDB: they are in SharePoint.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from bson import json_util

FORMAT = "madio-crm-backup/1"
BATCH = 500


class BackupError(RuntimeError):
    pass


def _collections(db) -> list:
    return sorted(n for n in db.list_collection_names() if not n.startswith("system."))


def _dump_collection(coll) -> tuple[bytes, int]:
    out, n = io.BytesIO(), 0
    for doc in coll.find({}):
        out.write(json_util.dumps(doc, sort_keys=True).encode("utf-8"))
        out.write(b"\n")
        n += 1
    return out.getvalue(), n


def _index_specs(coll) -> list:
    specs = []
    for name, info in coll.index_information().items():
        if name == "_id_":
            continue
        spec = {"name": name, "key": [[k, d] for k, d in info.get("key", [])]}
        for opt in ("unique", "sparse", "partialFilterExpression", "expireAfterSeconds"):
            if opt in info:
                spec[opt] = info[opt]
        specs.append(spec)
    return specs


def _add(tar: tarfile.TarFile, name: str, data: bytes, mtime: float) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = len(data), int(mtime), 0o600
    tar.addfile(info, io.BytesIO(data))


def backup(db, out_path, *, now: Optional[datetime] = None) -> dict:
    """Write every collection of `db` to `out_path` (.tar.gz). Returns the manifest."""
    now = now or datetime.now(timezone.utc)
    manifest = {"format": FORMAT, "created_at": now.isoformat(), "source_db": db.name, "collections": {}}
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".partial")
    with tarfile.open(tmp, "w:gz") as tar:
        for name in _collections(db):
            data, count = _dump_collection(db[name])
            manifest["collections"][name] = {"count": count, "sha256": hashlib.sha256(data).hexdigest(),
                                             "indexes": _index_specs(db[name])}
            _add(tar, f"data/{name}.jsonl", data, now.timestamp())
        _add(tar, "manifest.json", json.dumps(manifest, indent=1, sort_keys=True).encode("utf-8"), now.timestamp())
    os.chmod(tmp, 0o600)
    tmp.replace(out_path)                       # a half-written file never has the final name
    return manifest


def _read(path) -> tuple[dict, dict]:
    """(manifest, {collection: bytes}) after checking every checksum and count."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            members = {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}
    except (tarfile.TarError, OSError, EOFError) as e:
        raise BackupError(f"Not a readable backup file: {e}")
    if "manifest.json" not in members:
        raise BackupError("Not a backup: manifest.json is missing")
    manifest = json.loads(members["manifest.json"])
    if manifest.get("format") != FORMAT:
        raise BackupError(f"Unknown backup format {manifest.get('format')!r}")
    data = {}
    for name, meta in manifest["collections"].items():
        blob = members.get(f"data/{name}.jsonl")
        if blob is None:
            raise BackupError(f"Collection {name} is listed in the manifest but missing from the file")
        if hashlib.sha256(blob).hexdigest() != meta["sha256"]:
            raise BackupError(f"Collection {name} does not match its checksum: the file is damaged or was changed")
        if sum(1 for line in blob.splitlines() if line.strip()) != meta["count"]:
            raise BackupError(f"Collection {name} has the wrong number of records")
        data[name] = blob
    extra = {n for n in members if n.startswith("data/")} - {f"data/{c}.jsonl" for c in manifest["collections"]}
    if extra:
        raise BackupError(f"Unexpected files in the backup: {sorted(extra)}")
    return manifest, data


def verify(path) -> dict:
    """Check a backup file end to end; returns its manifest or raises BackupError."""
    return _read(path)[0]


def restore(path, target_db, *, replace: bool = False) -> dict:
    """Load a backup into `target_db`. Refuses a database that already has data unless
    `replace` (which drops its collections first). Returns {collection: records restored}."""
    manifest, data = _read(path)
    existing = {n: target_db[n].estimated_document_count() for n in _collections(target_db)}
    occupied = {n: c for n, c in existing.items() if c}
    if occupied and not replace:
        raise BackupError(f"{target_db.name} already holds data ({', '.join(sorted(occupied))}). "
                          "Restore into an empty database, or pass --replace to drop it first.")
    if replace:
        for n in existing:
            target_db.drop_collection(n)
    restored = {}
    for name, blob in data.items():
        coll = target_db[name]
        batch = []
        for line in blob.splitlines():
            if not line.strip():
                continue
            batch.append(json_util.loads(line.decode("utf-8")))
            if len(batch) >= BATCH:
                coll.insert_many(batch)
                batch = []
        if batch:
            coll.insert_many(batch)
        for spec in manifest["collections"][name]["indexes"]:
            opts = {k: v for k, v in spec.items() if k not in ("name", "key")}
            coll.create_index([(k, d) for k, d in spec["key"]], name=spec["name"], **opts)
        restored[name] = coll.count_documents({})
        if restored[name] != manifest["collections"][name]["count"]:
            raise BackupError(f"{name}: restored {restored[name]} of {manifest['collections'][name]['count']} records")
    return restored


def _client():
    url = os.environ.get("MONGO_URL", "").strip()
    if not url:
        raise SystemExit("MONGO_URL is not set")
    from pymongo import MongoClient
    return MongoClient(url, serverSelectionTimeoutMS=15000)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("out")
    v = sub.add_parser("verify")
    v.add_argument("file")
    r = sub.add_parser("restore")
    r.add_argument("file")
    r.add_argument("--into-db", required=True, help="the database to load into (it is named, never assumed)")
    r.add_argument("--replace", action="store_true", help="drop the target's collections first")
    r.add_argument("--confirm-db", default="", help="repeat the target's name when it is the production DB_NAME")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "backup":
            name = os.environ.get("DB_NAME", "").strip()
            if not name:
                raise SystemExit("DB_NAME is not set")
            started = time.time()
            m = backup(_client()[name], args.out)
            total = sum(c["count"] for c in m["collections"].values())
            print(f"Backed up {total} records in {len(m['collections'])} collections from {name} "
                  f"to {args.out} in {time.time() - started:.1f}s. Now run: verify {args.out}")
        elif args.cmd == "verify":
            m = verify(args.file)
            print(f"OK: {sum(c['count'] for c in m['collections'].values())} records in {len(m['collections'])} "
                  f"collections, taken {m['created_at']} from {m['source_db']}")
        else:
            production = os.environ.get("DB_NAME", "").strip()
            if args.into_db == production and (not args.replace or args.confirm_db != production):
                raise SystemExit(f"{args.into_db} is the production database. To overwrite it, pass --replace "
                                 f"--confirm-db {production}. Prefer restoring into a new database and checking it first.")
            report = restore(args.file, _client()[args.into_db], replace=args.replace)
            print(f"Restored {sum(report.values())} records in {len(report)} collections into {args.into_db}")
    except BackupError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
