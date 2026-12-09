"""Shared tool types."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolResult:
    tool: str
    ok: bool
    summary: str
    data: Any = None
    ui: dict[str, Any] | None = None
    error: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "ok": self.ok,
            "summary": self.summary,
            "data": self.data,
            "ui": self.ui,
            "error": self.error,
            "meta": self.meta,
        }


@dataclass
class ToolSpec:
    name: str
    scope: str
    label: str
    handler: Callable[..., ToolResult]
