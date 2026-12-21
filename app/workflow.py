"""Single-process LangGraph checkpoint for a validated Consultant proposal."""

from threading import Lock
from time import perf_counter
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from app.schemas import PlanResponse
from app.tasks import Review, ReviewConflict, Task, Verify, apply_review, execute, proposals, verify_number
from app.research import SearchBudget
from app import documents, insights
from app.consultant import ConsultantAgent


class State(TypedDict):
    planning: dict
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
        task.result = insights.analyze(state["workspace"], task.insights, passages)
        task.duration_ms = round((perf_counter() - start) * 1000)
        if task.result.themes:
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
            budget.run(task)
            if task.status == "completed" and task.task_id in needed:
                task.verification = "pending"
    return {"tasks": [t.model_dump(mode="json") for t in tasks]}


def after_search(state: State) -> str:
    return "verify" if any(t["verification"] == "pending" for t in state["tasks"]) else "data"


def data_node(state: State) -> dict:
    tasks = execute([Task.model_validate(t) for t in state["tasks"]])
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
graph = builder.compile(checkpointer=InMemorySaver())
workflow_lock = Lock()


def config(workflow_id: str) -> dict:
    return {"configurable": {"thread_id": workflow_id}}


def snapshot(workflow_id: str, state: dict) -> dict:
    return {
        "workflow_id": workflow_id,
        "feedback_context": state["feedback_context"],
        "workspace_id": state["workspace"],
        "version": state["version"],
        "status": ("finished" if state["finished"] else
                   "awaiting_verification" if after_search(state) == "verify" else "awaiting_review"),
        "tasks": [Task.model_validate(t).public() for t in state["tasks"]],
    }


def start(proposal: PlanResponse, workspace: str | None = None) -> dict:
    # Only compact tasks enter checkpoint storage. Keep credentials and case text out.
    tasks = proposals(proposal.plan.workstreams)
    with workflow_lock, tracing_context(enabled=False):
        revision = documents.stats(workspace)["revision"] if workspace else None
        state = graph.invoke(
            {"tasks": [t.model_dump() for t in tasks], "version": 1, "finished": False,
             "workspace": workspace, "revision": revision, "feedback_context": [],
             "planning": proposal.plan.model_dump(include={
                 "summary", "objectives", "assumptions", "risks", "evidence_needs",
                 "clarifying_questions"})},
            config(proposal.request_id),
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
            state = graph.invoke(Command(resume=[t.model_dump(mode="json") for t in tasks]), cfg)
        return snapshot(workflow_id, state)
