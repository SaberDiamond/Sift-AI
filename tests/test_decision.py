import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app import decision, documents, workflow
from app.config import REPOSITORY_ROOT
from app.consultant import ConsultantAgent
from app.main import ConsultantRuntime, app, get_runtime
from app.providers import ProviderResult
from app.schemas import TokenUsage
from app.tasks import Task
from tests.test_insights import SAMPLE
from tests.test_milestone1 import approved_case, PLAN


def option(name, ref, impact=4, feasibility=3, trade="Engineering time"):
    return dict(option_id=name.split()[0], title=name, impact_estimate=impact,
                feasibility_estimate=feasibility, support=[ref], trade_off=trade)


def demo_options():
    return [
        option("Notification controls", "t3.theme1", 4, 5, "More settings to maintain"),
        option("Delivery pilot", "t2.value", 5, 3, "Pilot cost is still an estimate"),
        option("Export redesign", "t3.theme0", 5, 5, "May disrupt satisfied users"),
    ]


class DecisionTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(dir=REPOSITORY_ROOT, prefix=".test-"))
        self.enterContext(patch.object(documents, "ROOT", Path(tmp)))
        self.workspace = documents.create_workspace()
        documents.upload(self.workspace, "pilot.md", b"Annual benefit USD 150.")
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:5173",
            headers={"Origin": "http://127.0.0.1:5173"}))
        self.provider = Mock()
        self.logger = Mock()
        plan = dict(PLAN, summary="Compare improvements to a retail ordering app.",
                    objectives=["Choose two pilots to investigate."],
                    workstreams=PLAN["workstreams"] * 4)
        self.provider.generate.return_value = ProviderResult(json.dumps(plan), TokenUsage())
        runtime = ConsultantRuntime(ConsultantAgent(self.provider), "test", self.logger)
        app.dependency_overrides[get_runtime] = lambda: runtime
        self.addCleanup(app.dependency_overrides.clear)
        self.wid = self.client.post("/api/workflows", params={"workspace_id": self.workspace},
                                    json=approved_case()).json()["workflow_id"]
        self.url = "/api/workflows/" + self.wid
        self.version = 1

    def review(self, tid, action, **kwargs):
        response = self.client.post(self.url + "/review", json=dict(
            task_id=tid, action=action, version=self.version, **kwargs))
        self.assertEqual(response.status_code, 200, response.text)
        self.version = response.json()["version"]

    def finish(self):
        self.review("t1", "revise", document=dict(capability="document", query="annual benefit",
                                                  metric="Annual benefit USD"))
        self.review("t2", "revise", calculation=dict(capability="data", operation="roi_percent",
                                                     inputs=[{"task_id": "t1"}, 100]))
        self.review("t3", "revise", insights=dict(capability="customer_insights",
                                                dataset="sample", records=SAMPLE))
        for tid in ["t1", "t2", "t3"]:
            self.review(tid, "approve")
        self.review("t4", "reject")
        self.review("t1", "verify", source_index=0, number="150")

    def brief(self, options, expected=200):
        response = self.client.post(self.url + "/brief", json={"version": self.version, "options": options})
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def test_traceable_shortlist_conflict_and_reuse(self):
        self.finish()
        pool = self.client.get(self.url + "/evidence").json()
        brief = self.brief(demo_options())
        self.assertEqual(brief["outcome"], "conditional")
        self.assertEqual(brief["evidence"], pool["evidence"])
        self.assertEqual([a["option"]["option_id"] for a in brief["recommendations"]],
                         ["Notification", "Delivery"])
        self.assertIn("conflicting", brief["alternatives"][0]["reason"])
        self.assertEqual(brief["evidence"]["t2.value"]["value"], 50)
        self.assertEqual(brief["evidence"]["t2.value"]["inputs"], ["t1.value", "assumed 100.0"])
        self.assertEqual(brief["evidence"]["t1.value"]["sources"], ["t1.source0"])
        self.assertIn("pilot.md", brief["evidence"]["t1.source0"]["sources"][0])
        self.assertIn("direct | sample | S5", brief["evidence"]["t3.theme1"]["sources"])
        self.assertEqual(brief, self.brief(demo_options()))
        self.provider.generate.assert_called_once()
        self.logger.record.assert_called_once()

    def test_fake_citations_and_unsupported_claims(self):
        self.finish()
        options = [option("Invented", "t1.nonexistent"), option("Rejected", "t4.value"),
                   option("Simulation", "t3.excluded0"), option("Hypothesis", "t3.theme1.idea"),
                   option("Assumption", "t3.excluded1")]
        result = self.brief(options)
        self.assertEqual(result["outcome"], "insufficient_evidence")
        self.assertEqual(result["recommendations"], [])
        self.assertTrue(all(not a["evidence_ids"] for a in result["alternatives"]))
        self.brief([dict(options[0], evidence="invented claim")], 422)
        self.brief([dict(options[0], impact_estimate=20)], 422)

    def test_incomplete_stale_and_wrong_version(self):
        self.brief(demo_options(), 409)
        self.finish()
        self.version -= 1
        self.brief(demo_options(), 409)
        self.version += 1
        documents.remove(self.workspace, "pilot.md")
        self.brief(demo_options(), 409)
        self.assertEqual(self.client.get(self.url + "/evidence").status_code, 409)

    def test_one_supported_option_is_conditional_with_assumed_cost(self):
        self.finish()
        options = demo_options()
        options[0]["counterevidence"] = ["t1.source0"]
        result = self.brief(options)
        self.assertEqual(result["outcome"], "conditional")
        self.assertEqual([r["option"]["option_id"] for r in result["recommendations"]], ["Delivery"])
        self.assertIn("Verify assumed", result["text"])

    def test_single_verified_option_and_unsupported_conflict(self):
        self.finish()
        single = self.brief([option("Pilot", "t1.value")])
        self.assertEqual(single["outcome"], "recommended")
        self.assertEqual(len(single["recommendations"]), 1)
        self.assertEqual(self.brief([option("Mixed", "t3.theme0")])["outcome"], "insufficient_evidence")
        self.assertEqual(self.brief([option("Weak", "t3.theme1")])["outcome"], "conditional")

    def test_three_option_limit_and_source_deduplication(self):
        self.finish()
        options = demo_options()[:2] + [
            option("Performance profiling", "t3.theme2", 3, 4),
            option("Small pilot", "t1.value", 1, 1)]
        options[1]["support"].extend(["t1.value", "t1.source0"])
        brief = self.brief(options)
        self.assertEqual(len(brief["recommendations"]), 3)
        self.assertEqual(brief["recommendations"][0]["option"]["option_id"], "Small")
        self.assertEqual(brief["recommendations"][0]["outcome"], "recommended")
        delivery = next(a for a in brief["recommendations"] if a["option"]["option_id"] == "Delivery")
        self.assertIn("coverage 1/3", delivery["reason"])

    def test_estimated_calculation_alone_cannot_justify_a_recommendation(self):
        task = Task(task_id="t1", title="Estimate", expected_output="ROI", approved=True,
                    status="completed", value=50, calculation={"capability":"data",
                    "operation":"roi_percent","inputs":[150,100]})
        item = decision.catalog("sample", {"version":1, "tasks":[task.model_dump()]}).evidence["t1.value"]
        self.assertFalse(item.qualified)
        self.assertEqual(item.inputs, ["assumed 150.0", "assumed 100.0"])

    def test_tampered_calculation_and_ineligible_dependencies(self):
        self.finish()
        state = workflow.current_state(workflow.config(self.wid)).values
        state["tasks"][1]["value"] = 9000
        pool = decision.catalog(self.wid, state)
        self.assertNotIn("t2.value", pool.evidence)
        self.assertTrue(any("arithmetic" in gap for gap in pool.gaps))
        state["tasks"][1]["value"] = 50
        for change in ({"approved": False}, {"status": "failed"}, {"status": "rejected"}):
            state["tasks"][0].update(approved=True, status="completed")
            state["tasks"][0].update(change)
            pool = decision.catalog(self.wid, state)
            self.assertNotIn("t1.value", pool.evidence)
            self.assertNotIn("t2.value", pool.evidence)

    def test_research_attribution_and_expiry(self):
        now = datetime.now(timezone.utc)
        task = Task(task_id="t1", title="Check market", expected_output="Report",
                    approved=True, status="completed", research={"capability":"research", "query":"market"},
                    result={"summary":"Search", "findings":[dict(title="Example", url="https://example.org/",
                            evidence="Unverified excerpt", retrieved_at=now)]})
        state = dict(version=1, tasks=[task.model_dump()])
        item = decision.catalog("example", state).evidence["t1.source0"]
        self.assertFalse(item.qualified)
        self.assertIn("https://example.org/", item.sources[0])
        self.assertIn(now.isoformat(), item.sources[0])
        state["tasks"][0]["result"]["findings"][0]["retrieved_at"] = now - timedelta(days=2)
        self.assertFalse(decision.catalog("example", state).evidence)

    def test_conflicting_verified_metrics_invalidate_derived_scores(self):
        self.finish()
        state = workflow.current_state(workflow.config(self.wid)).values
        other = json.loads(json.dumps(state["tasks"][0]))
        other["task_id"] = "t4"
        other["value"] = 250
        other["result"]["findings"][0]["evidence"] = "Annual benefit USD 250."
        state["tasks"][3] = other
        pool = decision.catalog(self.wid, state)
        self.assertTrue(pool.evidence["t2.value"].conflict)
        self.assertTrue(pool.evidence["t1.source0"].conflict)
        self.assertTrue(pool.evidence["t4.value"].conflict)
