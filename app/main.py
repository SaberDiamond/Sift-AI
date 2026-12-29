"""Local HTTP entry point and dependency wiring."""

import re
from dataclasses import dataclass
from time import monotonic
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.config import ConfigurationError, REPOSITORY_ROOT, load_settings
from app.consultant import ConsultantAgent, InvalidPlanError
from app.providers import GeminiProvider, ProviderError
from app.schemas import PlanResponse, TokenUsage
from app.usage import UsageLogger, UsageLogError, estimate
from app import attachments, companies, workflow, documents, decision, reasoning, discovery, preferences, storage
from langsmith import tracing_context
from app.tasks import RefreshInsights, Rebuild, PlanApproval, Review, ReviewConflict, Verify

app = FastAPI(title="Sift-AI", version="0.1.0")
usage_logger = UsageLogger(REPOSITORY_ROOT / ".sift-data" / "logs")


@app.middleware("http")
async def local_requests(request: Request, call_next):
    """Guard the local browser boundary before parsing bodies or opening storage."""
    hosts = request.headers.getlist("host")
    if len(hosts) != 1 or not re.fullmatch(
        r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", hosts[0], re.I
    ):
        return JSONResponse({"error": "invalid_host"}, status_code=400)

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        # Vite preserves the browser's Host. Never trust forwarded host headers.
        origins = request.headers.getlist("origin")
        if origins:
            allowed = origins == ["http://" + hosts[0].lower()]
        else:
            # An HTML form cannot set this header. It is not a credential.
            allowed = request.headers.getlist("x-sift-local") == ["1"]
        if not allowed:
            return JSONResponse({"error": "invalid_origin"}, status_code=403)
    return await call_next(request)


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
    if (request.url.path.startswith(("/api/cases", "/api/preferences", "/api/consultant/plan", "/api/companies"))
            or request.url.path == "/api/workflows"):
        return JSONResponse(status_code=422, content={"error": "invalid_request"})
    if request.url.path.startswith("/api/workspaces"):
        return JSONResponse(status_code=422, content={"error": "invalid_workspace_request"})
    if request.url.path.endswith(("/brief", "/evidence")):
        return JSONResponse(status_code=422, content={"error": "invalid_comparison"})
    if request.url.path.endswith("/review"):
        return JSONResponse(status_code=422, content={"error": "invalid_review"})
    if request.url.path.endswith("/reason"):
        return JSONResponse(status_code=422, content={"error": "invalid_reasoning_approval"})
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


@app.exception_handler(discovery.DiscoveryFailure)
async def discovery_failure(_: Request, exc: discovery.DiscoveryFailure):
    outcome, details = exc.args
    return JSONResponse(status_code=502, content={"error": outcome, **details})


@app.exception_handler(discovery.NumericalReviewRequired)
async def numerical_review(_: Request, exc: discovery.NumericalReviewRequired):
    return JSONResponse(status_code=409, content={"error": "numerical_review_required", "detail": str(exc)})


@app.exception_handler(ReviewConflict)
async def stale(_: Request, exc: ReviewConflict):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(companies.MissingCompany)
async def missing_company(_: Request, exc: companies.MissingCompany):
    return JSONResponse(status_code=404, content={"error": "unknown_company"})


@app.get("/api/companies")
def list_companies() -> list[companies.Profile]:
    return companies.profiles()


@app.get("/api/companies/{company_id}")
def get_company(company_id: UUID) -> companies.Profile:
    return companies.get(company_id)


@app.post("/api/companies", status_code=201)
def create_company(request: companies.Create) -> companies.Profile:
    return companies.save(request)


@app.put("/api/companies/{company_id}")
def edit_company(company_id: UUID, request: companies.Update) -> companies.Profile:
    return companies.save(request, company_id)


@app.delete("/api/companies/{company_id}", status_code=204)
def delete_company(company_id: UUID, version: int):
    companies.remove(company_id, version)


@app.get("/api/preferences")
def read_preferences() -> dict[preferences.Agent, dict[str, str]]:
    return preferences.load()


@app.put("/api/preferences/{agent}")
def write_preferences(agent: preferences.Agent, request: preferences.Preferences) -> preferences.Preferences:
    return preferences.save(agent, request)


@app.get("/api/workflows/{workflow_id}/configuration")
def configuration(workflow_id: UUID):
    settings = preferences.read_snapshot(str(workflow_id))
    if settings is None:
        raise HTTPException(404, "Unknown configuration")
    return settings


@app.get("/api/cases")
def list_cases():
    return storage.cases()


