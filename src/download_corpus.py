"""Resumable, hash-verified download of the public English corpus."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import (
    atomic_write_json,
    data_root,
    ensure_parent,
    free_gb,
    human_bytes,
    load_config,
    read_json,
    setup_logger,
    sha256_file,
    utc_iso,
)

USER_AGENT = "personal-ai-overnight/1.0 (public English LM dataset fetch)"


def _download_one(
    item: dict,
    destination: Path,
    logger,
    deadline: float,
    min_free_gb: float,
) -> dict:
    expected_size = int(item.get("size") or 0)
    expected_sha = item.get("sha256", "").lower()
    part = destination.with_name(destination.name + ".part")

    if destination.exists():
        if expected_size and destination.stat().st_size != expected_size:
            quarantine = destination.with_name(
                destination.name + f".wrong-size-{int(time.time())}"
            )
            logger.warning(
                "Existing file has wrong size (%s != %s); moving to %s",
                destination.stat().st_size,
                expected_size,
                quarantine.name,
            )
            os.replace(destination, quarantine)
        else:
            logger.info("Verifying existing %s", destination.name)
            actual = sha256_file(destination)
            if not expected_sha or actual == expected_sha:
                logger.info("Using verified existing file %s", destination.name)
                return {
                    "name": item["name"],
                    "path": str(destination),
                    "bytes": destination.stat().st_size,
                    "sha256": actual,
                    "reused": True,
                }
            quarantine = destination.with_name(
                destination.name + f".bad-hash-{int(time.time())}"
            )
            logger.warning(
                "Existing file hash mismatch (%s); moving to quarantine as %s",
                actual,
                quarantine.name,
            )
            os.replace(destination, quarantine)

    if free_gb(destination.parent) < min_free_gb:
        raise RuntimeError(
            f"Refusing download: only {free_gb(destination.parent):.2f} GiB free"
        )

    ensure_parent(destination)
    start_offset = part.stat().st_size if part.exists() else 0
    if expected_size and start_offset > expected_size:
        logger.warning("Partial file is larger than expected; restarting it")
        part.unlink()
        start_offset = 0

    for attempt in range(1, 7):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Corpus download exceeded its time budget")
        if expected_size and start_offset == expected_size:
            break
        request = urllib.request.Request(
            item["url"],
            headers={
                "User-Agent": USER_AGENT,
                "Range": f"bytes={start_offset}-" if start_offset else "bytes=0-",
            },
        )
        logger.info(
            "Downloading %s (attempt %d/6, offset %s) -> %s",
            item["name"],
            attempt,
            human_bytes(start_offset),
            destination.name,
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                status = getattr(response, "status", 200)
                if start_offset and status != 206:
                    logger.warning(
                        "Server ignored resume (HTTP %s); restarting from zero", status
                    )
                    start_offset = 0
                    mode = "wb"
                else:
                    mode = "ab" if start_offset else "wb"
                total = None
                content_range = response.headers.get("Content-Range")
                if content_range and "/" in content_range:
                    try:
                        total = int(content_range.rsplit("/", 1)[1])
                    except ValueError:
                        total = None
                if total is None:
                    length = response.headers.get("Content-Length")
                    if length:
                        total = start_offset + int(length)
                downloaded_this_attempt = 0
                last_log = time.monotonic()
                last_flush = time.monotonic()
                with part.open(mode) as handle:
                    while True:
                        if time.monotonic() > deadline:
                            handle.flush()
                            os.fsync(handle.fileno())
                            raise TimeoutError(
                                "Corpus download exceeded its time budget"
                            )
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        downloaded_this_attempt += len(chunk)
                        start_offset += len(chunk)
                        now = time.monotonic()
                        if now - last_flush > 15:
                            handle.flush()
                            os.fsync(handle.fileno())
                            last_flush = now
                        if now - last_log > 20:
                            total_text = (
                                human_bytes(total)
                                if total
                                else human_bytes(start_offset)
                            )
                            logger.info(
                                "  %s / %s downloaded",
                                human_bytes(start_offset),
                                total_text,
                            )
                            last_log = now
                    handle.flush()
                    os.fsync(handle.fileno())
            if expected_size and part.stat().st_size != expected_size:
                raise IOError(
                    f"Download ended at {part.stat().st_size} bytes; "
                    f"expected {expected_size}"
                )
            break
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.warning("Download attempt %d failed: %r", attempt, exc)
            if attempt == 6:
                raise
            if isinstance(exc, TimeoutError) and time.monotonic() >= deadline:
                raise
            time.sleep(min(20, 2 ** attempt))

    if not part.exists():
        raise RuntimeError(f"Download produced no file for {item['name']}")
    logger.info("Hashing downloaded file (%s)", human_bytes(part.stat().st_size))
    actual_sha = sha256_file(part)
    if expected_sha and actual_sha != expected_sha:
        quarantine = part.with_name(part.name + f".bad-hash-{int(time.time())}")
        os.replace(part, quarantine)
        raise RuntimeError(
            f"Hash mismatch for {item['name']}: got {actual_sha}; "
            f"quarantined as {quarantine.name}"
        )
    os.replace(part, destination)
    logger.info("Downloaded and verified %s", destination.name)
    return {
        "name": item["name"],
        "path": str(destination),
        "bytes": destination.stat().st_size,
        "sha256": actual_sha,
        "reused": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--timeout-minutes", type=float, default=None)
    args = parser.parse_args(argv)

    config = load_config(args.config)
    root = data_root(config)
    raw = root / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    log_path = raw / "download.log"
    logger = setup_logger("download", log_path)
    minutes = float(
        args.timeout_minutes or config["corpus"].get("download_timeout_minutes", 30)
    )
    deadline = time.monotonic() + minutes * 60
    logger.info("Corpus download starting; budget %.1f minutes", minutes)
    logger.info("Free space before download: %.2f GiB", free_gb(raw))

    entries = []
    for group in ("train", "validation"):
        for item in config["corpus"][group]:
            destination = raw / Path(item["name"]).name
            record = _download_one(
                item,
                destination,
                logger,
                deadline,
                float(config["safety"]["min_free_gb"]),
            )
            record["split"] = group
            entries.append(record)

    manifest = {
        "status": "complete",
        "finished_at": utc_iso(),
        "corpus": config["corpus"]["name"],
        "language": "en",
        "files": entries,
        "total_bytes": sum(entry["bytes"] for entry in entries),
    }
    atomic_write_json(raw / "manifest.json", manifest)
    logger.info(
        "Corpus ready: %s across %d file(s)",
        human_bytes(manifest["total_bytes"]),
        len(entries),
    )
    print(json.dumps({"status": "complete", "files": len(entries)}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        import traceback

        traceback.print_exc()
        raise SystemExit(1)
