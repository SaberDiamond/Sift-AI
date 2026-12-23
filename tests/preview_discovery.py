"""Offline-only Consultant workflow browser fixture. Run from the repo with python -m tests.preview_discovery."""
import json
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import uvicorn
from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app import documents
from app.config import REPOSITORY_ROOT
from app.consultant import ConsultantAgent
from app.main import app, get_runtime, ConsultantRuntime
from app.usage import UsageLogger
from tests.test_discovery import discovery_reply
from tests.test_reasoning import candidate, response
from app.planning import step


def packet(path):
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page = writer.add_blank_page(width=600, height=400)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 200 Td (Simulated interview: Night staff miss shift changes when alerts arrive during handover.) Tj ET")
    page[NameObject("/Contents")] = stream
    cost = writer.add_blank_page(width=600, height=400)
    cost[NameObject("/Resources")] = page["/Resources"]
    line = DecodedStreamObject()
    line.set_data(b"BT /F1 12 Tf 20 200 Td (Simulated Beacon build cost $12000 and launch cost $3000 if pilot succeeds.) Tj ET")
    cost[NameObject("/Contents")] = line
    writer.write(path)


def mock_reply(*, context_json, **kwargs):
    context = json.loads(context_json)
    if "catalog" in context:
        assert "t2.value" in context["catalog"]["scenario_support"]
        option = candidate("Pilot Beacon", "t2.value") | dict(
            rationale="Test handover alerts within the supplied cost scenario. Launch spending depends on pilot success.",
            risk="Extra notifications could distract staff.", trade_off="Testing requires staff time.")
        return response(options=[option], assumption_challenge="Cost does not establish demand.",
                        uncertainty="Adoption is unknown.", next_investigation="Observe a shift handover.")
    sources = context.get("untrusted_passages", [])
    questions = []
    if sources and "reply" not in context:
        questions.append(dict(question="The packet mentions handover. Which shift should we prioritize?",
                              fallback="Consider all shifts."))
    return discovery_reply(questions, problem="Missed shift changes",
        primary_objective="Improve handover for night staff" if "reply" in context else "Reduce missed shift changes",
        available_evidence=[s["evidence"] for s in sources])


def main():
    def guard(event, args):
        if event in ("socket.connect", "socket.sendto") or (event=="open" and str(args[0]).endswith(".env")):
            raise PermissionError("Offline preview only")
    sys.addaudithook(guard)
    with TemporaryDirectory(dir=REPOSITORY_ROOT, prefix=".test-") as root:
        from pathlib import Path
        documents.ROOT = Path(root)
        packet(documents.ROOT / "Handover.pdf")
        (documents.ROOT / "Notes.txt").write_text("Night staff need clearer shift alerts.")
        print("Fixtures inside", root, flush=True)
        provider = Mock()
        work = step("Check Beacon costs", "Retrieve the proposed build and launch costs.",
                    "build_launch_costs", metric="Beacon", query="Beacon build launch cost")
        provider.generate.return_value = response(summary="Check the pilot budget before considering a launch.",
            objectives=["Evaluate Beacon"], assumptions=[], clarifying_questions=[],
            workstreams=[work.model_dump()], evidence_needs=[], risks=[], next_steps=["Review the figures"])
        # Keep a real local retrieval in flight long enough to see execution events.
        from time import sleep
        original = documents.retrieve
        def slow_retrieval(space, spec, **kwargs):
            if spec.cost_feature:
                sleep(4)
            return original(space, spec, **kwargs)
        documents.retrieve = slow_retrieval
        provider.generate_structured.side_effect = mock_reply
        runtime = ConsultantRuntime(ConsultantAgent(provider), "offline", UsageLogger(documents.ROOT))
        app.dependency_overrides[get_runtime] = lambda: runtime
        failed = False

        @app.middleware("http")
        async def offline(request: Request, call_next):
            nonlocal failed
            path = request.url.path
            if path.startswith("/api/") and not path.startswith(("/api/cases", "/api/intake/", "/api/companies", "/api/workflows")):
                return JSONResponse({}, status_code=404)
            if path.endswith("/Notes.txt") and request.method == "PUT" and not failed:
                failed = True
                return JSONResponse({}, status_code=503)
            return await call_next(request)

        dist = REPOSITORY_ROOT / "frontend/dist"
        app.mount("/assets", StaticFiles(directory=dist/"assets"))

        @app.get("/{path:path}")
        def page(path: str):
            return FileResponse(dist / (path if path in ("sift.svg","office.svg") else "index.html"))
        uvicorn.run(app, host="127.0.0.1", port=5199, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
