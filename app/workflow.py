"""Single-process LangGraph checkpoint for a validated Consultant proposal."""

import re
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from threading import Lock
from time import perf_counter
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from app.schemas import PlanResponse
from app.tasks import RefreshInsights, Rebuild, PlanApproval, approve_plan, Review, ReviewConflict, Task, Verify, apply_review, proposals, run_calculation, verify_number
from app.research import SearchBudget
from app import companies, documents, insights, planning, preferences, storage
from app.consultant import ConsultantAgent


class State(TypedDict):
    workflow_id: str
    planning: dict
    settings: dict
    case_id: str
    brief: dict
    revised_workstreams: list[dict]
    feedback_context: list[dict]
    workspace: str | None
    revision: int | None
    version: int
    tasks: list[dict]
    finished: bool


def review_node(state: State) -> dict:
    # No side effects before interrupt: LangGraph restarts this node on resume.
    reviewed = interrupt({"version": state["version"]})
    if isinstance(reviewed, dict):
        return {"tasks": reviewed["tasks"], "revised_workstreams": reviewed["workstreams"],
                "version": state["version"] + 1}
    return {"tasks": reviewed, "version": state["version"] + 1}


def route(state: State) -> str:
    return "review" if any(t["status"] == "proposed" for t in state["tasks"]) else "specialists"


def execution_event(state: State, task: Task, outcome: str):
    storage.log(state["workflow_id"], "execution", task_id=task.task_id,
                agent=task.public()["capability"], version=state["version"], outcome=outcome)


def run_specialist(state: State, task: Task, sources: dict[str, Task],
                   budget: SearchBudget, needs_number: bool) -> Task:
    # Each worker owns its task copy. Published dependencies are read-only.
    execution_event(state, task, "started")
    start = perf_counter()
    try:
        if task.calculation:
            run_calculation(task, sources)
        elif task.document:
            task.result = documents.retrieve(state["workspace"], task.document)
            # Annotate this workflow only. Cached passages may be reused by other cases.
            brief = state.get("brief", {})
            context = [brief.get("problem", ""), *brief.get("constraints", []),
                       *brief.get("available_evidence", []), *brief.get("assumptions", [])]
            scope = (r"(?:costs?|financials?|projections?|forecasts?)" if task.document.cost_feature
                     else r"(?:interviews?|surveys?|feedback|customer evidence)")
            simulated = any(re.search(
                rf"\b(?:simulated|synthetic|fictional)\s+(?:customer )?{scope}\b|"
                rf"\b{scope}\s+(?:is|are)\s+(?:simulated|synthetic|fictional)\b", s, re.I)
                for s in context)
            for passage in task.result.findings:
                if ((simulated and (task.document.cost_feature or task.document.customer_evidence))
                        or task.document.cost_feature and re.search(
                        r"\b(projected|estimates?|estimated|projections?|forecasts?)\b", passage.evidence, re.I)):
                    passage.simulated = True
            task.status = "completed" if task.result.findings else "failed"
        else:
            passages = next(iter(sources.values())).result.findings if sources else []
            if task.research:
                task.supporting_chunks = [p.chunk_id for p in passages]
                budget.run(task)
            else:
                spec = task.insights
                task.result = insights.analyze(state["workspace"], spec, passages)
                unmatched = spec.retain_unmatched and len(task.result.excluded) < len(spec.records) + len(passages)
                task.status = "completed" if task.result.themes or task.result.simulated_themes or unmatched else "failed"
        if task.status == "failed" and not task.error:
            task.error = "no_evidence"
        if task.document and task.document.arr_alternatives and task.status == "completed":
            from app import scenario
            task.simulated = True
            try:
                task.source_index, task.scenario_table = scenario.extract(
                    task.result.findings, task.document.arr_alternatives)
            except ValueError:
                task.status, task.error = "failed", "invalid_scenario"
        if needs_number and task.status == "completed":
            task.verification = "pending"
    except Exception:
        # Never leak tool exceptions or retry a possibly completed external call.
        task.result = task.value = None
        task.status, task.error = "failed", "execution_failed"
    if task.duration_ms is None:
        task.duration_ms = round((perf_counter() - start) * 1000)
    execution_event(state, task, task.status)
    return task


