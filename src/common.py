"""Shared utilities for the overnight English LM pipeline.

Everything here is deliberately small, inspectable and non-destructive:
artifacts are versioned, JSON is written atomically, and progress is flushed
to disk as the job runs.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import platform
import shutil
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "overnight.json"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso() -> str:
    return utc_now().isoformat(timespec="seconds")


def run_id() -> str:
    return utc_now().strftime("%Y%m%dT%H%M%SZ")


def local_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_config(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else Path(
        os.environ.get("PERSONAL_AI_CONFIG", DEFAULT_CONFIG_PATH)
    )
    with config_path.open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    config["_config_path"] = str(config_path.resolve())
    config["_project_root"] = str(PROJECT_ROOT)
    return config


def data_root(config: dict[str, Any]) -> Path:
    override = os.environ.get("PERSONAL_AI_DATA_ROOT")
    return Path(override or config["data_root"]).resolve()


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def atomic_write_json(path: Path, payload: Any) -> None:
    ensure_parent(path)
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def atomic_write_text(path: Path, text: str) -> None:
    ensure_parent(path)
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def append_jsonl(path: Path, payload: Any) -> None:
    ensure_parent(path)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        handle.flush()


def read_jsonl(path: Path, limit: int | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
            if limit is not None and len(rows) >= limit:
                break
    return rows


def sha256_file(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def short_hash(value: str, length: int = 12) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def human_bytes(value: float | int) -> str:
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(size) < 1024.0 or unit == "TiB":
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} TiB"


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {seconds:02d}s"
    if minutes:
        return f"{minutes}m {seconds:02d}s"
    return f"{seconds}s"


def free_gb(path: Path) -> float:
    check = path
    while not check.exists() and check != check.parent:
        check = check.parent
    usage = shutil.disk_usage(check)
    return usage.free / (1024 ** 3)


def now_monotonic() -> float:
    return time.monotonic()


def setup_logger(name: str, log_path: Path, console: bool = True) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if logger.handlers:
        return logger
    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    ensure_parent(log_path)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)
    logger.addHandler(file_handler)
    if console:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        stream_handler.setLevel(logging.INFO)
        logger.addHandler(stream_handler)
    return logger


def environment_summary() -> dict[str, Any]:
    summary: dict[str, Any] = {
        "timestamp": utc_iso(),
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cwd": os.getcwd(),
        "pid": os.getpid(),
    }
    try:
        import psutil

        memory = psutil.virtual_memory()
        summary.update(
            {
                "cpu_count_logical": psutil.cpu_count(logical=True),
                "cpu_count_physical": psutil.cpu_count(logical=False),
                "ram_total_bytes": memory.total,
                "ram_available_bytes": memory.available,
            }
        )
    except Exception as exc:  # pragma: no cover - diagnostics only
        summary["psutil_error"] = repr(exc)
    return summary


def _windows_power_status() -> dict[str, Any]:
    status: dict[str, Any] = {}
    if os.name != "nt":
        return status
    try:
        import psutil

        battery = psutil.sensors_battery()
        if battery is not None:
            status["battery_percent"] = round(battery.percent, 1)
            status["power_plugged"] = bool(battery.power_plugged)
    except Exception as exc:  # pragma: no cover
        status["battery_error"] = repr(exc)
    return status


class PowerGuard:
    """Ask Windows not to idle-sleep or hibernate while the job is active.

    This does not change permanent power settings and does not override a
    physical lid close. The laptop should stay open and plugged in.
    """

    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001

    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self.active = False

    def __enter__(self) -> "PowerGuard":
        status = _windows_power_status()
        self.logger.info("Power status at start: %s", status or "unavailable")
        if os.name == "nt":
            try:
                result = ctypes.windll.kernel32.SetThreadExecutionState(
                    self.ES_CONTINUOUS | self.ES_SYSTEM_REQUIRED
                )
                if result:
                    self.active = True
                    self.logger.info(
                        "Idle sleep/hibernate suppression is active for this process."
                    )
                else:
                    self.logger.warning(
                        "SetThreadExecutionState failed; system sleep is still possible."
                    )
            except Exception as exc:  # pragma: no cover
                self.logger.warning("Could not suppress idle sleep: %r", exc)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.active and os.name == "nt":
            try:
                ctypes.windll.kernel32.SetThreadExecutionState(self.ES_CONTINUOUS)
                self.logger.info("Idle sleep/hibernate suppression released.")
            except Exception as exc:  # pragma: no cover
                self.logger.warning("Could not release sleep suppression: %r", exc)
        self.active = False


class ResourceMonitor(threading.Thread):
    """Record CPU/RAM/disk samples without ever writing unbounded history."""

    def __init__(
        self,
        log_path: Path,
        min_free_gb: float,
        max_ram_percent: float,
        interval_seconds: float = 20.0,
    ):
        super().__init__(name="resource-monitor", daemon=True)
        self.log_path = log_path
        self.min_free_gb = float(min_free_gb)
        self.max_ram_percent = float(max_ram_percent)
        self.interval = max(5.0, float(interval_seconds))
        self.stop_event = threading.Event()
        self.low_disk = False
        self.high_memory = False
        self.samples = 0
        self.peak_cpu = 0.0
        self.peak_ram = 0.0
        self.min_free = float("inf")

    def _sample(self) -> dict[str, Any] | None:
        try:
            import psutil
        except Exception:
            return None
        usage = psutil.disk_usage(str(self.log_path.anchor or "C:\\"))
        memory = psutil.virtual_memory()
        battery = None
        try:
            battery = psutil.sensors_battery()
        except Exception:
            battery = None
        sample = {
            "timestamp": utc_iso(),
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_percent": round(memory.percent, 1),
            "ram_available_bytes": memory.available,
            "disk_free_gb": round(usage.free / (1024 ** 3), 3),
        }
        if battery is not None:
            sample["battery_percent"] = round(battery.percent, 1)
            sample["power_plugged"] = bool(battery.power_plugged)
        self.peak_cpu = max(self.peak_cpu, float(sample["cpu_percent"]))
        self.peak_ram = max(self.peak_ram, float(sample["ram_percent"]))
        self.min_free = min(self.min_free, float(sample["disk_free_gb"]))
        if sample["disk_free_gb"] < self.min_free_gb:
            self.low_disk = True
        if sample["ram_percent"] > self.max_ram_percent:
            self.high_memory = True
        return sample

    def run(self) -> None:
        try:
            import psutil

            psutil.cpu_percent(interval=None)
        except Exception:
            pass
        while not self.stop_event.is_set():
            sample = self._sample()
            if sample is not None:
                append_jsonl(self.log_path, sample)
                self.samples += 1
            self.stop_event.wait(self.interval)

    def stop(self) -> None:
        self.stop_event.set()

    def summary(self) -> dict[str, Any]:
        return {
            "samples": self.samples,
            "peak_cpu_percent": round(self.peak_cpu, 1),
            "peak_ram_percent": round(self.peak_ram, 1),
            "min_free_gb": round(self.min_free, 3)
            if self.min_free != float("inf")
            else None,
            "low_disk_flag": self.low_disk,
            "high_memory_flag": self.high_memory,
        }


def prune_old_version_dirs(base: Path, keep: int) -> list[str]:
    """Keep the newest ``keep`` timestamp-looking version directories."""
    if keep < 1 or not base.exists():
        return []
    versions = sorted(
        (path for path in base.iterdir() if path.is_dir() and path.name[:1].isdigit()),
        key=lambda path: path.name,
        reverse=True,
    )
    removed: list[str] = []
    for path in versions[keep:]:
        try:
            shutil.rmtree(path)
            removed.append(path.name)
        except OSError:
            pass
    return removed


def latest_pointer(base: Path) -> Path:
    return base / "LATEST.json"


def write_latest(base: Path, payload: dict[str, Any]) -> None:
    atomic_write_json(latest_pointer(base), payload)


def read_latest(base: Path) -> dict[str, Any] | None:
    return read_json(latest_pointer(base))


def iter_file_lines(path: Path, encoding: str = "utf-8") -> Iterable[str]:
    with path.open("r", encoding=encoding, errors="replace") as handle:
        for line in handle:
            yield line.rstrip("\n")
