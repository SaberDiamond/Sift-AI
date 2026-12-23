"""Provider-independent request and execution-plan contracts."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
CaseText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=20000)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CompanyChoice(StrictModel):
    company_id: UUID
    version: int = Field(strict=True, ge=1)
    approve_background_transfer: bool = Field(strict=True)


class PlanRequest(StrictModel):
    company: CompanyChoice | None = None
    case: CaseText
    constraints: list[ShortText] = Field(default_factory=list, max_length=20)


class Assignment(StrictModel):
    operation: Literal["document", "build_launch_costs", "research", "customer_insights", "sum", "mean",
                       "multiply", "subtract", "expected_net_arr", "ratio", "roi_percent", "unsupported"]
    query: ShortText | None = Field(default=None, max_length=300)
    metric: ShortText | None = None
    alternatives: list[ShortText] = Field(default_factory=list, max_length=6, exclude_if=lambda v: not v)
    sources: list[str] = Field(default_factory=list, max_length=8)


class Workstream(StrictModel):
    assignment: Assignment | None = Field(default=None, exclude_if=lambda value: value is None)
    title: ShortText
    purpose: ShortText
    proposed_steps: list[ShortText] = Field(min_length=1, max_length=10)
    expected_deliverable: ShortText


class EvidenceNeed(StrictModel):
    question: ShortText
    suggested_source: ShortText
    verification_method: ShortText


class Risk(StrictModel):
    description: ShortText
    mitigation: ShortText


class ExecutionPlan(StrictModel):
    summary: ShortText
    objectives: list[ShortText] = Field(min_length=1, max_length=10)
    assumptions: list[ShortText] = Field(max_length=15)
    clarifying_questions: list[ShortText] = Field(max_length=10)
    workstreams: list[Workstream] = Field(min_length=1, max_length=8)
    evidence_needs: list[EvidenceNeed] = Field(max_length=15)
    risks: list[Risk] = Field(max_length=10)
    next_steps: list[ShortText] = Field(min_length=1, max_length=10)


class TokenUsage(StrictModel):
    # Missing provider metadata stays unknown, rather than being reported as zero.
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    thought_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class PlanResponse(StrictModel):
    request_id: str
    status: Literal["proposed"] = "proposed"
    plan: ExecutionPlan
    usage: TokenUsage