def schedule(state: State) -> dict:
    tasks = {t["task_id"]: Task.model_validate(t) for t in state["tasks"]}
    pending = [t for t in tasks.values() if t.status == "approved"]
    if any(t.status == "proposed" for t in tasks.values()) or any(
            not t.approved or t.public()["capability"] == "review_only" for t in pending):
        raise ReviewConflict("Complete task review before execution.")
    needed = {ref for task in pending if task.calculation for ref in task.dependencies}
    for task in pending:
        execution_event(state, task, "waiting")

    # The review lock and committed version reservation span dispatch and join.
    # Never enqueue beyond capacity. One search at a time owns the shared budget.
    budget = SearchBudget()
    running = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        while pending or running:
            for task in pending.copy():
                if len(running) == 2:
                    break
                if task.research and any(t.research for t in running.values()):
                    continue
                sources = {ref: tasks[ref] for ref in task.dependencies}
                if any(s.status == "approved" or (task.calculation and s.verification == "pending")
                       for s in sources.values()):
                    continue
                pending.remove(task)
                if any(not s.approved or s.status != "completed" or
                       (task.calculation and not s.calculation and s.verification != "human_verified") or
                       (not task.calculation and not s.document) for s in sources.values()):
                    task.status, task.error = "skipped", "dependency_failed"
                    execution_event(state, task, "skipped")
                    continue
                verify = task.task_id in needed and not task.calculation
                job = pool.submit(run_specialist, state, task.model_copy(deep=True), sources, budget, verify)
                running[job] = task
            if not running:
                if pending and not any(t.verification == "pending" for t in tasks.values()):
                    raise ReviewConflict("Unresolved task dependencies.")
                break
            for job in wait(running, return_when=FIRST_COMPLETED).done:
                original = running.pop(job)
                tasks[original.task_id] = job.result()

    # Single checkpoint writer, original plan order regardless of completion order.
    context = []
    for task in tasks.values():
        if task.insights and task.status == "completed":
            context.extend(ConsultantAgent.feedback_context(task.task_id, task.result))
    return {"tasks": [t.model_dump(mode="json") for t in tasks.values()], "feedback_context": context}


def after_search(state: State) -> str:
    return "verify" if any(t["verification"] == "pending" for t in state["tasks"]) else "data"


def data_node(state: State) -> dict:
    # Only calculations deferred for human verification can remain.
    updates = schedule(state) if any(t["status"] == "approved" for t in state["tasks"]) else {}
    return updates | {"finished": True}


builder = StateGraph(State)
builder.add_node("review", review_node)
builder.add_node("specialists", schedule)
builder.add_node("verify", review_node)
builder.add_node("data", data_node)
builder.add_edge(START, "review")
builder.add_conditional_edges("review", route, {"review": "review", "specialists": "specialists"})
for node in ("specialists", "verify"):
    builder.add_conditional_edges(node, after_search, {"verify": "verify", "data": "data"})
builder.add_edge("data", END)
graph = builder.compile(checkpointer=storage.SQLiteSaver("workflow"))
workflow_lock = Lock()


def config(workflow_id: str) -> dict:
    return {"configurable": {"thread_id": workflow_id}}


def snapshot(workflow_id: str, state: dict) -> dict:
    return {
        "workflow_id": workflow_id,
        "case_id": state["case_id"],
        "brief": state["brief"],
        "configuration_hash": state["settings"]["configuration_hash"],
        "feedback_context": state["feedback_context"],
        "revised_workstreams": state.get("revised_workstreams"),
        "workspace_id": state["workspace"],
        "version": state["version"],
        "status": ("finished" if state["finished"] else
                   "awaiting_verification" if after_search(state) == "verify" else
                   "awaiting_review" if route(state) == "review" else "interrupted"),
        "tasks": [Task.model_validate(t).public() for t in state["tasks"]],
    }


