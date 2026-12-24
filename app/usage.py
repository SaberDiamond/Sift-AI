"""Append only explicitly selected metadata to a repository-local JSONL file."""

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Literal

from app.schemas import TokenUsage


class UsageLogError(Exception):
    """Usage metadata could not be persisted."""


def estimate(usage: TokenUsage) -> float | None:
    try:
        rates = [float(os.environ[f"GEMINI_{side}_USD_PER_MILLION"]) for side in ("INPUT", "OUTPUT")]
    except (KeyError, ValueError):
        return None
    if not all(math.isfinite(r) and 0 <= r <= 1e6 for r in rates):
        return None
    if usage.input_tokens is None or usage.output_tokens is None:
        return None
    output = usage.output_tokens + (usage.thought_tokens or 0)
    if usage.total_tokens is not None:
        output = max(output, usage.total_tokens - usage.input_tokens)
    return (rates[0] * usage.input_tokens + rates[1] * output) / 1e6


class UsageLogger:
    def __init__(self, directory: Path):
        self.directory = directory
        self._lock = Lock()

    def record(
        self,
        *,
        request_id: str,
        model: str,
        outcome: Literal["success", "provider_error", "invalid_plan", "invalid_output"],
        duration_ms: int,
        usage: TokenUsage,
        provider_http_status: int | None = None,
        provider_category: str | None = None,
        validation_path: str | None = None,
        validation_reason: str | None = None,
        validation_count: int | None = None,
        validation_errors: list[dict[str, str]] | None = None,
        contract_revision: str | None = None,
        agent: Literal["consultant", "research", "customer_insights"] = "consultant",
        cache_hit: bool | None = None,
        task_id: str | None = None,
    ) -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "request_id": request_id,
            "agent": agent,
            "provider": "gemini",
            "model": model,
            "outcome": outcome,
            "duration_ms": duration_ms,
            "usage": usage.model_dump(),
        }
        if contract_revision:
            entry["contract_revision"] = contract_revision
        if cache_hit is not None:
            entry.update(cache_hit=cache_hit, model_calls=int(not cache_hit), task_id=task_id)
        cost = 0 if cache_hit else estimate(usage)
        if cache_hit is not None or cost is not None:
            entry["estimated_cost_usd"] = cost
        if outcome == "provider_error":
            entry["provider_http_status"] = provider_http_status
            entry["provider_category"] = provider_category
        if outcome == "invalid_output" and validation_reason:
            entry.update(validation_path=validation_path, validation_reason=validation_reason)
            if validation_errors:
                entry.update(validation_count=validation_count, validation_errors=validation_errors)
        try:
            with self._lock:
                path = self.directory / "usage.jsonl"
                if self.directory.parent.is_symlink() or self.directory.is_symlink() or path.is_symlink():
                    raise UsageLogError("Usage log paths must not be symlinks.")
                self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
        except OSError:
            raise UsageLogError("Usage metadata could not be saved.") from None
