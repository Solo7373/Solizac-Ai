"""Chat provider adapters.

Supported providers: Ollama on 127.0.0.1, the Gemini API, our own Solizac API,
and the deterministic DemoBackend. The provider is chosen in ``config``; if the
selected one is unavailable the app falls back to the demo composer and labels
the fallback in the UI.
"""
from __future__ import annotations

import asyncio
import random
import re
import time
from typing import Any

import httpx

from .. import config

TEACHER_MODEL_FALLBACKS: tuple[str, ...] = config.GEMINI_MODEL_FALLBACKS
TEACHER_MAX_ATTEMPTS = 3
TEACHER_BACKOFF_SECONDS = 2.0
# Interactive chat should never hang for many minutes when the teacher is
# degraded. Retries still happen, but the whole request gives up at this budget
# and the caller falls back to the local composer.
TEACHER_TOTAL_BUDGET_SECONDS = config.GEMINI_TOTAL_BUDGET_SECONDS

# Key health is module-level so it survives the 30-second backend cache: a key
# that just returned 429 must stay parked across requests, not be retried by a
# freshly-created GeminiBackend.
_KEY_COOLDOWNS: dict[str, float] = {}
_KEY_CURSOR = 0
_LAST_SUCCESS_AT: float | None = None
_LAST_ERROR: str | None = None


def _configured_keys() -> list[str]:
    """Return the primary key plus optional failover keys, de-duplicated."""
    keys: list[str] = []
    primary = (getattr(config, "GEMINI_API_KEY", "") or "").strip()
    if primary:
        keys.append(primary)
    for key in getattr(config, "GEMINI_EXTRA_KEYS", ()):
        cleaned = (key or "").strip()
        if cleaned:
            keys.append(cleaned)
    return list(dict.fromkeys(keys))


def reset_gemini_state() -> None:
    """Clear rotation and health state (tests and local provider switches)."""
    global _KEY_CURSOR, _LAST_SUCCESS_AT, _LAST_ERROR
    _KEY_COOLDOWNS.clear()
    _KEY_CURSOR = 0
    _LAST_SUCCESS_AT = None
    _LAST_ERROR = None


class GeminiKeyPool:
    """Rotate API keys and park keys that Google has rejected or throttled.

    Rotation is failover, not extra quota: Gemini quota belongs to the project,
    so two keys from one project still share one limit. A paid tier is the only
    way to guarantee sustained capacity.
    """

    def __init__(self, keys: list[str] | tuple[str, ...]) -> None:
        self.keys = list(
            dict.fromkeys(key.strip() for key in keys if key and key.strip())
        )

    def __bool__(self) -> bool:
        return bool(self.keys)

    def acquire(self) -> str | None:
        global _KEY_CURSOR
        if not self.keys:
            return None
        now = time.monotonic()
        for offset in range(len(self.keys)):
            index = (_KEY_CURSOR + offset) % len(self.keys)
            key = self.keys[index]
            if _KEY_COOLDOWNS.get(key, 0.0) <= now:
                _KEY_CURSOR = (index + 1) % len(self.keys)
                return key
        return None

    def mark_success(self, key: str) -> None:
        global _LAST_SUCCESS_AT, _LAST_ERROR
        _KEY_COOLDOWNS.pop(key, None)
        _LAST_SUCCESS_AT = time.time()
        _LAST_ERROR = None

    def mark_rate_limited(self, key: str, retry_after: float = 60.0) -> None:
        _KEY_COOLDOWNS[key] = time.monotonic() + min(3600.0, max(1.0, retry_after))

    def mark_invalid(self, key: str) -> None:
        # An invalid or disabled key will not heal itself quickly; park it for
        # an hour so other keys can serve, while /api/health exposes the state.
        _KEY_COOLDOWNS[key] = time.monotonic() + 3600.0

    def mark_server_error(self, key: str) -> None:
        # With one key, retry it after a short backoff; with several, move on.
        if len(self.keys) > 1:
            _KEY_COOLDOWNS[key] = time.monotonic() + 10.0

    def available_count(self) -> int:
        now = time.monotonic()
        return sum(1 for key in self.keys if _KEY_COOLDOWNS.get(key, 0.0) <= now)

    def cooling_count(self) -> int:
        return len(self.keys) - self.available_count()

    def snapshot(self) -> dict[str, Any]:
        return {
            "configured": len(self.keys),
            "available": self.available_count(),
            "cooling_down": self.cooling_count(),
        }