def start(proposal: PlanResponse, workspace: str | None, case: dict) -> dict:
    # Checkpoint the reviewed brief and configuration, never credentials or the raw chat.
    tasks = proposals(proposal.plan.workstreams, workspace)
    with workflow_lock, tracing_context(enabled=False):
        existing = graph.get_state(config(proposal.request_id)).values
        if existing:
            if existing["workspace"] != workspace:
                raise ReviewConflict("This plan is already bound to a different workspace.")
            return snapshot(proposal.request_id, current_state(config(proposal.request_id)).values)
        revision = documents.stats(workspace)["revision"] if workspace else None
        preferences.persist(proposal.request_id, case["settings"])
        brief = case["brief"]
        planning = proposal.plan.model_dump(include={
            "summary", "risks", "evidence_needs", "clarifying_questions"})
        if case.get("company"):
            planning.update(companies.context(case["company"]))
            if workspace and workspace == case["company"]["workspace_id"]:
                planning["company_document_version"] = case["company"]["version"]
        planning.update(objectives=[brief["primary_objective"], *brief["secondary_objectives"]],
                        constraints=brief["constraints"], success_criteria=brief["success_criteria"],
                        assumptions=list(dict.fromkeys(brief["assumptions"] + proposal.plan.assumptions)))
        state = graph.invoke(
            {"workflow_id": proposal.request_id, "tasks": [t.model_dump() for t in tasks], "version": 1, "finished": False,
             "workspace": workspace, "revision": revision, "feedback_context": [],
             "settings": case["settings"], "case_id": case["case_id"], "brief": brief,
             "planning": planning},
            config(proposal.request_id), durability="sync",
        )
    return snapshot(proposal.request_id, state)


def current_state(cfg):
    checkpoint = graph.get_state(cfg)
    state = checkpoint.values
    if not state:
        raise KeyError("Unknown workflow")
    if state["workspace"] and documents.stats(state["workspace"])["revision"] != state["revision"]:
        raise ReviewConflict("Workspace changed. Start a new workflow for current evidence.")
    return checkpoint


def refresh_insights(workflow_id: str, request: RefreshInsights) -> dict:
    """Append one checkpoint for a dedicated, previously approved local feedback pair."""
    with workflow_lock, tracing_context(enabled=False):
        cfg = config(workflow_id)
        state = current_state(cfg).values
        if not state["finished"] or state["version"] != request.version or not state["workspace"]:
            raise ReviewConflict("Refresh the completed workflow before updating insights.")
        tasks = {t.task_id: t for t in map(Task.model_validate, state["tasks"])}
        target = tasks.get(request.task_id)
        source = tasks.get(target.insights.document_task) if target and target.insights else None
        if (not source or not source.document or not source.document.customer_evidence
                or source.document.hybrid or source.document.metric or source.document.cost_feature
                or any(not t.approved or t.status != "completed" or t.error for t in (source, target))
                or target.result.source_filter is not None
                or any(t is not target and set(t.dependencies) & {source.task_id, target.task_id}
                       for t in tasks.values())):
            raise ReviewConflict("Only an older dedicated local customer retrieval can be refreshed.")
        key = f"refresh:{workflow_id}:{request.version}"
        storage.reserve(key, workflow_id, "review")
        try:
            updated = dict(state, version=request.version + 1)
            for task in (source, target):
                task.result = task.duration_ms = None
                task.status = "approved"
                run_specialist(updated, task, {ref: tasks[ref] for ref in task.dependencies},
                               SearchBudget(), False)
                if task.status != "completed":
                    raise ReviewConflict("No usable refreshed feedback. Original results retained.")
            context = [item for t in tasks.values() if t.insights and t.status == "completed"
                       for item in ConsultantAgent.feedback_context(t.task_id, t.result)]
            # Preserve every other saved row verbatim, including historical task metadata.
            replacements = {t.task_id: t.model_dump(mode="json") for t in (source, target)}
            rows = [replacements.get(row["task_id"], row) for row in state["tasks"]]
            graph.update_state(cfg, dict(tasks=rows, feedback_context=context,
                                         version=updated["version"]), as_node="data")
            storage.finish(key, {"version": updated["version"]})
        except ReviewConflict:
            # A known local failure before a checkpoint does not lock the saved case.
            storage.failed(key)
            raise
        except Exception:
            storage.interrupt_review(key)
            raise
        storage.log(workflow_id, "review", action="refresh_insights", outcome="completed",
                    task_id=target.task_id, version=updated["version"], model_calls=0, tool_invocations=2)
        return snapshot(workflow_id, current_state(cfg).values)


