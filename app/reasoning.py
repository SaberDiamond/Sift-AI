"""Opt-in LangGraph continuation for a finished workflow. No tools or credentials in graph state."""

import hashlib
import json
from collections import OrderedDict
from threading import Lock
from time import monotonic
from typing import Literal, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import Field, StrictBool, model_validator

from app import decision, preferences, workflow, storage
from app.insights import HYPOTHETICAL
from app.providers import ProviderError
from app.reasoning_contracts import (
    CUSTOMER, RESEARCH, CustomerReview, ResearchReview, Strategy, validation_details,
    MAX_DIAGNOSTICS, VALIDATOR_REVISION,
)
from app.schemas import StrictModel, TokenUsage
from app.tasks import ReviewConflict, Task, TaskId
from app.usage import estimate


class Approval(StrictModel):
    allow_evidence_summary: StrictBool = False
    case_simulation: StrictBool = False
    version: int = Field(strict=True, ge=1)
    approve_evidence_synthesis: StrictBool
    specialist_tasks: list[TaskId] = Field(max_length=3)
    allow_feedback_transfer: StrictBool = False

    @model_validator(mode="after")
    def authorized(self):
        if not self.approve_evidence_synthesis or len(set(self.specialist_tasks)) != len(self.specialist_tasks):
            raise ValueError("Explicit approval and unique tasks required")
        return self


class RunState(TypedDict):
    interpretations: dict[str, CustomerReview | ResearchReview]
    strategy: Strategy | None


class Event(StrictModel):
    agent: Literal["research", "customer_insights", "consultant"]
    task_id: TaskId | None
    outcome: Literal["success", "provider_error", "invalid_output"]
    duration_ms: int
    cache_hit: bool
    model_calls: Literal[0, 1]
    tool_invocations: Literal[0]
    usage: TokenUsage
    estimated_cost_usd: float | None
    provider_http_status: int | None = None
    provider_category: str | None = None
    validation_path: str | None = None
    validation_reason: str | None = None
    validation_count: int | None = None
    validation_errors: list[dict[str, str]] | None = Field(default=None, max_length=MAX_DIAGNOSTICS)
    contract_revision: str | None = None


class ReasoningResult(StrictModel):
    fallback: bool = False
    delivery_key: str | None = None
    request_id: str
    interpretations: dict[TaskId, CustomerReview | ResearchReview]
    feedback_references: dict[TaskId, dict[str, str]]
    strategy: Strategy | None
    brief: decision.DecisionBrief
    events: list[Event] = Field(max_length=4)
    model_calls: int = Field(ge=0, le=4)


class ReasoningErrorResponse(StrictModel):
    error: Literal["reasoning_failed"]
    events: list[Event]


class ReasoningFailed(Exception):
    def __init__(self, events, request_id):
        self.request_id = request_id
        self.events = events
        super().__init__("Reasoning unavailable")


# One local reviewer. Serialize reasoning separately so status reads remain available.
reasoning_lock = Lock()
cache = OrderedDict()


def read_state(wid, approval):
    with workflow.workflow_lock:
        state = workflow.current_state(workflow.config(wid)).values
        if not state["finished"] or state["version"] != approval.version:
            raise ReviewConflict("Finish reviews and refresh the workflow version.")
        return state, decision.catalog(wid, state)


def inputs_for(task, pool, approval):
    if not task or not task.approved or task.status != "completed" or task.error:
        raise ReviewConflict("Only approved completed investigations are eligible.")
    if task.research:
        sources = {k: v.model_dump() for k, v in pool.evidence.items()
                   if v.task_id == task.task_id and v.kind == "unverified_search"}
        if sources:
            return sources
    if task.insights and approval.allow_feedback_transfer:
        records = {f"r{i}": {"origin": r.origin, "text": r.text, "reference": r.record_id}
                   for i, r in enumerate(task.insights.records)
                   if r.origin in ("direct", "note") and not HYPOTHETICAL.search(r.text)}
        for key, item in pool.evidence.items():
            if item.task_id == task.insights.document_task and item.kind == "document":
                records[key] = dict(origin="document", text=item.detail, reference=key)
        if records:
            return records
    raise ReviewConflict("Missing eligible sources or explicit feedback transfer approval.")


def check_refs(keys, allowed):
    if len(keys) != len(set(keys)) or not set(keys) <= set(allowed):
        raise ValueError("Invalid citation")


def validate_specialist(result, sources):
    if isinstance(result, ResearchReview):
        keys = [a.source_id for a in result.assessments]
        check_refs(keys, sources)
        if len(keys) != len(sources):
            raise ValueError("Incomplete review")
        for conflict in result.contradictions:
            check_refs(conflict.sources, sources)
    else:
        for theme in result.themes:
            check_refs(theme.supporting + theme.opposing + theme.complementary, sources)


