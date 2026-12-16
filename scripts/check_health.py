"""Check Solizac's public /api/health endpoint from a monitor or shell.

Examples:

    python scripts/check_health.py https://solizac.onrender.com
    python scripts/check_health.py https://solizac.onrender.com --require-email
    python scripts/check_health.py https://solizac.onrender.com --require-teacher --timeout 60
    python scripts/check_health.py https://solizac.onrender.com --json

Exit codes: 0 healthy, 1 degraded/unhealthy, 2 request or response error.
The endpoint is public and needs no credentials; this script never sends or
prints secret values. ``/api/health`` deliberately returns HTTP 200 while
degraded, so monitors must inspect the JSON body rather than only the status.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_TIMEOUT = 20.0
MAX_RESPONSE_BYTES = 200_000


def health_url(base_url: str) -> str:
    """Return a validated ``/api/health`` URL from a base URL or full path."""
    base = (base_url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL must start with http:// or https://")
    if base.endswith("/api/health"):
        return base
    return base + "/api/health"


def evaluate_payload(
    payload: Any,
    *,
    require_email: bool = False,
    require_teacher: bool = False,
) -> tuple[bool, str]:
    """Return ``(healthy, detail)`` for a parsed public health payload."""
    if not isinstance(payload, dict):
        return False, "health response is not a JSON object"

    status = payload.get("status")
    teacher = payload.get("teacher") if isinstance(payload.get("teacher"), dict) else {}
    auth = payload.get("auth") if isinstance(payload.get("auth"), dict) else {}

    if status != "ok":
        details = [f"status={status!r}"]
        if teacher.get("status") is not None:
            details.append(f"teacher={teacher.get('status')}")
        if "online" in teacher:
            details.append(f"online={teacher.get('online')}")
        if teacher.get("fallback"):
            details.append("fallback=true")
        return False, "service unhealthy: " + ", ".join(details)

    if require_teacher and not (teacher.get("cloud") and teacher.get("online")):
        return (
            False,
            "hosted teacher is not serving (teacher.cloud/online is false)",
        )

    if require_email and not auth.get("email_code"):
        return False, "email sign-in is not configured (auth.email_code is false)"

    teacher_label = teacher.get("status") or teacher.get("kind") or "unknown"
    email_state = "configured" if auth.get("email_code") else "disabled"
    demo_state = "; demo_access=enabled" if auth.get("demo_access") else ""
    return (
        True,
        f"healthy; teacher={teacher_label}; email_signin={email_state}{demo_state}",
    )


def fetch_health(url: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
    """Fetch and parse the health JSON without sending credentials."""
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "SolizacHealthCheck/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        status = getattr(response, "status", response.getcode())
        if status != 200:
            raise ValueError(f"health endpoint returned HTTP {status}")
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("health response is unexpectedly large")
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("health response is not a JSON object")
    return payload


def build_result(
    url: str,
    payload: Any,
    healthy: bool,
    detail: str,
) -> dict[str, Any]:
    source = payload if isinstance(payload, dict) else {}
    teacher = source.get("teacher") if isinstance(source.get("teacher"), dict) else {}
    auth = source.get("auth") if isinstance(source.get("auth"), dict) else {}
    return {
        "ok": healthy,
        "url": url,
        "detail": detail,
        "status": source.get("status"),
        "teacher": {
            key: teacher.get(key)
            for key in ("status", "online", "cloud", "fallback", "multi_model")
            if key in teacher
        },
        "auth": {
            key: auth.get(key)
            for key in ("email_code", "google", "demo_access")
            if key in auth
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check the public Solizac /api/health endpoint."
    )
    parser.add_argument("url", help="Base URL or full /api/health URL")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Request timeout in seconds (default: {DEFAULT_TIMEOUT:g})",
    )
    parser.add_argument(
        "--require-email",
        action="store_true",
        help="Fail unless email sign-in is configured.",
    )
    parser.add_argument(
        "--require-teacher",
        action="store_true",
        help="Fail unless the hosted teacher is online (demo mode fails).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON instead of one text line.",
    )
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        print("Config error: --timeout must be positive", file=sys.stderr)
        return 2

    try:
        url = health_url(args.url)
    except ValueError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    try:
        payload = fetch_health(url, timeout=args.timeout)
    except urllib.error.HTTPError as exc:
        print(f"FAIL: {url} returned HTTP {exc.code}", file=sys.stderr)
        return 2
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        print(f"FAIL: could not reach {url}: {reason}", file=sys.stderr)
        return 2
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL: invalid health response from {url}: {exc}", file=sys.stderr)
        return 2

    healthy, detail = evaluate_payload(
        payload,
        require_email=args.require_email,
        require_teacher=args.require_teacher,
    )
    if args.json:
        print(json.dumps(build_result(url, payload, healthy, detail), indent=2))
    else:
        prefix = "OK" if healthy else "FAIL"
        print(f"{prefix}: {detail}")
    return 0 if healthy else 1


if __name__ == "__main__":
    raise SystemExit(main())
