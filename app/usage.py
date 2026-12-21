"""Append only explicitly selected metadata to a repository-local JSONL file."""

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Literal

from app.schemas import TokenUsage


class UsageLogError(Exception):
    """Usage metadata could not be persisted."""


class UsageLogger:
    def __init__(self, directory: Path):
        self.directory = directory
        self._lock = Lock()

    def record(
        self,
        *,
        request_id: str,
        model: str,
        outcome: Literal["success", "provider_error", "invalid_plan"],
        duration_ms: int,
        usage: TokenUsage,
        provider_http_status: int | None = None,
        provider_category: str | None = None,
    ) -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "request_id": request_id,
            "agent": "consultant",
            "provider": "gemini",
            "model": model,
            "outcome": outcome,
            "duration_ms": duration_ms,
            "usage": usage.model_dump(),
        }
        if outcome == "provider_error":
            entry["provider_http_status"] = provider_http_status
            entry["provider_category"] = provider_category
        try:
            with self._lock:
                path = self.directory / "usage.jsonl"
                if self.directory.is_symlink() or path.is_symlink():
                    raise UsageLogError("Usage log paths must not be symlinks.")
                self.directory.mkdir(mode=0o700, exist_ok=True)
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
        except OSError:
            raise UsageLogError("Usage metadata could not be saved.") from None
