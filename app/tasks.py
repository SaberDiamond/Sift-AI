"""Bounded task contracts and deterministic data calculations."""

import re
from decimal import Decimal
from math import fsum, isfinite
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app import scenario
from app.schemas import ShortText, StrictModel, Workstream
from app.research import Research, ResearchResult
from app.documents import Retrieval, DocumentResult
from app.insights import HYPOTHETICAL, Insights, InsightResult

TaskId = Annotated[str, Field(pattern=r"^t[1-8]$")]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e15, le=1e15)]


class Reference(StrictModel):
    component: Literal["value", "build"] = "value"

    @property
    def evidence_id(self):
        return f"{self.task_id}.{self.component}"

    task_id: TaskId


class Calculation(StrictModel):
    capability: Literal["data"]
    operation: Literal["sum", "mean", "multiply", "subtract", "expected_net_arr", "ratio", "roi_percent"]
    inputs: list[Number | Reference] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_arity(self) -> Self:
        if self.operation == "expected_net_arr" and (
                len(self.inputs) != 1 or not isinstance(self.inputs[0], Reference) or self.inputs[0].component != "value"):
            raise ValueError("One source table required")
        if self.operation in ("multiply", "subtract", "ratio", "roi_percent") and len(self.inputs) != 2:
            raise ValueError("Two inputs required")
        return self


def figures(text):
    """Only complete decimal tokens. Normalize standard thousands groups."""
    pattern = r"(?<![\w.+−-])(?<!\d,)-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\w|[.,]\d)"
    choices = {}
    for match in re.finditer(pattern, text):
        # Avoid stripping signs before currency symbols or accounting parentheses.
        if re.search(r"[−+(-]\s*[$€£¥]?\s*$", text[:match.start()]):
            continue
        number = match.group().replace(",", "")
        if re.fullmatch(r"-?[0-9]{1,15}(\.[0-9]{1,12})?", number):
            choices[number] = None
    return list(choices)


def dollar_choices(text):
    """Expand explicit dollar amounts without guessing units for bare figures."""
    choices = {}
    pattern = (r"(?<![\w.+−-])(?:\$|USD\b)\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
               r"(?:\s*(million|billion|thousand|[MKB]))?(?!\w|[.,]\d)")
    for m in re.finditer(pattern, text, re.I):
        if re.search(r"[−+(-]\s*$", text[:m.start()]):
            continue
        literal = m[0]
        amount = re.search(r"[\d,]+(?:\.\d+)?", literal)[0].replace(",", "")
        scale = {"k": 3, "m": 6, "b": 9}.get((m[2] or "").lower()[:1], 0)
        if m[2] and m[2].lower() == "thousand":
            scale = 3
        if len(amount) > 26:
            continue
        number = format(Decimal(amount).scaleb(scale), "f")
        if "." in number:
            number = number.rstrip("0").rstrip(".")
        if re.fullmatch(r"[0-9]{1,15}(\.[0-9]{1,12})?", number):
            choices[number] = literal
    return choices


class ConfirmedCost(StrictModel):
    source_index: int
    number: str


class Task(StrictModel):
    scenario_table: scenario.ReviewedTable | None = Field(default=None, exclude_if=lambda v: v is None)
    comparison: list[scenario.Outcome] = Field(default_factory=list, exclude_if=lambda v: not v)
    build: ConfirmedCost | None = None
    simulated: bool = False
    task_id: TaskId
    approved: bool = False
    limitation: str | None = None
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
    error: Literal["invalid_scenario", "dependency_failed", "invalid_denominator", "numeric_overflow",
                   "search_disabled", "search_failed", "search_timeout", "no_evidence",
                   "budget_exhausted", "execution_failed"] | None = None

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
        return self.model_dump(mode="json") | {
            **({"scenario_assumptions": scenario.ASSUMPTIONS} if self.scenario_table or self.comparison else {}),
            "amount_labels": [dollar_choices(f.evidence) for f in self.result.findings]
                             if self.verification == "pending" and self.document and self.document.cost_feature else [],
            "figure_choices": [list(dollar_choices(f.evidence)) if self.document and self.document.cost_feature
                               else figures(f.evidence) for f in self.result.findings]
                              if self.verification == "pending" else [],
            "tool_invocations": self.search_requests if self.research else int(self.duration_ms is not None),
            "cache_hit": getattr(self.result, "cache_hit", None),
            "dependencies": self.dependencies,
            "capability": ("customer_insights" if self.insights else
                           "document" if self.document else "research" if self.research
                           else "data" if self.calculation else "review_only"),
        }


