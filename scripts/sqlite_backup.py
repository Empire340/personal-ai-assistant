#!/usr/bin/env python3
"""Create and restore integrity-checked snapshots of the app's SQLite files."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _database_files(data_dir: Path) -> list[Path]:
    candidates = [data_dir / "personal_ai.db"]
    candidates.extend(sorted((data_dir / "personal_ai.db.users").glob("*.db")))
    return [path for path in candidates if path.is_file()]


def _integrity_check(path: Path) -> None:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = connection.execute("PRAGMA integrity_check").fetchone()
        if not row or row[0] != "ok":
            raise RuntimeError(f"SQLite integrity check failed for {path.name}")
    finally:
        connection.close()


def _copy_database(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    source_db = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    target_db = sqlite3.connect(str(destination))
    try:
        source_db.backup(target_db)
        result = target_db.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError(f"SQLite integrity check failed for {source.name}")
    finally:
        target_db.close()
        source_db.close()
    os.chmod(destination, 0o600)


def create_backup(data_dir: Path) -> Path:
    data_dir = data_dir.resolve()
    sources = _database_files(data_dir)
    if not sources:
        raise RuntimeError(f"No SQLite databases found under {data_dir}")
    backup_root = data_dir / "backups"
    backup_root.mkdir(parents=True, exist_ok=True)
    os.chmod(backup_root, 0o700)
    destination = backup_root / _stamp()
    if destination.exists():
        destination = backup_root / f"{_stamp()}-{os.getpid()}"
    destination.mkdir(mode=0o700)

    entries = []
    for source in sources:
        relative = source.relative_to(data_dir)
        target = destination / "databases" / relative
        _copy_database(source, target)
        entries.append(relative.as_posix())

    manifest = {"format": 1, "created_at": datetime.now(timezone.utc).isoformat(),
                "databases": entries}
    manifest_path = destination / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.chmod(manifest_path, 0o600)
    return destination


def _checked_snapshot(data_dir: Path, snapshot: Path) -> tuple[Path, list[Path]]:
    data_dir = data_dir.resolve()
    backup_root = (data_dir / "backups").resolve()
    snapshot = snapshot.resolve()
    if snapshot == backup_root or backup_root not in snapshot.parents:
        raise RuntimeError("Restore snapshot must be inside the data/backups directory")
    manifest_path = snapshot / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") != 1 or not isinstance(manifest.get("databases"), list):
        raise RuntimeError("Unsupported or invalid backup manifest")

    relatives = []
    for item in manifest["databases"]:
        if not isinstance(item, str):
            raise RuntimeError("Invalid database path in backup manifest")
        relative = Path(item)
        allowed = (relative.as_posix() == "personal_ai.db"
                   or (len(relative.parts) == 2
                       and relative.parts[0] == "personal_ai.db.users"
                       and re.fullmatch(r"[0-9a-f]{64}\.db", relative.parts[1])))
        if not allowed or relative.is_absolute() or ".." in relative.parts:
            raise RuntimeError("Backup contains an unexpected database path")
        source = snapshot / "databases" / relative
        if not source.is_file():
            raise RuntimeError(f"Backup database is missing: {relative.as_posix()}")
        _integrity_check(source)
        relatives.append(relative)
    if not relatives:
        raise RuntimeError("Backup contains no databases")
    return snapshot, relatives


def restore_backup(data_dir: Path, snapshot: Path) -> Path:
    data_dir = data_dir.resolve()
    snapshot, relatives = _checked_snapshot(data_dir, snapshot)
    # Keep a complete recovery point before replacing any database files.
    safety_snapshot = create_backup(data_dir) if _database_files(data_dir) else None
    target_set = {relative.as_posix() for relative in relatives}

    for relative in relatives:
        source = snapshot / "databases" / relative
        target = data_dir / relative
        temporary = target.with_name(f".{target.name}.restore-{os.getpid()}")
        _copy_database(source, temporary)
        os.replace(temporary, target)

    # Remove user database files created after the selected snapshot so the
    # restored set matches its manifest. The pre-restore snapshot preserves them.
    users_dir = data_dir / "personal_ai.db.users"
    shared_db = data_dir / "personal_ai.db"
    if shared_db.exists() and "personal_ai.db" not in target_set:
        shared_db.unlink()
    if users_dir.exists():
        for path in users_dir.glob("*.db"):
            relative_name = path.relative_to(data_dir).as_posix()
            if relative_name not in target_set:
                path.unlink()

    return safety_snapshot or snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("/app/data"))
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("create", help="create an integrity-checked snapshot")
    restore = subparsers.add_parser("restore", help="replace data from a snapshot")
    restore.add_argument("snapshot", type=Path)
    restore.add_argument("--confirm-replace", action="store_true",
                         help="required because restore replaces the database set")
    args = parser.parse_args()

    try:
        if args.command == "create":
            result = create_backup(args.data_dir)
            print(result)
            return 0
        if not args.confirm_replace:
            parser.error("restore requires --confirm-replace")
        result = restore_backup(args.data_dir, args.snapshot)
        print(f"Restore complete. Pre-restore safety backup: {result}")
        return 0
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
        print(f"Backup operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
