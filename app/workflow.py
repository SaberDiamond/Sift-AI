"""Single-process LangGraph checkpoint for a validated Consultant proposal."""

from threading import Lock
from time import perf_counter
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from app.schemas import PlanResponse
from app.tasks import Review, ReviewConflict, Task, Verify, apply_review, execute, proposals, verify_number
from app.research import SearchBudget
from app import companies, documents, insights, preferences, storage
from app.consultant import ConsultantAgent


class State(TypedDict):
    workflow_id: str
    planning: dict
    settings: dict
    case_id: str
    brief: dict
    feedback_context: list[dict]
    workspace: str | None
    revision: int | None
    version: int
    tasks: list[dict]
    finished: bool


def review_node(state: State) -> dict:
    # No side effects before interrupt: LangGraph restarts this node on resume.
    reviewed = interrupt({"version": state["version"]})
    return {"tasks": reviewed, "version": state["version"] + 1}


def route(state: State) -> str:
    return "review" if any(t["status"] == "proposed" for t in state["tasks"]) else "documents"


def document_node(state: State) -> dict:
    tasks = [Task.model_validate(t) for t in state["tasks"]]
    needed = {ref for t in tasks if t.status == "approved" and t.calculation for ref in t.dependencies}
    for task in tasks:
        if task.status != "approved" or not task.document:
            continue
        storage.log(state["workflow_id"], "execution", task_id=task.task_id, agent="document", outcome="started")
        task.result = documents.retrieve(state["workspace"], task.document)
        task.duration_ms = round(task.result.duration_ms)
        if not task.result.findings:
            task.status, task.error = "failed", "no_evidence"
        else:
            task.status = "completed"
            if task.task_id in needed:
                task.verification = "pending"
    return {"tasks": [t.model_dump(mode="json") for t in tasks]}


def insights_node(state: State) -> dict:
    tasks = [Task.model_validate(t) for t in state["tasks"]]
    by_id = {t.task_id: t for t in tasks}
    context = []
    for task in tasks:
        if task.status != "approved" or not task.insights:
            continue
        passages = []
        if task.insights.document_task:
            source = by_id[task.insights.document_task]
            if source.status != "completed" or not source.document:
                task.status, task.error = "skipped", "dependency_failed"
                continue
            passages = source.result.findings
        start = perf_counter()
        storage.log(state["workflow_id"], "execution", task_id=task.task_id, agent="customer_insights", outcome="started")
        task.result = insights.analyze(state["workspace"], task.insights, passages)
        task.duration_ms = round((perf_counter() - start) * 1000)
        if task.result.themes or (task.insights.retain_unmatched and
                len(task.result.excluded) < len(task.insights.records) + len(passages)):
            task.status = "completed"
            context.extend(ConsultantAgent.feedback_context(task.task_id, task.result))
        else:
            task.status, task.error = "failed", "no_evidence"
    return {"tasks": [t.model_dump(mode="json") for t in tasks], "feedback_context": context}


def research_node(state: State) -> dict:
    tasks = [Task.model_validate(t) for t in state["tasks"]]
    needed = {ref for t in tasks if t.status == "approved" for ref in t.dependencies}
    budget = SearchBudget()
    for task in tasks:
        if task.status == "approved" and task.research:
            if task.research.document_task:
                source = next(t for t in tasks if t.task_id == task.research.document_task)
                if source.status != "completed" or not source.document:
                    task.status, task.error = "skipped", "dependency_failed"
                    continue
                task.supporting_chunks = [p.chunk_id for p in source.result.findings]
            storage.log(state["workflow_id"], "execution", task_id=task.task_id, agent="research", outcome="started")
            budget.run(task)
            if task.status == "completed" and task.task_id in needed:
                task.verification = "pending"
    return {"tasks": [t.model_dump(mode="json") for t in tasks]}


def after_search(state: State) -> str:
    return "verify" if any(t["verification"] == "pending" for t in state["tasks"]) else "data"


def data_node(state: State) -> dict:
    def started(tid):
        storage.log(state["workflow_id"], "execution", task_id=tid, agent="data", outcome="started")

    tasks = execute([Task.model_validate(t) for t in state["tasks"]], on_start=started)
    return {"tasks": [t.model_dump(mode="json") for t in tasks], "finished": True}


builder = StateGraph(State)
builder.add_node("review", review_node)
builder.add_node("documents", document_node)
builder.add_node("customer_insights", insights_node)
builder.add_node("research", research_node)
builder.add_node("verify", review_node)
builder.add_node("data", data_node)
builder.add_edge(START, "review")
builder.add_conditional_edges("review", route, {"review": "review", "documents": "documents"})
builder.add_edge("documents", "customer_insights")
builder.add_edge("customer_insights", "research")
for node in ("research", "verify"):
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
        "workspace_id": state["workspace"],
        "version": state["version"],
        "status": ("finished" if state["finished"] else
                   "awaiting_verification" if after_search(state) == "verify" else
                   "awaiting_review" if route(state) == "review" else "interrupted"),
        "tasks": [Task.model_validate(t).public() for t in state["tasks"]],
    }


def start(proposal: PlanResponse, workspace: str | None, case: dict) -> dict:
    # Checkpoint the reviewed brief and configuration, never credentials or the raw chat.
    tasks = proposals(proposal.plan.workstreams)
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
            if workspace:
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


def inspect_or_review(workflow_id: str, review: Review | Verify | None = None) -> dict:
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
            if isinstance(review, Verify):
                tasks = verify_number(tasks, review)
            else:
                if (review.document or review.insights) and not state["workspace"]:
                    raise ReviewConflict("Document and feedback tasks require a workspace.")
                tasks = apply_review(tasks, review)
            key = f"review:{workflow_id}:{review.version}"
            storage.reserve(key, workflow_id, "review")
            prior = {t["task_id"]: t["status"] for t in state["tasks"]}
            state = graph.invoke(Command(resume=[t.model_dump(mode="json") for t in tasks]), cfg,
                                 durability="sync")
            storage.finish(key, {"version": state["version"]})
            for item in state["tasks"]:
                if item["status"] != prior[item["task_id"]] or item["task_id"] == review.task_id:
                    task = Task.model_validate(item).public()
                    ran = prior[task["task_id"]] != task["status"] and task["status"] in ("completed", "failed")
                    storage.log(workflow_id, "task", task_id=task["task_id"], agent=task["capability"],
                                outcome=task["status"], action=review.action if task["task_id"] == review.task_id else None,
                                version=state["version"], duration_ms=task["duration_ms"] if ran else None,
                                embedding_requests=(task["result"] or {}).get("embedding_requests") if ran else None,
                                error=task["error"], model_calls=0, tool_invocations=task["tool_invocations"] if ran else 0,
                                cache_hit=task["cache_hit"] if ran else None)
        return snapshot(workflow_id, state)
