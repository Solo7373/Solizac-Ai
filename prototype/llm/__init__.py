"""Chat provider adapters.

Supported providers: Ollama on 127.0.0.1, the Gemini API, our own Solizac API,
and the deterministic DemoBackend. The provider is chosen in ``config``; if the
selected one is unavailable the app falls back to the demo composer and labels
the fallback in the UI.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from .. import config

TEACHER_MODEL_FALLBACKS: tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-flash-latest",
    "gemini-2.5-flash",
)
TEACHER_MAX_ATTEMPTS = 3
TEACHER_BACKOFF_SECONDS = 2.0
# Interactive chat should never hang for many minutes when the teacher is
# degraded. Retries still happen, but the whole request gives up at this budget
# and the caller falls back to the local composer.
TEACHER_TOTAL_BUDGET_SECONDS = 120.0


class LLMError(RuntimeError):
    pass


class OllamaBackend:
    name = "ollama"
    label = "Local model"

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
    label = "Gemini"

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        url: str | None = None,
    ) -> None:
        self.model = model or config.GEMINI_MODEL
        self.api_key = (api_key or config.GEMINI_API_KEY or "").strip()
        self.url = (url or config.GEMINI_BASE_URL).rstrip("/")

    async def available(self) -> bool:
        return bool(self.api_key)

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
        """POST to the Gemini teacher with retries and model fallbacks.

        The teacher is a hosted dependency, so transient failures (rate limits,
        timeouts, retired model ids) should not kill the demo: we retry with
        exponential backoff and, when the requested model id is unknown, move to
        the next known teacher model before giving up.
        """
        last_error: Exception | None = None
        deadline = time.monotonic() + TEACHER_TOTAL_BUDGET_SECONDS
        for model in self._candidate_models():
            data: dict[str, Any] | None = None
            for attempt in range(TEACHER_MAX_ATTEMPTS):
                remaining = deadline - time.monotonic()
                if remaining <= 1.0:
                    raise LLMError(
                        "Gemini teacher request failed: total time budget "
                        f"of {TEACHER_TOTAL_BUDGET_SECONDS:.0f}s exhausted "
                        f"({last_error or 'slow response'})"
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
                try:
                    async with httpx.AsyncClient(
                        timeout=min(
                            config.GEMINI_TIMEOUT_SECONDS, max(1.0, remaining)
                        )
                    ) as client:
                        response = await client.post(
                            url,
                            headers={"Content-Type": "application/json"},
                            params={"key": self.api_key},
                            json=payload,
                        )
                        if (
                            response.status_code == 400
                            and "thinking" in response.text.lower()
                        ):
                            payload["generationConfig"].pop("thinkingConfig", None)
                            response = await client.post(
                                url,
                                headers={"Content-Type": "application/json"},
                                params={"key": self.api_key},
                                json=payload,
                            )
                        response.raise_for_status()
                        data = response.json()
                        break
                except httpx.HTTPStatusError as exc:
                    last_error = exc
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    if status == 404:
                        # Unknown model id: do not burn retries on it, move on.
                        break
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                await asyncio.sleep(min(TEACHER_BACKOFF_SECONDS * (2**attempt), 8.0))
            if data is not None:
                return data
        raise LLMError(f"Gemini teacher request failed: {last_error}")

    async def complete(
        self,
        system: str,
        user: str,
        max_tokens: int = 320,
        temperature: float = 0.6,
    ) -> str:
        if not self.api_key:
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
        if not self.api_key:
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
        return {
            "name": self.name,
            "label": self.label,
            "model": self.model,
            "online": bool(self.api_key),
            "detail": (
                f"Gemini teacher model via REST ({self.model}). "
                "The deterministic planner, consent layer and citation checks "
                "still run in front of it."
            ),
        }


class SolizacBackend:
    """Chat backend for our own hosted API (or any service that follows it)."""

    name = "solizac"
    label = "Solizac API"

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
        backend = GeminiBackend() if config.GEMINI_API_KEY else DemoBackend()
    elif requested == "solizac":
        candidate = SolizacBackend()
        backend = candidate if await candidate.available() else DemoBackend()
    elif requested == "ollama":
        candidate = OllamaBackend()
        backend = candidate if await candidate.available() else DemoBackend()
    elif config.GEMINI_API_KEY:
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
