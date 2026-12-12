"""Consistent SQLite backups, verification and restore.

The app keeps accounts and chat data in one SQLite file. Copying that file while
the server is writing can produce a torn copy, so backups use SQLite's online
backup API, which takes a consistent snapshot. Every backup is verified before
it is kept, old copies are pruned, and a restore first snapshots the current
file so a mistaken restore can itself be undone.

The same functions back both the CLI (``scripts/backup_db.py``) and the daily
in-process job enabled with ``SOLIZAC_BACKUP_ENABLED=1``.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

logger = logging.getLogger("solizac.backup")


class BackupError(RuntimeError):
    """Raised when a backup is missing, corrupt or cannot be restored."""


def _snapshot(source: Path, target: Path) -> None:
    # Match the app's busy timeout so a short write does not fail a snapshot.
    with closing(sqlite3.connect(source, timeout=30)) as src, closing(
        sqlite3.connect(target, timeout=30)
    ) as dst:
        src.backup(dst)


def _unique_target(out_dir: Path, stem: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = out_dir / f"{stem}-{stamp}.db"
    counter = 1
    while candidate.exists():
        candidate = out_dir / f"{stem}-{stamp}-{counter}.db"
        counter += 1
    return candidate


def verify_backup(path: str | Path) -> None:
    """Raise BackupError unless the file is a readable, consistent SQLite DB."""
    backup = Path(path)
    if not backup.is_file() or backup.stat().st_size == 0:
        raise BackupError(f"Backup is missing or empty: {backup}")
    with closing(sqlite3.connect(backup)) as conn:
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.DatabaseError as exc:
            raise BackupError(f"Backup is not a SQLite database: {backup}") from exc
        if not result or result[0] != "ok":
            raise BackupError(f"Backup failed its integrity check: {backup}")
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise BackupError(f"Backup has broken foreign keys: {backup}")


def prune_backups(out_dir: str | Path, stem: str, keep: int) -> list[Path]:
    """Delete older snapshots, keeping the newest ``keep`` files."""
    folder = Path(out_dir)
    files = sorted(
        folder.glob(f"{stem}-*.db"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    removed: list[Path] = []
    for old in files[max(1, keep) :]:
        try:
            old.unlink()
            removed.append(old)
        except OSError:
            logger.warning("Could not remove old backup %s", old)
    return removed


def _clean_stale_temps(folder: Path) -> None:
    """Remove half-written snapshots left by a crash over an hour ago."""
    cutoff = time.time() - 3600
    for temp in folder.glob("*.db.tmp"):
        try:
            if temp.stat().st_mtime < cutoff:
                temp.unlink()
        except OSError:
            logger.warning("Could not remove stale backup temp %s", temp)


def create_backup(
    db_path: str | Path,
    out_dir: str | Path | None = None,
    keep: int = 7,
) -> Path:
    """Take a verified snapshot and prune older copies.

    The snapshot is written to a temporary name and only renamed after it
    verifies, so a crash cannot leave a corrupt file that looks like a usable
    backup. ``keep`` is clamped to at least one so a bad environment value
    cannot delete the backup that was just written.
    """
    database = Path(db_path)
    if not database.is_file():
        raise BackupError(f"Database does not exist: {database}")
    folder = Path(out_dir) if out_dir else database.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    _clean_stale_temps(folder)
    target = _unique_target(folder, f"{database.stem}-backup")
    temp = target.with_name(f"{target.name}.tmp")
    try:
        _snapshot(database, temp)
        verify_backup(temp)
        temp.replace(target)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    prune_backups(folder, f"{database.stem}-backup", keep)
    logger.info("SQLite backup written to %s", target)
    return target


def restore_backup(
    backup_path: str | Path,
    db_path: str | Path,
) -> Path:
    """Replace ``db_path`` with a verified backup.

    The current database is first copied to ``<name>.before-restore`` so the
    operator has one last way back. Stop the app before restoring.
    """
    backup = Path(backup_path)
    verify_backup(backup)
    database = Path(db_path)
    database.parent.mkdir(parents=True, exist_ok=True)
    safety = database.with_name(f"{database.name}.before-restore")
    if database.exists():
        # Start from a clean file so a previous safety copy cannot leave pages
        # behind in the snapshot.
        safety.unlink(missing_ok=True)
        _snapshot(database, safety)
        verify_backup(safety)
    _snapshot(backup, database)
    verify_backup(database)
    logger.info("Restored %s from %s", database, backup)
    return safety


async def backup_loop(
    db_path: str | Path,
    out_dir: str | Path,
    keep: int,
    hours: float,
) -> None:
    """Daily backup job used by the app's lifespan when enabled.

    The first snapshot runs immediately at startup; later snapshots wait
    ``hours``. Filesystem work runs off the event loop so a large database does
    not stall chat requests.
    """
    interval = max(1.0, float(hours)) * 3600
    while True:
        try:
            await asyncio.to_thread(create_backup, db_path, out_dir, keep)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - a failed backup must not kill the app
            logger.exception("Scheduled SQLite backup failed")
        await asyncio.sleep(interval)