def proposals(workstreams: list[Workstream], workspace=None) -> list[Task]:
    """Compile only allowlisted operations. Model output never grants approval."""
    tasks = {}
    matrices = {ref for w in workstreams if w.assignment and w.assignment.operation == "expected_net_arr"
                for ref in w.assignment.sources}
    customers = {ref for w in workstreams if w.assignment and w.assignment.operation == "customer_insights"
                 for ref in w.assignment.sources}
    for i, work in enumerate(workstreams, 1):
        task = Task(task_id=f"t{i}", title=work.title, expected_output=work.expected_deliverable)
        tasks[task.task_id] = task
        spec = work.assignment
        if not spec or spec.operation == "unsupported":
            task.limitation = "No supported assignment. Revise or decline this investigation."
            continue
        op = spec.operation
        refs = spec.sources
        if op in ("document", "customer_insights", "build_launch_costs") and not workspace:
            task.limitation = "This investigation needs a linked document workspace."
        elif any(ref not in tasks or ref == task.task_id for ref in refs) or len(set(refs)) != len(refs):
            task.limitation = "Each input must point to a distinct earlier investigation."
        elif op == "build_launch_costs":
            if not refs and spec.metric and len(spec.metric) <= 80 and spec.query:
                task.document = Retrieval(capability="document", query=spec.query, limit=5,
                                          metric=f"{spec.metric} launch cost ($)", cost_feature=spec.metric)
            else:
                task.limitation = "Specify a feature and dollar-denominated source."
        elif op in ("research", "document"):
            if refs or not spec.query or not re.search(r"[^\W_]", spec.query):
                task.limitation = "Provide a search query without dependencies."
            elif op == "document":
                task.document = Retrieval(capability=op, query=spec.query, metric=spec.metric, limit=5,
                                          customer_evidence=task.task_id in customers,
                                          arr_alternatives=spec.alternatives if task.task_id in matrices else [])
            elif sum(bool(t.research) for t in tasks.values()) >= 3:
                task.limitation = "The plan exceeds the search budget."
            else:
                task.research = Research(capability=op, query=spec.query, metric=spec.metric)
        elif op == "customer_insights":
            if len(refs) == 1 and tasks[refs[0]].document:
                task.insights = Insights(capability=op, document_task=refs[0])
            else:
                task.limitation = "Customer analysis needs an earlier document retrieval."
        elif op == "expected_net_arr":
            if len(refs) == 1 and tasks[refs[0]].document and tasks[refs[0]].document.arr_alternatives:
                task.calculation = Calculation(capability="data", operation=op, inputs=[Reference(task_id=refs[0])])
            else:
                task.limitation = "Expected ARR needs a complete financial table."
        elif any(tasks[r].calculation and tasks[r].calculation.operation == "expected_net_arr" for r in refs):
            task.limitation = "A comparison cannot supply a scalar input."
        elif any(tasks[r].document and tasks[r].document.cost_feature for r in refs):
            if op == "sum" and len(refs) == 1:
                task.calculation = Calculation(capability="data", operation="sum", inputs=[
                    Reference(task_id=refs[0], component="build"), Reference(task_id=refs[0])])
            else:
                task.limitation = "Use a separate build plus launch sum for each feature."
        elif not refs or (op in ("multiply", "subtract", "ratio", "roi_percent") and len(refs) != 2) or any(
                not (t.calculation or getattr(t.document or t.research, "metric", None))
                for t in (tasks[r] for r in refs)):
            task.limitation = "Missing financial inputs. Supply earlier metrics with units or revise the calculation."
        else:
            task.calculation = Calculation(capability="data", operation=op,
                                           inputs=[Reference(task_id=r) for r in refs])
    return list(tasks.values())


class RefreshInsights(StrictModel):
    action: Literal["refresh_insights"]
    version: int = Field(strict=True, ge=1)
    task_id: TaskId


class Rebuild(StrictModel):
    action: Literal["rebuild"]
    version: int = Field(strict=True, ge=1)


class PlanApproval(StrictModel):
    action: Literal["approve_plan"]
    version: int = Field(strict=True, ge=1)
    task_ids: list[TaskId] = Field(min_length=1, max_length=8)
    search_ids: list[TaskId]
    embedding_ids: list[TaskId]
    reject_ids: list[TaskId] = Field(default_factory=list, max_length=8)


def approve_plan(tasks: list[Task], review: PlanApproval) -> list[Task]:
    # An explicit partial approval is atomic. Validate the remaining dependency
    # graph and every external operation before resuming the checkpoint.
    for tid in review.reject_ids:
        tasks = apply_review(tasks, Review(version=review.version, action="reject", task_id=tid))
    included = [t for t in tasks if t.status in ("proposed", "approved")]
    if (not any(t.status == "proposed" for t in included)
            or review.task_ids != [t.task_id for t in included]
            or review.search_ids != [t.task_id for t in included if t.research]
            or review.embedding_ids != [t.task_id for t in included if t.document and t.document.hybrid]):
        raise ReviewConflict("Review the current tasks and external operations.")
    for task in included:
        if task.status == "proposed":
            tasks = apply_review(tasks, Review(version=review.version, action="approve", task_id=task.task_id))
    return tasks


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
    action: Literal["verify", "decline", "confirm_scenario"]
    fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    source_index: int | None = Field(default=None, strict=True, ge=0)
    number: str | None = Field(default=None, pattern=r"^-?[0-9]{1,15}(\.[0-9]{1,12})?$")

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if (self.action == "confirm_scenario") != bool(self.fingerprint):
            raise ValueError("Scenario confirmation requires the reviewed table fingerprint")
        if self.action == "verify" and (self.source_index is None or self.number is None):
            raise ValueError("Select an excerpt and number")
        if self.action != "verify" and (self.source_index is not None or self.number is not None):
            raise ValueError("Decline cannot set a value")
        return self