def inspect_or_review(workflow_id: str, review: Review | Verify | PlanApproval | Rebuild | None = None) -> dict:
    # Serialize version checks and resume so duplicate submissions cannot run twice.
    with workflow_lock, tracing_context(enabled=False):
        cfg = config(workflow_id)
        checkpoint = current_state(cfg)
        state = checkpoint.values
        if review is not None:
            if state["finished"] or review.version != state["version"] or not checkpoint.interrupts:
                raise ReviewConflict("This review is stale or closed. Refresh the workflow.")
            # Validate before consuming the interrupt. Never accept task state from HTTP.
            tasks = [Task.model_validate(t) for t in state["tasks"]]
            batch = isinstance(review, PlanApproval)
            rebuild = isinstance(review, Rebuild)
            if rebuild:
                if state["version"] != 1 or any(t.approved or t.status != "proposed" for t in tasks):
                    raise ReviewConflict("Only an untouched proposal can be rebuilt.")
                saved = storage.read("plan:" + state["case_id"])
                if not saved or saved["request_id"] != workflow_id:
                    raise ReviewConflict("The original proposal is unavailable.")
                revised = planning.normalize(PlanResponse.model_validate(saved).plan, state["brief"])
                tasks = proposals(revised.workstreams, state["workspace"])
                if not tasks or any(t.limitation for t in tasks):
                    raise ReviewConflict("The proposal still needs manual review.")
            elif batch:
                tasks = approve_plan(tasks, review)
            elif isinstance(review, Verify):
                tasks = verify_number(tasks, review)
            else:
                if (review.document or review.insights) and not state["workspace"]:
                    raise ReviewConflict("Document and feedback tasks require a workspace.")
                tasks = apply_review(tasks, review)
            key = f"review:{workflow_id}:{review.version}"
            storage.reserve(key, workflow_id, "review")
            prior = {t["task_id"]: t["status"] for t in state["tasks"]}
            try:
                resume = [t.model_dump(mode="json") for t in tasks]
                if rebuild:
                    resume = {"tasks": resume, "workstreams": revised.model_dump()["workstreams"]}
                state = graph.invoke(Command(resume=resume), cfg, durability="sync")
                storage.finish(key, {"version": state["version"]})
            except Exception:
                storage.interrupt_review(key)
                raise
            if rebuild:
                storage.log(workflow_id, "review", action="rebuild", outcome="awaiting_review",
                            version=state["version"], model_calls=0, tool_invocations=0)
                return snapshot(workflow_id, state)
            for item in state["tasks"]:
                if item["status"] != prior[item["task_id"]] or (not batch and item["task_id"] == review.task_id):
                    task = Task.model_validate(item).public()
                    ran = prior[task["task_id"]] != task["status"] and task["status"] in ("completed", "failed")
                    storage.log(workflow_id, "task", task_id=task["task_id"], agent=task["capability"],
                                outcome=task["status"], action=review.action if batch or task["task_id"] == review.task_id else None,
                                version=state["version"], duration_ms=task["duration_ms"] if ran else None,
                                embedding_requests=(task["result"] or {}).get("embedding_requests") if ran else None,
                                error=task["error"], model_calls=0, tool_invocations=task["tool_invocations"] if ran else 0,
                                cache_hit=task["cache_hit"] if ran else None)
        return snapshot(workflow_id, state)
