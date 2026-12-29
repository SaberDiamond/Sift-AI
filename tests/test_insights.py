import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app import documents, insights
from app.config import REPOSITORY_ROOT
from app.consultant import ConsultantAgent
from app.main import ConsultantRuntime, app, get_runtime
from app.providers import ProviderResult
from app.schemas import TokenUsage
from tests.test_milestone1 import approved_case, PLAN


def record(key, text, kind="review", origin="direct"):
    return dict(record_id=key, kind=kind, origin=origin, text=text)


SAMPLE = [
    record("R1", "CSV export is slow. Export fails."),
    record("T2", "Export fails on large files.", "ticket"),
    record("S3", "CSV export works well.", "survey"),
    record("N4", "We need configurable alerts.", "interview", "note"),
    record("S5", "Please add notification controls.", "survey"),
    record("X6", "Users would buy the export upgrade.", origin="simulation"),
    record("A7", "Alerts will double retention.", origin="assumption"),
]


class InsightTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=REPOSITORY_ROOT, prefix=".test-"))
        self.enterContext(patch.object(documents, "ROOT", Path(folder)))
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:5173",
            headers={"Origin": "http://127.0.0.1:5173"}))
        self.workspace = documents.create_workspace()
        self.provider = Mock()
        runtime = ConsultantRuntime(ConsultantAgent(self.provider), "test", Mock())
        app.dependency_overrides[get_runtime] = lambda: runtime
        self.addCleanup(app.dependency_overrides.clear)

    def start(self, count=1):
        plan = dict(PLAN, workstreams=PLAN["workstreams"] * count)
        self.provider.generate.return_value = ProviderResult(json.dumps(plan), TokenUsage())
        response = self.client.post("/api/workflows", params={"workspace_id": self.workspace}, json=approved_case())
        self.url = "/api/workflows/" + response.json()["workflow_id"] + "/review"
        self.version = 1

    def review(self, action, task="t1", expected=200, **kwargs):
        response = self.client.post(self.url, json=dict(action=action, task_id=task,
                                                        version=self.version, **kwargs))
        self.assertEqual(response.status_code, expected, response.text)
        if expected == 200:
            self.version = response.json()["version"]
        return response.json()

    def assign(self, records=SAMPLE, expected=200):
        return self.review("revise", expected=expected, insights={
            "capability": "customer_insights", "dataset": "fictional", "records": records})

    def test_mixed_evidence_and_consultant_reuse(self):
        self.start()
        self.assign()
        state = self.review("approve")
        task = state["tasks"][0]
        themes = {t["topic"]: t for t in task["result"]["themes"]}
        self.assertEqual(themes["Export"]["record_count"], 3)
        self.assertTrue(themes["Export"]["mixed_signals"])
        self.assertEqual(themes["Notifications"]["record_count"], 2)
        self.assertEqual({e["origin"] for e in task["result"]["excluded"]}, {"assumption", "simulation"})
        originals = {r["record_id"]: r["text"] for r in SAMPLE}
        for theme in themes.values():
            for e in theme["evidence"]:
                self.assertIn(e["excerpt"], originals[e["reference"]])
        brief = state["feedback_context"][0]
        self.assertEqual(brief["signal_record_counts"], {"pain": 2, "positive": 1})
        self.assertEqual(brief["evidence_refs"], ["R1", "T2", "S3"])
        self.assertNotIn("CSV export", json.dumps(brief))
        self.assertEqual(task["input_tokens"] + task["output_tokens"] + task["model_calls"], 0)
        self.provider.generate.assert_called_once()

    def test_approval_gate_and_rejected_task(self):
        self.start()
        with patch("app.insights.analyze") as analyze:
            self.assign()
            state = self.review("reject")
            self.assertEqual(state["feedback_context"], [])
            self.review("approve", expected=409)
            analyze.assert_not_called()

    def test_empty_duplicate_and_oversize_datasets(self):
        self.start()
        for rows in ([], [record("1", " ")], [SAMPLE[0]] * 2,
                     [record(str(i), "Slow export") for i in range(101)]):
            self.assign(rows, 422)
        self.assign([record("1", "Unrelated text.")])
        state = self.review("approve")
        self.assertEqual(state["tasks"][0]["error"], "no_evidence")

    def test_pmc_simulated_interviews_are_analyzed_separately(self):
        self.start()
        self.assign([record("PMC1", "Setup is confusing.", "interview", "simulation"),
                     record("PMC2", "Hypothetical interview: dashboards are opaque.", "interview")])
        task = self.review("approve")["tasks"][0]
        self.assertEqual(task["status"], "completed")
        self.assertFalse(task["result"]["themes"])
        themes = task["result"]["simulated_themes"]
        self.assertEqual({c["reference"] for t in themes for c in t["evidence"]}, {"PMC1", "PMC2"})
        self.assertTrue(all(c["origin"] == "simulation" for t in themes for c in t["evidence"]))

    def test_hypotheses_never_become_evidence(self):
        self.start()
        self.assign(SAMPLE[-2:] + [record("X", "Hypothetical users want CSV export.")])
        state = self.review("approve")
        self.assertFalse(state["feedback_context"])
        self.assertEqual(state["tasks"][0]["result"]["themes"], [])

    def test_negated_complaints_and_opposing_requests(self):
        self.start()
        self.assign([record("1", "Export is not slow."), record("2", "Please add alerts."),
                     record("3", "I do not want alerts.")])
        state = self.review("approve")
        topics = {t["topic"]: t for t in state["feedback_context"]}
        self.assertIsNone(topics["Export"]["hypothesis"])
        self.assertTrue(topics["Notifications"]["mixed_signals"])
        self.assertEqual(topics["Notifications"]["signal_record_counts"],
                         {"request": 1, "opposition": 1})

    def test_identical_analysis_reused_only_within_workspace(self):
        with patch("app.insights.classify", wraps=insights.classify) as classify:
            for hit in (False, True):
                self.start()
                self.assign()
                self.assertEqual(self.review("approve")["tasks"][0]["result"]["cache_hit"], hit)
            self.assertEqual(classify.call_count, 1)
            self.start()
            self.assign([record("R1", "Export is easy.")])
            self.assertFalse(self.review("approve")["tasks"][0]["result"]["cache_hit"])
            self.workspace = documents.create_workspace()
            self.start()
            self.assign()
            self.assertFalse(self.review("approve")["tasks"][0]["result"]["cache_hit"])

    def test_simulation_header_survives_chunking(self):
        documents.upload(self.workspace, "packet.md", ("Simulated interviews. " + "context " * 260 +
                         "Setup is confusing.").encode())
        self.start(2)
        self.review("revise", document={"capability": "document", "query": "setup"})
        self.review("revise", "t2", insights={"capability": "customer_insights", "document_task": "t1"})
        self.review("approve")
        doc, task = self.review("approve", "t2")["tasks"]
        theme = task["result"]["simulated_themes"][0]
        self.assertIsNone(theme["record_count"])
        self.assertEqual(theme["evidence"][0]["reference"], doc["result"]["findings"][0]["chunk_id"])
        self.assertFalse(task["result"]["themes"])

    def test_document_citations_and_invalidation(self):
        for text, hit in [("Export is slow.", False), ("Export is slow.", True), ("Export is easy.", False)]:
            documents.upload(self.workspace, "tickets.md", text.encode())
            self.start(2)
            self.review("revise", document={"capability": "document", "query": "export"})
            self.review("revise", "t2", insights={"capability": "customer_insights", "document_task": "t1"})
            self.review("approve", "t2", 409)
            self.review("approve")
            document, task = self.review("approve", "t2")["tasks"]
            self.assertEqual(task["result"]["cache_hit"], hit)
            theme = task["result"]["themes"][0]
            self.assertIsNone(theme["record_count"])
            source = theme["evidence"][0]
            self.assertEqual(source["source"], "tickets.md")
            self.assertEqual(source["reference"], document["result"]["findings"][0]["chunk_id"])
            self.assertEqual(source["excerpt"], text)

    def test_theme_counts_cannot_be_used_as_verified_calculations(self):
        self.start(2)
        self.assign()
        self.review("approve")
        self.review("revise", "t2", calculation={"capability": "data", "operation": "sum",
                                                 "inputs": [{"task_id": "t1"}]})
        self.review("approve", "t2", 409)
