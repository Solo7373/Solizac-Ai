"""Command-line wrapper for Solizac's SQLite backup helpers.

Examples:

    python scripts/backup_db.py
    python scripts/backup_db.py --out-dir D:\\backups --keep 14
    python scripts/backup_db.py --verify D:\\backups\\solizac-backup-....db
    python scripts/backup_db.py --restore D:\\backups\\solizac-backup-....db

Stop the app before ``--restore``. The current database is snapshotted to
``<name>.before-restore`` first.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running the script directly from the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prototype import backup, config  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Back up, verify or restore Solizac SQLite data.")
    parser.add_argument(
        "--db",
        default=str(config.DB_PATH),
        help=f"SQLite database path (default: {config.DB_PATH})",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="Backup directory (default: <db folder>/backups)",
    )
    parser.add_argument(
        "--keep",
        type=int,
        default=7,
        help="Number of snapshots to keep (default: 7)",
    )
    parser.add_argument("--verify", metavar="BACKUP", help="Verify an existing backup")
    parser.add_argument("--restore", metavar="BACKUP", help="Restore an existing backup")
    args = parser.parse_args()

    try:
        if args.verify:
            backup.verify_backup(args.verify)
            print(f"OK: {args.verify}")
            return 0
        if args.restore:
            safety = backup.restore_backup(args.restore, args.db)
            print(f"Restored {args.db}")
            print(f"Previous database saved as {safety}")
            return 0
        target = backup.create_backup(args.db, args.out_dir, args.keep)
        size_mb = target.stat().st_size / (1024 * 1024)
        print(f"Backup written: {target} ({size_mb:.2f} MB)")
        return 0
    except backup.BackupError as exc:
        print(f"Backup error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