def _retry_delay(attempt: int) -> float:
    """Full jitter keeps synchronized retries from hammering a recovering API."""
    cap = min(TEACHER_BACKOFF_SECONDS * (2 ** max(0, attempt - 1)), 8.0)
    return random.uniform(0.1, cap) if cap > 0.1 else cap


def _retry_after_seconds(response: Any, default: float = 60.0) -> float:
    try:
        raw = response.headers.get("retry-after") if response is not None else None
        if raw:
            return max(1.0, float(raw))
    except (TypeError, ValueError):
        pass
    # Gemini often reports the delay in a RetryInfo detail instead of a header.
    try:
        text = response.text or ""
        # Daily quotas do not recover on a one-minute timescale. Park the key
        # for an hour instead of retrying every minute and burning the budget.
        if "perday" in text.lower() or "per_day" in text.lower():
            return 3600.0
        match = re.search(r'"retryDelay"\s*:\s*"([0-9.]+)s"', text)
        if match:
            return max(1.0, float(match.group(1)))
    except (AttributeError, TypeError, ValueError):
        pass
    return default


_GEMINI_SEMAPHORE: asyncio.Semaphore | None = None
_GEMINI_SEMAPHORE_LOOP: Any = None


def _gemini_semaphore() -> asyncio.Semaphore:
    """One process-wide gate, recreated per event loop for tests/restarts."""
    global _GEMINI_SEMAPHORE, _GEMINI_SEMAPHORE_LOOP
    try:
        loop: Any = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if _GEMINI_SEMAPHORE is None or _GEMINI_SEMAPHORE_LOOP is not loop:
        _GEMINI_SEMAPHORE = asyncio.Semaphore(config.GEMINI_MAX_CONCURRENCY)
        _GEMINI_SEMAPHORE_LOOP = loop
    return _GEMINI_SEMAPHORE


class LLMError(RuntimeError):
    pass


class OllamaBackend:
    name = "ollama"
    label = "Local model"
    kind = "local"
    public_name = "local"
    cloud = False
    live = True

    def __init__(self, model: str | None = None, url: str | None = None) -> None:
        self.model = model or config.OLLAMA_MODEL
        self.url = (url or config.OLLAMA_URL).rstrip("/")

    async def available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                response = await client.get(f"{self.url}/api/tags")
                response.raise_for_status()
                payload = response.json()
        except Exception:
            return False
        names = [item.get("name", "") for item in payload.get("models", [])]
        wanted = self.model.lower()
        base = wanted.split(":")[0]
        return any(name.lower() == wanted or name.lower().startswith(base) for name in names)

    async def complete(
        self,
        system: str,
        user: str,
        max_tokens: int = 320,
        temperature: float = 0.6,
    ) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_ctx": 2048,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=config.OLLAMA_TIMEOUT_SECONDS) as client:
                response = await client.post(f"{self.url}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        content = (data.get("message") or {}).get("content", "").strip()
        if not content:
            raise LLMError("Ollama returned an empty response.")
        return content

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "model": self.model,
            "online": True,
            "detail": "Runs on this laptop. No cloud calls.",
        }