@app.get("/api/cases/{case_id}/activity")
def case_activity(case_id: UUID):
    try:
        return storage.events(str(case_id))
    except KeyError:
        raise HTTPException(404, "Unknown case") from None


@app.get("/api/cases/{case_id}/plan")
def read_plan(case_id: UUID) -> PlanResponse:
    discovery.current(case_id)
    plan = storage.read(f"plan:{case_id}")
    if not plan:
        raise HTTPException(404, "No saved plan")
    return PlanResponse.model_validate(plan)


@app.post("/api/cases", response_model=discovery.CaseView, response_model_exclude_none=True)
def describe_case(request: discovery.Description, runtime: ConsultantRuntime = Depends(get_runtime),
                  idempotency_key: UUID | None = Header(None)):
    return discovery.start(request, runtime, idempotency_key)


@app.get("/api/cases/{case_id}", response_model=discovery.CaseView, response_model_exclude_none=True)
def get_case(case_id: UUID):
    return discovery.view(discovery.current(case_id))


@app.post("/api/cases/{case_id}/answers", response_model=discovery.CaseView, response_model_exclude_none=True)
def answer(case_id: UUID, request: discovery.Answer, runtime: ConsultantRuntime = Depends(get_runtime)):
    return discovery.update(case_id, request, runtime)


@app.put("/api/cases/{case_id}/brief", response_model=discovery.CaseView, response_model_exclude_none=True)
def correct_brief(case_id: UUID, request: discovery.Correction):
    return discovery.update(case_id, request)


@app.post("/api/cases/{case_id}/approve", response_model=discovery.CaseView, response_model_exclude_none=True)
def approve_brief(case_id: UUID, request: discovery.Approval):
    return discovery.update(case_id, request)


@app.exception_handler(discovery.UnknownCase)
async def unknown_case(_: Request, __: discovery.UnknownCase):
    return JSONResponse(status_code=404, content={"detail": "Unknown case"})


# Brief versions are immutable after approval. Reuse planning across both routes.
@app.post("/api/consultant/plan", response_model=PlanResponse)
def propose_plan(
    request: discovery.PlanInput, runtime: ConsultantRuntime = Depends(get_runtime)
) -> PlanResponse | JSONResponse:
    return cached_plan(request, runtime)


def cached_plan(request, runtime, linked_documents=None):
    with discovery.lock:
        case = discovery.approved(request, runtime.model)
        if linked_documents is not None:
            case = case | {"linked_documents": linked_documents}
        key = f"plan:{request.case_id}"
        saved = storage.read(key)
        if saved:
            return PlanResponse.model_validate(saved)
        storage.reserve(key, str(request.case_id), "planning")
        result = generate_plan(case, runtime)
        if isinstance(result, PlanResponse):
            storage.finish(key, result.model_dump())
        else:
            storage.failed(key)
        return result