def add_interpretation(task, result, sources, pool):
    items = pool.evidence
    if isinstance(result, ResearchReview):
        for conflict in result.contradictions:
            for key in conflict.sources:
                items[key].conflict = True
        return
    mixed = {c.reference for theme in task.result.themes if theme.mixed_signals for c in theme.evidence}
    mixed.update(sources[k]["reference"] for theme in result.themes if theme.opposing
                 for k in theme.supporting + theme.opposing)
    for i, theme in enumerate(result.themes):
        refs = [sources[k] for k in theme.supporting]
        count = sum(r["origin"] == "direct" for r in refs)
        conflict = bool(theme.opposing) or any(r["reference"] in mixed for r in refs)
        trace = []
        for key in theme.supporting + theme.opposing:
            row = sources[key]
            if row["origin"] == "document":
                trace.extend(items[key].sources)
                conflict |= items[key].conflict
            else:
                trace.append(f'{row["origin"]} | {task.insights.dataset} | {row["reference"]}')
        complementary = []
        for key in theme.complementary:
            row = sources[key]
            if row["origin"] == "document":
                complementary.extend(items[key].sources)
            else:
                complementary.append(f'{row["origin"]} | {task.insights.dataset} | {row["reference"]}')
        items[f"{task.task_id}.semantic{i}"] = decision.Evidence(
            complementary_sources=complementary,
            task_id=task.task_id, kind="feedback" if count else "note", qualified=bool(count),
            conflict=conflict, sources=trace, supporting_direct_records=count,
            detail=f"Interpreted need — {theme.need}. Supporting direct records: {count}.")
        if theme.opposing:
            affected = {sources[k]["reference"] for k in theme.supporting + theme.opposing}
            for j, local in enumerate(task.result.themes):
                if any(c.reference in affected for c in local.evidence):
                    items[f"{task.task_id}.theme{j}"].conflict = True


def run(wid, approval, runtime):
    with reasoning_lock, tracing_context(enabled=False):
        state, pool = read_state(wid, approval)
        tasks = {t.task_id: t for t in map(Task.model_validate, state["tasks"])}
        batches = {k: inputs_for(tasks.get(k), pool, approval) for k in approval.specialist_tasks}
        if not approval.allow_feedback_transfer and any(t.insights and t.approved and
                t.status == "completed" for t in tasks.values()):
            raise ReviewConflict("Synthesis includes feedback. Explicit transfer approval required.")
        if runtime.model != state["settings"]["model"]:
            raise ReviewConflict("Workflow model changed. Start a new case.")
        basis = preferences.digest(pool.model_dump())
        delivery = None
        if approval.allow_evidence_summary:
            delivery = preferences.digest([wid, basis, approval.model_dump()])
            for saved in storage.decision_history(wid, pool):
                body = saved["result"]
                if body and body.get("delivery_key") == delivery:
                    return ReasoningResult.model_validate(body).model_copy(update={"events": [], "model_calls": 0})
        try:
            result = execute(wid, approval, runtime, state["planning"], pool, tasks, batches, state["settings"])
        except ReasoningFailed as exc:
            if not approval.allow_evidence_summary or exc.events[-1]["agent"] != "consultant":
                raise
            # Discard model interpretations. Rebuild from the original approved
            # checkpoint and reject any change since the authorization.
            _, verified = read_state(wid, approval)
            if preferences.digest(verified.model_dump()) != basis:
                raise ReviewConflict("Evidence changed before delivery.") from None
            if approval.case_simulation:
                verified = verified.for_simulation(synthesis=True)
            brief = decision.evidence_summary(verified, state["planning"]["objectives"][0])
            result = ReasoningResult(brief=brief, fallback=True, strategy=None, interpretations={},
                feedback_references={}, events=exc.events, request_id=exc.request_id,
                model_calls=sum(e["model_calls"] for e in exc.events))
        result.delivery_key = delivery
        storage.save_decision(wid, "reasoning", basis, result)
        return result