class GeminiBackend:
    """Teacher-model chat backend backed by the Gemini generateContent API."""

    name = "gemini"
    # Public brand. The vendor and model stay in describe() for operators only.
    label = "Solizac Teacher"
    kind = "teacher"
    public_name = "solizac"
    cloud = True
    live = True

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        url: str | None = None,
        api_keys: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.model = model or config.GEMINI_MODEL
        if api_keys is not None:
            keys = list(api_keys)
        elif api_key is not None:
            keys = [api_key] if api_key.strip() else []
        else:
            keys = _configured_keys()
        self.key_pool = GeminiKeyPool(keys)
        # Kept for callers that only need to know whether a key exists.
        self.api_key = self.key_pool.keys[0] if self.key_pool.keys else ""
        self.url = (url or config.GEMINI_BASE_URL).rstrip("/")

    async def available(self) -> bool:
        return bool(self.key_pool.keys)

    def _candidate_models(self) -> list[str]:
        names: list[str] = [self.model]
        for fallback in TEACHER_MODEL_FALLBACKS:
            if (
                fallback
                and fallback.lower() != (self.model or "").lower()
                and fallback not in names
            ):
                names.append(fallback)
        return names

    async def _generate_content(
        self,
        system: str,
        user: str,
        max_tokens: int,
        temperature: float,
        images: list[dict] | None = None,
    ) -> dict[str, Any]:
        """POST to the Gemini teacher with key rotation and model fallbacks.

        The teacher is a hosted dependency. Rate limits and invalid keys are
        handled by parking the affected key and trying the next one; retired
        model ids move to the next known model. Transient server/network errors
        get a short jittered retry. Everything is bounded by one interactive
        deadline so a degraded provider cannot hang the chat for minutes.
        """
        global _LAST_ERROR
        if not self.key_pool.keys:
            raise LLMError("Gemini teacher key is not configured.")
        last_error: Exception | None = None
        deadline = time.monotonic() + TEACHER_TOTAL_BUDGET_SECONDS

        for model in self._candidate_models():
            attempts = 0
            while attempts < TEACHER_MAX_ATTEMPTS:
                remaining = deadline - time.monotonic()
                if remaining <= 1.0:
                    raise LLMError(
                        "Gemini teacher request failed: total time budget "
                        f"of {TEACHER_TOTAL_BUDGET_SECONDS:.0f}s exhausted "
                        f"({last_error or 'slow response'})"
                    )
                key = self.key_pool.acquire()
                if key is None:
                    raise LLMError(
                        "Gemini teacher keys are cooling down after rate limits "
                        "or auth errors."
                    )
                url = f"{self.url}/models/{model}:generateContent"
                parts: list[dict] = [{"text": user}]
                for image in images or []:
                    data_b64 = str(image.get("data_b64") or "")
                    if not data_b64:
                        continue
                    parts.append(
                        {
                            "inlineData": {
                                "mimeType": str(image.get("mime_type") or "image/png"),
                                "data": data_b64,
                            }
                        }
                    )
                payload: dict[str, Any] = {
                    "systemInstruction": {"parts": [{"text": system}]},
                    "generationConfig": {
                        "temperature": temperature,
                        "maxOutputTokens": max_tokens,
                        # Gemini 3.x flash spends part of the output budget on
                        # hidden "thinking" tokens by default, which truncates
                        # short conversational replies mid-sentence. These demo
                        # calls do not need reasoning traces, so turn thinking off.
                        "thinkingConfig": {"thinkingBudget": 0},
                    },
                    "contents": [{"role": "user", "parts": parts}],
                }
                if images:
                    first_mime = str((images[0].get("mime_type") or "image/png")).lower()
                    if first_mime.startswith("image/"):
                        # Image edits must come back as image bytes, not only text.
                        payload["generationConfig"]["responseModalities"] = ["IMAGE"]
                headers = {
                    "Content-Type": "application/json",
                    # Header auth keeps the key out of URLs, proxy logs and
                    # browser-visible request lines.
                    "x-goog-api-key": key,
                }
                try:
                    async with _gemini_semaphore():
                        async with httpx.AsyncClient(
                            timeout=min(
                                config.GEMINI_TIMEOUT_SECONDS, max(1.0, remaining)
                            )
                        ) as client:
                            response = await client.post(
                                url, headers=headers, json=payload
                            )
                            if (
                                response.status_code == 400
                                and "thinking" in response.text.lower()
                            ):
                                payload["generationConfig"].pop("thinkingConfig", None)
                                response = await client.post(
                                    url, headers=headers, json=payload
                                )
                            response.raise_for_status()
                            data = response.json()
                    self.key_pool.mark_success(key)
                    return data
                except httpx.HTTPStatusError as exc:
                    last_error = exc
                    status = getattr(
                        getattr(exc, "response", None), "status_code", None
                    )
                    _LAST_ERROR = str(exc)
                    if status == 404:
                        # Unknown model id: do not burn retries on it.
                        break
                    if status in (401, 403):
                        self.key_pool.mark_invalid(key)
                        attempts += 1
                        continue
                    if status == 429:
                        self.key_pool.mark_rate_limited(
                            key,
                            _retry_after_seconds(getattr(exc, "response", None)),
                        )
                        attempts += 1
                        continue
                    if 400 <= int(status or 0) < 500:
                        # Request/model mismatch; retrying the same payload is
                        # unlikely to help, so try the next known model.
                        break
                    self.key_pool.mark_server_error(key)
                    attempts += 1
                    await asyncio.sleep(_retry_delay(attempts))
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    _LAST_ERROR = str(exc)
                    self.key_pool.mark_server_error(key)
                    attempts += 1
                    await asyncio.sleep(_retry_delay(attempts))
        raise LLMError(f"Gemini teacher request failed: {last_error}")

    async def complete(
        self,
        system: str,
        user: str,
        max_tokens: int = 320,
        temperature: float = 0.6,
    ) -> str:
        if not self.key_pool.keys:
            raise LLMError("Gemini teacher key is not configured.")
        data = await self._generate_content(system, user, max_tokens, temperature)
        text = ""
        for candidate in data.get("candidates") or []:
            for part in candidate.get("content", {}).get("parts") or []:
                if isinstance(part, dict):
                    text += str(part.get("text") or "")
        text = text.strip()
        if not text:
            raise LLMError("Gemini returned an empty response.")
        return text

    async def complete_multimodal(
        self,
        system: str,
        user: str,
        images: list[dict],
        max_tokens: int = 512,
        temperature: float = 0.6,
    ) -> dict[str, Any]:
        """Answer an image question / edit an image, returning text + image."""
        if not self.key_pool.keys:
            raise LLMError("Gemini teacher key is not configured.")
        data = await self._generate_content(
            system, user, max_tokens, temperature, images=images
        )
        text = ""
        image_b64 = ""
        mime_type = "image/png"
        for candidate in data.get("candidates") or []:
            for part in candidate.get("content", {}).get("parts") or []:
                if not isinstance(part, dict):
                    continue
                if part.get("inlineData", {}).get("data"):
                    image_b64 = str(part["inlineData"].get("data") or "")
                    mime_type = str(part["inlineData"].get("mimeType") or mime_type)
                elif part.get("text"):
                    text += str(part.get("text") or "")
        return {
            "text": text.strip(),
            "image_b64": image_b64,
            "mime_type": mime_type,
        }

    def describe(self) -> dict[str, Any]:
        keys = self.key_pool.snapshot()
        return {
            "name": self.name,
            "label": self.label,
            "model": self.model,
            # "online" means at least one key can serve right now. A configured
            # key that is cooling down still leaves the backend selected, but
            # /api/health reports the degraded state so monitoring can react.
            "online": bool(keys["configured"]) and bool(keys["available"]),
            "keys": keys,
            "last_success_at": _LAST_SUCCESS_AT,
            "last_error": _LAST_ERROR,
            "detail": (
                f"Gemini teacher model via REST ({self.model}). "
                f"{keys['available']}/{keys['configured']} key(s) available. "
                "The deterministic planner, consent layer and citation checks "
                "still run in front of it."
            ),
        }


