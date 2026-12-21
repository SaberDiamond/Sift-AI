"""Bounded task contracts and deterministic data calculations."""

import re
from math import fsum, isfinite
from time import perf_counter
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.schemas import ShortText, StrictModel, Workstream
from app.research import Research, ResearchResult
from app.documents import Retrieval, DocumentResult
from app.insights import Insights, InsightResult

TaskId = Annotated[str, Field(pattern=r"^t[1-8]$")]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e15, le=1e15)]


class Reference(StrictModel):
    task_id: TaskId


class Calculation(StrictModel):
    capability: Literal["data"]
    operation: Literal["sum", "mean", "ratio", "roi_percent"]
    inputs: list[Number | Reference] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_arity(self) -> Self:
        if self.operation in ("ratio", "roi_percent") and len(self.inputs) != 2:
            raise ValueError("Two inputs required")
        return self


class Task(StrictModel):
    task_id: TaskId
    approved: bool = False
    title: ShortText
    expected_output: ShortText
    calculation: Calculation | None = None
    research: Research | None = None
    document: Retrieval | None = None
    insights: Insights | None = None
    result: ResearchResult | DocumentResult | InsightResult | None = None
    supporting_chunks: list[str] = Field(default_factory=list)
    search_requests: int = Field(default=0, ge=0, le=1)
    verification: Literal["pending", "human_verified", "declined"] | None = None
    source_index: int | None = None
    status: Literal["proposed", "approved", "rejected", "completed", "failed", "skipped"] = "proposed"
    duration_ms: int | None = None
    llm_required: Literal[False] = False
    model_calls: Literal[0] = 0
    input_tokens: Literal[0] = 0
    output_tokens: Literal[0] = 0
    value: float | None = Field(default=None, allow_inf_nan=False)
    error: Literal["dependency_failed", "invalid_denominator", "numeric_overflow",
                   "search_disabled", "search_failed", "search_timeout", "no_evidence",
                   "budget_exhausted"] | None = None

    @property
    def dependencies(self) -> list[str]:
        if self.insights and self.insights.document_task:
            return [self.insights.document_task]
        if self.research and self.research.document_task:
            return [self.research.document_task]
        if not self.calculation:
            return []
        return list(dict.fromkeys(x.task_id for x in self.calculation.inputs if isinstance(x, Reference)))

    def public(self) -> dict:
        return self.model_dump() | {
            "tool_invocations": self.search_requests if self.research else int(self.duration_ms is not None),
            "cache_hit": getattr(self.result, "cache_hit", None),
            "dependencies": self.dependencies,
            "capability": ("customer_insights" if self.insights else
                           "document" if self.document else "research" if self.research
                           else "data" if self.calculation else "review_only"),
        }


def proposals(workstreams: list[Workstream]) -> list[Task]:
    return [Task(task_id=f"t{i}", title=w.title, expected_output=w.expected_deliverable)
            for i, w in enumerate(workstreams, 1)]


class Review(StrictModel):
    version: int = Field(strict=True, ge=1)
    task_id: TaskId
    action: Literal["revise", "approve", "reject"]
    calculation: Calculation | None = None
    research: Research | None = None
    document: Retrieval | None = None
    insights: Insights | None = None
    expected_output: ShortText | None = None

    @model_validator(mode="after")
    def check_revision(self) -> Self:
        assignments = sum(x is not None for x in
                          (self.calculation, self.research, self.document, self.insights))
        if self.action == "revise" and assignments != 1:
            raise ValueError("Supply exactly one supported assignment")
        if self.action != "revise" and (assignments or self.expected_output):
            raise ValueError("Edits require a separate review")
        return self


class ReviewConflict(Exception):
    """The requested transition cannot be applied to this proposal."""


class Verify(StrictModel):
    version: int = Field(strict=True, ge=1)
    task_id: TaskId
    action: Literal["verify", "decline"]
    source_index: int | None = Field(default=None, strict=True, ge=0)
    number: str | None = Field(default=None, pattern=r"^-?[0-9]{1,15}(\.[0-9]{1,12})?$")

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if self.action == "verify" and (self.source_index is None or self.number is None):
            raise ValueError("Select an excerpt and number")
        if self.action == "decline" and (self.source_index is not None or self.number is not None):
            raise ValueError("Decline cannot set a value")
        return self