def execute(wid, approval, runtime, plan, pool, tasks, batches, settings):
    events = []
    original = pool.model_dump()
    if approval.case_simulation:
        pool = pool.for_simulation(synthesis=True)
    request_id = str(uuid4())

    def fresh():
        if read_state(wid, approval)[1].model_dump() != original:
            raise ReviewConflict("Evidence expired. Refresh before reasoning.")

    def ask(agent, tid, prompt, payload, schema, validate):
        fresh()
        started = monotonic()
        prompt += "\n" + preferences.POLICY
        payload["preferences"] = settings["effective"][agent]
        data = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        key = (wid, approval.version, runtime.model, tid, settings["hashes"][agent],
               prompt, hashlib.sha256(data.encode()).hexdigest())
        # Fingerprint the static contract only. Preferences and evidence are in data.
        revision = preferences.digest([VALIDATOR_REVISION, schema.model_json_schema(), prompt])[:16]
        persistent_key = "reason:" + preferences.digest(key)
        saved = None if key in cache else storage.read(persistent_key)
        hit = key in cache or saved is not None
        if not hit:
            storage.reserve(persistent_key, wid, agent)
        usage = TokenUsage(input_tokens=0, output_tokens=0, total_tokens=0) if hit else TokenUsage()
        resolving = False
        diagnostics = {}
        outcome = "success"
        try:
            if hit:
                data_cached = cache[key].model_dump() if key in cache else saved
                result = schema.model_validate(data_cached, strict=True)
            else:
                response = runtime.agent.provider.generate_structured(
                    instruction=prompt, context_json=data, schema=schema)
                usage = response.usage
                result = schema.model_validate_json(response.text, strict=True)
            resolving = True
            validate(result)
        except ProviderError as exc:
            diagnostics = dict(provider_http_status=exc.status, provider_category=exc.category)
            outcome = "provider_error"
        except ValueError as exc:
            diagnostics = validation_details(exc, resolving=resolving)
            outcome = "invalid_output"
        duration = round((monotonic() - started) * 1000)
        event = dict(agent=agent, task_id=tid, cache_hit=hit, duration_ms=duration,
                     outcome=outcome, contract_revision=revision, **diagnostics)
        runtime.logger.record(request_id=request_id, model=runtime.model, usage=usage, **event)
        events.append(dict(**event, usage=usage.model_dump(), model_calls=int(not hit),
                           estimated_cost_usd=0 if hit else estimate(usage), tool_invocations=0))
        storage.log(wid, "reasoning", **events[-1])
        if outcome != "success":
            if not hit:
                storage.failed(persistent_key)
            raise ReasoningFailed(events, request_id)
        if not hit:
            storage.finish(persistent_key, result.model_dump())
        cache[key] = result
        if len(cache) > 128:
            cache.popitem(last=False)
        return result

    def interpret(_state):
        results = {}
        for tid, sources in batches.items():
            task = tasks[tid]
            agent, prompt, schema = (("research", RESEARCH, ResearchReview) if task.research else
                                     ("customer_insights", CUSTOMER, CustomerReview))
            context = sources if task.research else {
                k: {"origin": v["origin"], "text": v["text"]} for k, v in sources.items()}
            payload = dict(objectives=plan["objectives"], assignment=task.title, sources=context)
            results[tid] = ask(agent, tid, prompt, payload, schema,
                               lambda result: validate_specialist(result, sources))
        return {"interpretations": results}

    def synthesize(state):
        for tid, result in state["interpretations"].items():
            add_interpretation(tasks[tid], result, batches[tid], pool)
        for item in pool.evidence.values():
            if item.kind in ("verified_number", "calculation"):
                item.conflict |= any(pool.evidence[k].conflict for k in item.sources)
        return {"strategy": runtime.agent.synthesize(ask, plan, pool, state["interpretations"])}

    graph = StateGraph(RunState)
    graph.add_node("specialists", interpret)
    graph.add_node("consultant", synthesize)
    graph.add_edge(START, "specialists")
    graph.add_edge("specialists", "consultant")
    graph.add_edge("consultant", END)
    output = graph.compile().invoke({"interpretations": {}, "strategy": None})
    fresh()
    strategy = output["strategy"]
    brief = decision.synthesize(pool, plan, runtime.agent.comparison(strategy, pool), estimator="model")
    if strategy:
        covered = {ref for o in strategy.options for ref in o.support + o.counterevidence}
        for entry in strategy.deferred:
            covered.add(entry.evidence_id)
            brief.text += f"\nDeferred [{entry.evidence_id}] — {entry.reason}"
        for key, item in pool.evidence.items():
            if item.kind == "feedback" and key not in covered:
                gap = f"Review unaddressed feedback [{key}] before deciding."
                brief.gaps.append(gap)
                brief.text += "\n" + gap
        brief.investigations.insert(0, strategy.next_investigation)
        brief.risks.append(strategy.uncertainty)
        brief.text += (f"\nChallenge — {strategy.assumption_challenge}\nUncertainty — {strategy.uncertainty}"
                       f"\nNext — {strategy.next_investigation}")
        for option in strategy.options:
            if any(a.option.option_id == option.option_id for a in brief.recommendations):
                for ref in option.support:
                    if summary := pool.evidence[ref].financial_summary:
                        brief.text += f"\n[{ref}] {summary}"
                brief.risks.append(f"{option.title} — {option.risk}")
                brief.text += f"\n{option.title} — {option.rationale} Risk — {option.risk}"
    references = {tid: {key: row["reference"] for key, row in rows.items()}
                  for tid, rows in batches.items() if tasks[tid].insights}
    return ReasoningResult(**output, brief=brief, feedback_references=references, events=events,
                           request_id=request_id, model_calls=sum(e["model_calls"] for e in events))