class SolizacBackend:
    """Chat backend for our own hosted API (or any service that follows it)."""

    name = "solizac"
    label = "Solizac API"
    kind = "api"
    public_name = "solizac"
    cloud = True
    live = True

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        url: str | None = None,
    ) -> None:
        self.model = model or config.SOLIZAC_MODEL
        self.api_key = (api_key or config.SOLIZAC_API_KEY or "").strip()
        self.url = (url or config.SOLIZAC_API_URL).rstrip("/")

    async def available(self) -> bool:
        return bool(self.url)

    async def complete(
        self,
        system: str,
        user: str,
        max_tokens: int = 320,
        temperature: float = 0.6,
    ) -> str:
        if not self.url:
            raise LLMError("Solizac API URL is not configured.")
        payload = {
            "model": self.model,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            async with httpx.AsyncClient(timeout=config.SOLIZAC_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    f"{self.url}/v1/chat", headers=headers, json=payload
                )
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            raise LLMError(f"Solizac API request failed: {exc}") from exc

        text = str(data.get("reply") or data.get("text") or "").strip()
        if not text:
            choices = data.get("choices") or []
            if choices:
                message = choices[0].get("message") or {}
                text = str(message.get("content") or "").strip()
        if not text:
            raise LLMError("Solizac API returned an empty response.")
        return text

    async def complete_multimodal(
        self,
        system: str,
        user: str,
        images: list[dict],
        max_tokens: int = 512,
        temperature: float = 0.6,
    ) -> dict[str, Any]:
        """OpenAI-style multimodal call: text parts plus image_url parts."""
        if not self.url:
            raise LLMError("Solizac API URL is not configured.")
        content: Any = user
        if images:
            parts: list[dict] = [{"type": "text", "text": user}]
            for image in images:
                data_b64 = str(image.get("data_b64") or "")
                if not data_b64:
                    continue
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{image.get('mime_type') or 'image/png'};base64,{data_b64}",
                        },
                    }
                )
            content = parts
        payload = {
            "model": self.model,
            "system": system,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            async with httpx.AsyncClient(timeout=config.SOLIZAC_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    f"{self.url}/v1/chat", headers=headers, json=payload
                )
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            raise LLMError(f"Solizac API request failed: {exc}") from exc

        text = str(data.get("reply") or data.get("text") or "").strip()
        image_b64 = ""
        mime_type = "image/png"
        if not text:
            choices = data.get("choices") or []
            if choices:
                message = choices[0].get("message") or {}
                text = str(message.get("content") or "").strip()
                content_value = message.get("content")
                if isinstance(content_value, list):
                    for part in content_value:
                        if part.get("type") == "image_url":
                            url_value = str(part.get("image_url", {}).get("url") or "")
                            if url_value.startswith("data:") and "," in url_value:
                                header, b64_value = url_value.split(",", 1)
                                if header.lower().startswith("data:image/"):
                                    mime_type = header[len("data:image/") :].split(";", 1)[0]
                                    image_b64 = b64_value
        return {"text": text, "image_b64": image_b64, "mime_type": mime_type}

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "model": self.model,
            "online": bool(self.url),
            "detail": (
                f"Solizac API at {self.url} ({self.model}). "
                "The planner, consent layer and memory stay local."
            ),
        }