def generate_plan(case, runtime):
    request_id = str(uuid4())
    started = monotonic()
    usage = TokenUsage()
    outcome = "success"
    plan = None
    diagnostics = {}
    try:
        plan, usage = runtime.agent.propose(case)
    except InvalidPlanError as exc:
        outcome = "invalid_plan"
        usage = exc.usage
    except ProviderError as exc:
        outcome = "provider_error"
        diagnostics = {"provider_http_status": exc.status, "provider_category": exc.category}

    duration = max(0, round((monotonic() - started) * 1000))
    storage.log(case["case_id"], "planning", agent="consultant", duration_ms=duration,
                estimated_cost_usd=estimate(usage), cache_hit=False,
                outcome=outcome, usage=usage.model_dump(), model_calls=1, **diagnostics)
    runtime.logger.record(
        request_id=request_id,
        model=runtime.model,
        outcome=outcome,
        duration_ms=duration,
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
def start_workflow(request: discovery.PlanInput, runtime: ConsultantRuntime = Depends(get_runtime),
                   workspace_id: UUID | None = None):
    workspace = str(workspace_id) if workspace_id else None
    case = discovery.approved(request, runtime.model)
    companies.validate_workspace(case, workspace)
    if workspace:
        documents.stats(workspace)
    proposal = cached_plan(request, runtime, bool(workspace))
    if isinstance(proposal, JSONResponse):
        return proposal
    return workflow.start(proposal, workspace, case) | {"proposal": proposal}


@app.get("/api/workflows/{workflow_id}")
def get_workflow(workflow_id: UUID):
    try:
        return workflow.inspect_or_review(str(workflow_id))
    except KeyError:
        raise HTTPException(404, "Unknown workflow") from None
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from None


@app.post("/api/workflows/{workflow_id}/review")
def review_task(workflow_id: UUID, review: Review | Verify | PlanApproval | Rebuild | RefreshInsights):
    try:
        if isinstance(review, RefreshInsights):
            with reasoning.reasoning_lock:
                return workflow.refresh_insights(str(workflow_id), review)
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


@app.get("/api/workflows/{workflow_id}/decisions")
def decisions(workflow_id: UUID):
    pool, _ = decision_inputs(workflow_id)
    return storage.decision_history(str(workflow_id), pool)


@app.post("/api/workflows/{workflow_id}/brief")
def decision_brief(workflow_id: UUID, request: decision.Comparison) -> decision.DecisionBrief:
    pool, planning = decision_inputs(workflow_id)
    if request.version != pool.version:
        raise HTTPException(409, "Refresh the evidence catalog before comparing options.")
    result = decision.synthesize(pool, planning, request)
    storage.save_decision(str(workflow_id), "local", preferences.digest(pool.model_dump()), result)
    return result


@app.post("/api/workflows/{workflow_id}/reason", response_model=reasoning.ReasoningResult,
          responses={502: {"model": reasoning.ReasoningErrorResponse}})
def reason(workflow_id: UUID, request: reasoning.Approval, runtime: ConsultantRuntime = Depends(get_runtime)):
    try:
        return reasoning.run(str(workflow_id), request, runtime)
    except KeyError:
        raise HTTPException(404, "Unknown workflow") from None
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from None
    except reasoning.ReasoningFailed as exc:
        return JSONResponse(status_code=502, content={"error": "reasoning_failed", "events": exc.events})


@app.exception_handler(documents.DocumentError)
async def document_error(_: Request, exc: documents.DocumentError):
    return JSONResponse(status_code=404 if str(exc).startswith("Unknown") else 422,
                        content={"error": str(exc)})


@app.post("/api/workspaces", status_code=201)
def create_workspace():
    return {"workspace_id": documents.create_workspace()}


@app.post("/api/workspaces/{workspace_id}/embeddings")
def index_embeddings(workspace_id: UUID, approval: documents.IndexApproval):
    if not approval.approve_document_transfer:
        raise HTTPException(422, "Explicit document transfer approval required")
    with workflow.workflow_lock, documents.database(str(workspace_id)) as db:
        if db.execute("SELECT revision FROM stats").fetchone()[0] != approval.revision:
            raise HTTPException(409, "Refresh the document workspace before indexing.")
        return documents.embeddings.index(db)


@app.get("/api/workspaces/{workspace_id}")
def workspace_stats(workspace_id: UUID):
    return documents.stats(workspace_id)


async def document_bytes(name, request):
    documents.validate_name(name)
    data = bytearray()
    async for block in request.stream():
        if len(data) + len(block) > documents.MAX_BYTES:
            raise HTTPException(413, "Document exceeds 5 MiB")
        data.extend(block)

    return bytes(data)


def intake_owner(key, version, *, writing=False):
    if version is None:
        cid = attachments.draft_id(key)
        if writing:
            with storage.store() as db:
                if db.execute("SELECT 1 FROM cases WHERE case_id=?", (cid,)).fetchone():
                    raise ReviewConflict("Reopen the saved case.")
        return cid
    state = discovery.current(key, version)
    if writing and state["status"] == "approved":
        raise ReviewConflict("Approved case is locked.")
    return str(key)


@app.get("/api/intake/{key}")
def intake_files(key: UUID, version: int | None = None):
    return attachments.manifest(intake_owner(key, version))


@app.put("/api/intake/{key}/documents/{name}")
async def intake_upload(key: UUID, name: str, request: Request, version: int | None = None):
    data = await document_bytes(name, request)

    def index():
        with discovery.lock:
            cid = intake_owner(key, version, writing=True)
            result = attachments.attach(cid, name, data)
            return {"index_hit": result["index_hit"], "manifest": attachments.manifest(cid)}

    return await run_in_threadpool(index)


@app.put("/api/workspaces/{workspace_id}/documents/{name}")
async def upload_document(workspace_id: UUID, name: str, request: Request):
    data = await document_bytes(name, request)

    def index():
        with workflow.workflow_lock:
            return documents.upload(workspace_id, name, bytes(data))

    return await run_in_threadpool(index)


@app.delete("/api/workspaces/{workspace_id}/documents/{name}", status_code=204)
def delete_document(workspace_id: UUID, name: str):
    with workflow.workflow_lock:
        documents.remove(workspace_id, name)