def checked_table(task: Task, *, pending=False):
    if (not task.approved or task.status != "completed" or task.error or not task.document
            or not isinstance(task.result, DocumentResult) or not task.simulated
            or task.verification != ("pending" if pending else "human_verified")):
        raise ValueError("Unconfirmed scenario source")
    index, table = scenario.extract(task.result.findings, task.document.arr_alternatives)
    if index != task.source_index or table != task.scenario_table:
        raise ValueError("Changed scenario evidence")
    return table


def verify_number(tasks: list[Task], decision: Verify) -> list[Task]:
    task = next((t for t in tasks if t.task_id == decision.task_id), None)
    if not task or task.verification != "pending" or not task.result:
        raise ReviewConflict("No pending evidence review for this task.")
    if decision.action == "decline":
        task.verification = "declined"
        return tasks
    if task.scenario_table or decision.action == "confirm_scenario":
        try:
            table = checked_table(task, pending=True)
        except ValueError:
            raise ReviewConflict("Review the current scenario source.") from None
        if table.fingerprint != decision.fingerprint:
            raise ReviewConflict("The scenario confirmation does not match this source.")
        task.verification = "human_verified"
        return tasks
    if decision.source_index >= len(task.result.findings):
        raise ReviewConflict("Unknown source.")
    excerpt = task.result.findings[decision.source_index].evidence
    pair = task.document and task.document.cost_feature
    choices = dollar_choices(excerpt) if pair else figures(excerpt)
    if decision.number not in choices:
        if pair:
            raise ReviewConflict("Select a dollar amount from the cited passage in full dollars.")
        raise ReviewConflict("Number must appear verbatim in the selected excerpt.")
    task.simulated |= bool(getattr(task.result.findings[decision.source_index], "simulated", False)
                          or HYPOTHETICAL.search(excerpt))
    if pair and not task.build:
        task.build = ConfirmedCost(source_index=decision.source_index, number=decision.number)
        return tasks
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
        updated.limitation = None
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
        if task.document and task.document.arr_alternatives and (
                task.document.metric or task.document.cost_feature or task.document.customer_evidence):
            raise ReviewConflict("Keep the scenario table separate from other inputs.")
        for ref in task.dependencies:
            source = by_id[ref]
            if (task.research or task.insights) and not source.document:
                raise ReviewConflict("Only a document task can supply these excerpts.")
            if task.calculation and task.calculation.operation == "expected_net_arr":
                if not source.document or not source.document.arr_alternatives:
                    raise ReviewConflict("Select a scenario source.")
                continue
            if (source.document and source.document.arr_alternatives) or (
                    source.calculation and source.calculation.operation == "expected_net_arr"):
                raise ReviewConflict("A scenario comparison requires a dedicated source.")
            if task.calculation:
                components = [x.component for x in task.calculation.inputs
                              if isinstance(x, Reference) and x.task_id == ref]
                if source.document and source.document.cost_feature:
                    if (components != ["build", "value"] or task.calculation.operation != "sum"
                            or len(task.calculation.inputs) != 2):
                        raise ReviewConflict("Confirm both build and launch inputs for a cost sum.")
                elif "build" in components:
                    raise ReviewConflict("Build requires a paired cost source.")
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
    if not values or any(type(x) not in (float, int) or not isfinite(x) for x in values):
        raise ValueError("Finite numbers required")
    if operation in ("multiply", "subtract"):
        a, b = map(lambda v: Decimal(str(v)), values)
        result = float(a*b if operation == "multiply" else a-b)
        if not isfinite(result):
            raise OverflowError
        return result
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


def run_calculation(task: Task, results: dict[str, Task]) -> None:
    """The scheduler supplies only reviewed, completed dependencies."""
    spec = task.calculation
    if not task.approved or task.status != "approved" or not spec:
        raise ReviewConflict("Data requires an approved calculation.")
    if spec.operation == "expected_net_arr":
        try:
            table = checked_table(results[spec.inputs[0].task_id])
            task.comparison = scenario.compare(table.rows)
            task.simulated, task.status = True, "completed"
        except (ValueError, KeyError):
            task.status, task.error = "failed", "invalid_scenario"
        return
    try:
        values = [(float(results[x.task_id].build.number) if x.component == "build"
                   else results[x.task_id].value) if isinstance(x, Reference) else x
                  for x in spec.inputs]
        task.simulated = any(t.simulated for t in results.values())
        value = calculate(spec.operation, values)
        if not isfinite(value):
            raise OverflowError
        task.value, task.status = value, "completed"
    except ZeroDivisionError:
        task.status, task.error = "failed", "invalid_denominator"
    except (OverflowError, ValueError):
        task.status, task.error = "failed", "numeric_overflow"