class DemoBackend:
    name = "demo"
    label = "Demo engine"
    kind = "demo"
    public_name = "demo"
    cloud = False
    live = False

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "model": None,
            "online": False,
            "detail": (
                "Data-driven demo responses. No model download and no cloud "
                "call is required."
            ),
        }


_BACKEND_KINDS = {
    "ollama": "local",
    "gemini": "teacher",
    "solizac": "api",
    "demo": "demo",
}
_PUBLIC_NAMES = {
    "local": "local",
    "teacher": "solizac",
    "api": "solizac",
    "demo": "demo",
}
_PUBLIC_LABELS = {
    "local": "Local model",
    "teacher": "Solizac Teacher",
    "api": "Solizac API",
    "demo": "Demo engine",
}


def public_describe(backend: Any) -> dict[str, Any]:
    """Return the client-safe view of the active teacher.

    The vendor, model id, key pool and last error remain in ``describe()`` for
    operators and server logs. Clients see a Solizac service label only, so an
    authenticated browser cannot discover the upstream API from bootstrap,
    health or audit payloads. Test doubles and older adapters that only expose
    ``name`` still get a safe, inferred view.
    """
    name = str(getattr(backend, "name", "demo") or "demo").lower()
    kind = str(getattr(backend, "kind", "") or _BACKEND_KINDS.get(name, "demo"))
    if kind not in _PUBLIC_LABELS:
        kind = _BACKEND_KINDS.get(name, "demo")
    describe = getattr(backend, "describe", None)
    raw = describe() if callable(describe) else {}
    detail = {
        "teacher": (
            "Managed multi-model Solizac teacher. The planner, consent layer "
            "and memory stay local."
        ),
        "api": (
            "Solizac API teacher. The planner, consent layer and memory stay "
            "local."
        ),
        "local": "Runs on this laptop. No cloud calls.",
        "demo": (
            "Data-driven demo responses. No model download and no cloud call "
            "is required."
        ),
    }[kind]
    cloud = kind in {"teacher", "api"}
    live = kind != "demo"
    return {
        "name": _PUBLIC_NAMES[kind],
        "kind": kind,
        "label": _PUBLIC_LABELS[kind],
        "online": bool(raw.get("online", getattr(backend, "online", False))),
        "cloud": cloud,
        "live": live,
        "fallback": bool(getattr(backend, "fallback", False)),
        "multi_model": kind == "teacher",
        "detail": detail,
    }


_cache: tuple[float, Any] | None = None
_CACHE_SECONDS = 30.0


async def get_backend(force: bool = False) -> Any:
    global _cache
    now = time.monotonic()
    if not force and _cache and now - _cache[0] < _CACHE_SECONDS:
        return _cache[1]

    requested = config.PROVIDER
    if requested == "demo":
        backend: Any = DemoBackend()
    elif requested == "gemini":
        candidate = GeminiBackend()
        backend = candidate if await candidate.available() else DemoBackend()
    elif requested == "solizac":
        candidate = SolizacBackend()
        backend = candidate if await candidate.available() else DemoBackend()
    elif requested == "ollama":
        candidate = OllamaBackend()
        backend = candidate if await candidate.available() else DemoBackend()
    elif _configured_keys():
        # Auto prefers a configured hosted model, then Ollama, then demo.
        backend = GeminiBackend()
    else:
        candidate = OllamaBackend()
        backend = candidate if await candidate.available() else DemoBackend()

    # The UI and health endpoint use these to show which provider was asked for
    # and whether the app silently fell back to the demo engine.
    backend.requested = requested
    backend.fallback = backend.name != requested and requested not in {"auto"}
    _cache = (now, backend)
    return backend