def verify_number(tasks: list[Task], decision: Verify) -> list[Task]:
    task = next((t for t in tasks if t.task_id == decision.task_id), None)
    if not task or task.verification != "pending" or not task.result:
        raise ReviewConflict("No pending evidence review for this task.")
    if decision.action == "decline":
        task.verification = "declined"
        return tasks
    if decision.source_index >= len(task.result.findings):
        raise ReviewConflict("Unknown source.")
    excerpt = task.result.findings[decision.source_index].evidence
    # Reject partial matches, signs stripped from negative values and grouped digits.
    if not re.search(r"(?<![\w.+−-])(?<!\d,)" + re.escape(decision.number)
                     + r"(?!\w|[.,]\d)", excerpt):
        raise ReviewConflict("Number must appear verbatim in the selected excerpt.")
    task.value = float(decision.number)
    task.source_index = decision.source_index
    task.verification = "human_verified"
    return tasks


def apply_review(tasks: list[Task], review: Review) -> list[Task]:
    # Earlier references only. This guarantees a bounded, acyclic execution order.
    by_id = {task.task_id: task for task in tasks}
    task = by_id.get(review.task_id)
    if not task or task.status != "proposed":
        raise ReviewConflict("Only pending tasks may be reviewed.")
    updated = task.model_copy(deep=True)
    if review.action == "revise":
        updated.calculation = review.calculation
        updated.research = review.research
        updated.document = review.document
        updated.insights = review.insights
        updated.expected_output = review.expected_output or task.expected_output
        if any(ref not in by_id or ref >= task.task_id or by_id[ref].status == "rejected"
               for ref in updated.dependencies):
            raise ReviewConflict("Use only earlier, non-rejected task references.")
    elif review.action == "approve":
        if not any((task.calculation, task.research, task.document, task.insights)):
            raise ReviewConflict("Define a supported assignment before approval.")
        for ref in task.dependencies:
            source = by_id[ref]
            if (task.research or task.insights) and not source.document:
                raise ReviewConflict("Only a document task can supply these excerpts.")
            if task.calculation and source.insights:
                raise ReviewConflict("Feedback themes are not verified numerical inputs.")
            evidence = source.research or source.document
            if task.calculation and evidence and not evidence.metric:
                raise ReviewConflict("Evidence references require a named metric with units.")
        if any(by_id[ref].status != "approved" for ref in task.dependencies):
            raise ReviewConflict("Approve dependencies first or revise the inputs.")
        updated.status = "approved"
        updated.approved = True
    else:
        updated.status = "rejected"
    return [updated if t.task_id == task.task_id else t for t in tasks]


def calculate(operation: str, values: list[float]) -> float:
    if operation == "sum":
        return fsum(values)
    if operation == "mean":
        return fsum(values) / len(values)
    if operation == "ratio":
        return values[0] / values[1]
    if operation == "roi_percent":
        benefit, cost = values
        if cost <= 0:
            raise ZeroDivisionError
        return (benefit - cost) / cost * 100
    raise ValueError("Unsupported operation")


def execute(tasks: list[Task], *, on_start=None) -> list[Task]:
    """Run only approved Data tasks after the research and verification stages."""
    if any(t.status not in ("approved", "rejected") or
           (t.status == "approved" and not t.calculation)
           for t in tasks if not (t.research or t.document or t.insights)):
        raise ReviewConflict("Complete all reviews before execution.")
    results = {}
    for original in tasks:
        task = original.model_copy(deep=True)
        results[task.task_id] = task
        if task.status == "rejected" or not task.calculation:
            continue
        if any(ref not in results or results[ref].status != "completed"
               or ((results[ref].research or results[ref].document)
                   and results[ref].verification != "human_verified")
               for ref in task.dependencies):
            task.status, task.error = "skipped", "dependency_failed"
            continue
        if on_start:
            on_start(task.task_id)
        start = perf_counter()
        try:
            spec = task.calculation
            values = [results[x.task_id].value if isinstance(x, Reference) else x
                      for x in spec.inputs]
            value = calculate(spec.operation, values)
            if not isfinite(value):
                raise OverflowError
            task.value, task.status = value, "completed"
        except ZeroDivisionError:
            task.status, task.error = "failed", "invalid_denominator"
        except (OverflowError, ValueError):
            task.status, task.error = "failed", "numeric_overflow"
        finally:
            task.duration_ms = round((perf_counter() - start) * 1000)
    return list(results.values())
