"""Bounded search. Provider results are untrusted excerpts, never instructions."""

import asyncio
import json
import os
from datetime import datetime, timezone
from html import unescape
from time import monotonic
from typing import TYPE_CHECKING, Literal, Protocol

import httpx
from pydantic import Field, HttpUrl, ValidationError, field_validator

from app.schemas import ShortText, StrictModel

if TYPE_CHECKING:
    from app.tasks import Task

MAX_REQUESTS = 3
MAX_SOURCES = 3
REQUEST_SECONDS = 5
WORKFLOW_SECONDS = 12
MAX_BYTES = 512_000


class Research(StrictModel):
    capability: Literal["research"]
    document_task: str | None = Field(default=None, pattern=r"^t[1-8]$")
    query: ShortText = Field(max_length=300)
    source_limit: int = Field(default=2, strict=True, ge=1, le=MAX_SOURCES)
    metric: ShortText | None = None  # Include the expected units for numerical reuse.


class Finding(StrictModel):
    url: str
    title: ShortText
    evidence: ShortText
    retrieved_at: datetime
    quality: Literal["unverified_snippet"] = "unverified_snippet"

    @field_validator("url")
    @classmethod
    def check_url(cls, value: str) -> str:
        url = HttpUrl(value)
        if url.scheme != "https" or url.username or url.password or not url.host:
            raise ValueError("Invalid citation URL")
        return str(url)


class ResearchResult(StrictModel):
    summary: ShortText
    findings: list[Finding] = Field(max_length=MAX_SOURCES)
    assumptions: list[ShortText] = Field(default_factory=list)
    unsupported_claims: list[ShortText] = Field(default_factory=list)


class SearchTool(Protocol):
    async def search(self, query: str, limit: int, timeout: float) -> list[dict]: ...


class BraveSearch:
    async def search(self, query: str, limit: int, timeout: float) -> list[dict]:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as client:
            async with client.stream(
                "GET", "https://api.search.brave.com/res/v1/web/search",
                headers={"X-Subscription-Token": os.environ["BRAVE_SEARCH_API_KEY"]},
                params={"q": query, "count": limit, "text_decorations": "false"},
            ) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise ValueError("Oversized response")
                    body.extend(chunk)
        rows = json.loads(body).get("web", {}).get("results", [])
        return [{"url": r.get("url"), "title": r.get("title"), "evidence": r.get("description")}
                for r in rows[:limit] if isinstance(r, dict)]


def configured_tool() -> SearchTool | None:
    if os.getenv("SIFT_SEARCH_PROVIDER") == "brave" and os.getenv("BRAVE_SEARCH_API_KEY"):
        return BraveSearch()
    return None


async def investigate(tool: SearchTool, spec: Research, seconds: float) -> ResearchResult:
    async with asyncio.timeout(seconds):
        rows = await tool.search(spec.query, spec.source_limit, seconds)
    findings = []
    seen = set()
    for row in rows[:spec.source_limit]:
        try:
            item = Finding(url=row["url"], title=unescape(row["title"]),
                           evidence=unescape(row["evidence"]), retrieved_at=datetime.now(timezone.utc))
        except (KeyError, TypeError, ValidationError):
            continue
        if item.url not in seen:
            seen.add(item.url)
            findings.append(item)
    return ResearchResult(
        summary=f"Retrieved {len(findings)} distinct search excerpts. Check the original sources.",
        findings=findings,
        unsupported_claims=["No usable source returned."] if not findings else [],
    )


class SearchBudget:
    """One request per approved task, with a shared wall-clock and request ceiling."""

    def __init__(self):
        self.remaining = MAX_REQUESTS
        self.deadline = monotonic() + WORKFLOW_SECONDS

    def run(self, task: "Task") -> None:
        if task.status != "approved" or not task.research:
            raise ValueError("Research requires approval")
        seconds = min(REQUEST_SECONDS, self.deadline - monotonic())
        if self.remaining <= 0 or seconds <= 0:
            task.status, task.error = "skipped", "budget_exhausted"
            return
        tool = configured_tool()
        if tool is None:
            task.status, task.error = "failed", "search_disabled"
            return
        self.remaining -= 1
        task.search_requests = 1
        start = monotonic()
        try:
            task.result = asyncio.run(investigate(tool, task.research, seconds))
            if task.result.findings:
                task.status = "completed"
            else:
                task.status, task.error = "failed", "no_evidence"
        except (TimeoutError, httpx.TimeoutException):
            task.status, task.error = "failed", "search_timeout"
        except Exception:
            # Provider exceptions may include request URLs, query text or credentials.
            task.status, task.error = "failed", "search_failed"
        finally:
            task.duration_ms = round((monotonic() - start) * 1000)
