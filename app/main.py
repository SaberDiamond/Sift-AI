"""Local HTTP entry point and dependency wiring."""

from dataclasses import dataclass
from time import monotonic
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.config import ConfigurationError, REPOSITORY_ROOT, load_settings
from app.consultant import ConsultantAgent, InvalidPlanError
from app.providers import GeminiProvider, ProviderError
from app.schemas import PlanRequest, PlanResponse, TokenUsage
from app.usage import UsageLogger, UsageLogError
from app import workflow, documents, decision
from langsmith import tracing_context
from app.tasks import Review, ReviewConflict, Verify

app = FastAPI(title="Sift-AI", version="0.1.0")
usage_logger = UsageLogger(REPOSITORY_ROOT / "logs")


@dataclass(frozen=True)
class ConsultantRuntime:
    agent: ConsultantAgent
    model: str
    logger: UsageLogger


def get_runtime() -> ConsultantRuntime:
    settings = load_settings()
    return ConsultantRuntime(
        agent=ConsultantAgent(GeminiProvider(settings)),
        model=settings.model,
        logger=usage_logger,
    )


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, __: RequestValidationError) -> JSONResponse:
    # FastAPI's default detail can echo the submitted case. Return no input data.
    if request.url.path.startswith("/api/workspaces"):
        return JSONResponse(status_code=422, content={"error": "invalid_workspace_request"})
    if request.url.path.endswith(("/brief", "/evidence")):
        return JSONResponse(status_code=422, content={"error": "invalid_comparison"})
    if request.url.path.endswith("/review"):
        return JSONResponse(status_code=422, content={"error": "invalid_review"})
    return JSONResponse(status_code=422, content={
        "error": "invalid_request",
        "message": "Provide a case of 20–20000 characters and at most 20 nonempty constraints of up to 1000 characters. Unknown fields are rejected.",
    })


@app.exception_handler(ConfigurationError)
async def invalid_configuration(_: Request, __: ConfigurationError) -> JSONResponse:
    return JSONResponse(status_code=503, content={
        "error": "configuration_error",
        "message": "Gemini configuration is missing or invalid. Check server settings.",
    })


@app.exception_handler(UsageLogError)
async def unavailable_log(_: Request, __: UsageLogError) -> JSONResponse:
    return JSONResponse(status_code=503, content={
        "error": "usage_log_unavailable",
        "message": "Usage metadata could not be saved. A model call may already have incurred usage; do not retry automatically.",
    })


@app.get("/health")
def health() -> dict[str, str]:
    # Liveness only: never load credentials or contact Gemini here.
    return {"status": "ok"}


@app.post("/api/consultant/plan", response_model=PlanResponse)
def propose_plan(
    request: PlanRequest, runtime: ConsultantRuntime = Depends(get_runtime)
) -> PlanResponse | JSONResponse:
    request_id = str(uuid4())
    started = monotonic()
    usage = TokenUsage()
    outcome = "success"
    plan = None
    diagnostics = {}
    try:
        plan, usage = runtime.agent.propose(request)
    except InvalidPlanError as exc:
        outcome = "invalid_plan"
        usage = exc.usage
    except ProviderError as exc:
        outcome = "provider_error"
        diagnostics = {"provider_http_status": exc.status, "provider_category": exc.category}

    runtime.logger.record(
        request_id=request_id,
        model=runtime.model,
        outcome=outcome,
        duration_ms=max(0, round((monotonic() - started) * 1000)),
        usage=usage,
        **diagnostics,
    )
    if outcome != "success":
        return JSONResponse(status_code=502, content={
            "error": outcome,
            **diagnostics,
            "request_id": request_id,
            "message": "A valid plan could not be produced. No tasks were executed.",
        })
    return PlanResponse(request_id=request_id, plan=plan, usage=usage)


@app.post("/api/workflows", response_model=None)
def start_workflow(request: PlanRequest, runtime: ConsultantRuntime = Depends(get_runtime),
                   workspace_id: UUID | None = None):
    workspace = str(workspace_id) if workspace_id else None
    if workspace:
        documents.stats(workspace)
    proposal = propose_plan(request, runtime)
    if isinstance(proposal, JSONResponse):
        return proposal
    return workflow.start(proposal, workspace) | {"proposal": proposal}


@app.get("/api/workflows/{workflow_id}")
def get_workflow(workflow_id: UUID):
    try:
        return workflow.inspect_or_review(str(workflow_id))
    except KeyError:
        raise HTTPException(404, "Unknown workflow") from None
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from None


@app.post("/api/workflows/{workflow_id}/review")
def review_task(workflow_id: UUID, review: Review | Verify):
    try:
        return workflow.inspect_or_review(str(workflow_id), review)
    except KeyError:
        raise HTTPException(404, "Unknown workflow") from None
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from None


def decision_inputs(workflow_id: UUID):
    with workflow.workflow_lock, tracing_context(enabled=False):
        try:
            state = workflow.current_state(workflow.config(str(workflow_id))).values
        except KeyError:
            raise HTTPException(404, "Unknown workflow") from None
        except ReviewConflict as exc:
            raise HTTPException(409, str(exc)) from None
        if not state["finished"]:
            raise HTTPException(409, "Finish task reviews and evidence verification first.")
        return decision.catalog(str(workflow_id), state), state["planning"]


@app.get("/api/workflows/{workflow_id}/evidence")
def workflow_evidence(workflow_id: UUID) -> decision.Catalog:
    return decision_inputs(workflow_id)[0]


@app.post("/api/workflows/{workflow_id}/brief")
def decision_brief(workflow_id: UUID, request: decision.Comparison) -> decision.DecisionBrief:
    pool, planning = decision_inputs(workflow_id)
    if request.version != pool.version:
        raise HTTPException(409, "Refresh the evidence catalog before comparing options.")
    return decision.synthesize(pool, planning, request)


@app.exception_handler(documents.DocumentError)
async def document_error(_: Request, exc: documents.DocumentError):
    return JSONResponse(status_code=404 if str(exc).startswith("Unknown") else 422,
                        content={"error": str(exc)})


@app.post("/api/workspaces", status_code=201)
def create_workspace():
    return {"workspace_id": documents.create_workspace()}


@app.get("/api/workspaces/{workspace_id}")
def workspace_stats(workspace_id: UUID):
    return documents.stats(workspace_id)


@app.put("/api/workspaces/{workspace_id}/documents/{name}")
async def upload_document(workspace_id: UUID, name: str, request: Request):
    documents.validate_name(name)
    data = bytearray()
    async for block in request.stream():
        if len(data) + len(block) > documents.MAX_BYTES:
            raise HTTPException(413, "Document exceeds 5 MiB")
        data.extend(block)

    def index():
        with workflow.workflow_lock:
            return documents.upload(workspace_id, name, bytes(data))

    return await run_in_threadpool(index)


@app.delete("/api/workspaces/{workspace_id}/documents/{name}", status_code=204)
def delete_document(workspace_id: UUID, name: str):
    with workflow.workflow_lock:
        documents.remove(workspace_id, name)
