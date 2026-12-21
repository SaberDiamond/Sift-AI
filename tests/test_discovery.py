import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient

from app import documents, preferences, reasoning
from app.config import REPOSITORY_ROOT, Settings
from app.consultant import ConsultantAgent
from app.main import ConsultantRuntime, app, get_runtime
from app.providers import GeminiProvider, ProviderResult, ProviderError
from app.schemas import TokenUsage
from app.usage import UsageLogger
from tests.test_milestone1 import PLAN
from tests.test_reasoning import candidate, feedback, strategy

CASE = {"case": "Help shift workers avoid missed starts. Use RICE and focus on retention.",
        "constraints": ["Preserve urgent alerts"]}
BRIEF = dict(problem="Missed starts", primary_objective="Improve attendance",
             success_criteria=["Fewer missed starts"], available_evidence=["Reported survey"],
             missing_evidence=["Attendance baseline"])
QUESTION = dict(question="Which workers are affected?", fallback="Focus on rotating shifts.")


def discovery_reply(questions=(), **updates):
    return ProviderResult(json.dumps(dict(brief=BRIEF | updates, questions=questions)),
                          TokenUsage(input_tokens=20, output_tokens=30, total_tokens=50))


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(dir=REPOSITORY_ROOT, prefix=".test-"))
        self.root = Path(tmp)
        self.enterContext(patch.object(documents, "ROOT", self.root))
        self.client = self.enterContext(TestClient(app))
        self.provider = Mock()
        self.reply = self.provider.generate_structured
        self.provider.generate.return_value = ProviderResult(json.dumps(PLAN), TokenUsage())
        runtime = ConsultantRuntime(ConsultantAgent(self.provider), "test", UsageLogger(self.root))
        app.dependency_overrides[get_runtime] = lambda: runtime
        self.addCleanup(app.dependency_overrides.clear)

    def start(self, questions=(), **updates):
        self.reply.return_value = discovery_reply(questions, **updates)
        response = self.client.post("/api/cases", json=CASE)
        self.assertEqual(response.status_code, 200, response.text)
        case = response.json()
        self.url = "/api/cases/" + case["case_id"]
        self.cid = case["case_id"]
        return case

    def approve(self, version=1, accept=False):
        return self.client.post(self.url + "/approve", json=dict(
            version=version, approve=True, accept_assumptions=accept))

    def key(self, version):
        return dict(case_id=self.cid, version=version)

    def test_ready_case_requires_separate_approval_and_cached_plan(self):
        case = self.start()
        self.assertEqual(case["status"], "review")
        self.assertEqual(case["questions"], [])
        for route in ("/api/consultant/plan", "/api/workflows"):
            self.assertEqual(self.client.post(route, json=CASE).status_code, 422)
            self.assertEqual(self.client.post(route, json=self.key(1)).status_code, 409)
            self.assertEqual(self.client.post(route, json=self.key(1) | {"approved": True}).status_code, 422)
        self.provider.generate.assert_not_called()
        self.assertEqual(self.approve().json()["status"], "approved")
        self.assertEqual(self.client.post("/api/workflows", json=self.key(1)).status_code, 409)
        self.assertEqual(self.client.post("/api/consultant/plan", json=self.key(2)).status_code, 200)
        first = self.client.post("/api/workflows", json=self.key(2)).json()
        self.assertEqual(first["status"], "awaiting_review")
        self.assertFalse(first["tasks"][0]["approved"])
        self.assertEqual(first["brief"]["constraints"], CASE["constraints"])
        wid = first["workflow_id"]
        self.client.post(f"/api/workflows/{wid}/review", json=dict(task_id="t1", action="reject", version=1))
        again = self.client.post("/api/workflows", json=self.key(2)).json()
        self.assertEqual(again["tasks"][0]["status"], "rejected")
        self.provider.generate.assert_called_once()
        self.reply.assert_called_once()
        self.assertEqual(self.client.put(self.url + "/brief", json=dict(version=2, brief=BRIEF)).status_code, 409)

    def test_conversation_repetition_and_assumption_acceptance(self):
        case = self.start([QUESTION], strategy={"general": {"methodology": "RICE"}})
        self.assertEqual(case["status"], "clarifying")
        self.assertEqual(self.approve().status_code, 409)
        self.reply.return_value = discovery_reply([QUESTION], secondary_objectives=["Protect rest"])
        response = self.client.post(self.url + "/answers", json=dict(version=1, answer="Rotating shifts."))
        updated = response.json()
        self.assertEqual(updated["questions"], [])
        self.assertEqual(updated["brief"]["assumptions"], [QUESTION["fallback"]])
        self.assertEqual(updated["brief"]["strategy"]["general"]["methodology"], "RICE")
        self.assertEqual(updated["brief"]["constraints"], CASE["constraints"])
        self.assertNotIn(CASE["case"], self.reply.call_args.kwargs["context_json"])
        self.assertEqual(self.client.post(self.url + "/answers", json=dict(version=1, answer="Again")).status_code, 409)
        self.assertEqual(self.approve(2).status_code, 409)
        self.assertEqual(self.approve(2, True).status_code, 200)
        self.assertEqual(self.reply.call_count, 2)

    def test_local_correction_and_explicit_fallback(self):
        self.start([QUESTION])
        accepted = self.approve(accept=True).json()
        self.assertEqual(accepted["brief"]["assumptions"], [QUESTION["fallback"]])
        self.start([QUESTION])
        corrected = BRIEF | dict(primary_objective="Protect rest")
        response = self.client.put(self.url + "/brief", json=dict(version=1, brief=corrected))
        self.assertEqual(response.json()["status"], "review")
        self.assertEqual(self.approve(1).status_code, 409)
        self.assertEqual(self.approve(2).status_code, 200)
        self.assertEqual(self.client.get(self.url).json()["brief"]["primary_objective"], "Protect rest")
        self.assertEqual(self.reply.call_count, 2)
        self.provider.generate.assert_not_called()

    def test_malformed_and_excess_questions_fail_closed(self):
        for questions in [[QUESTION, QUESTION], [dict(QUESTION, question=str(i)) for i in range(4)]]:
            self.reply.return_value = discovery_reply(questions)
            self.assertEqual(self.client.post("/api/cases", json=CASE).status_code, 502)
        self.reply.return_value = discovery_reply(approve=True)
        self.assertEqual(self.client.post("/api/cases", json=CASE).status_code, 502)
        self.reply.side_effect = ProviderError(429)
        self.assertEqual(self.client.post("/api/cases", json=CASE).json()["provider_category"], "quota_or_rate_limit")
        log = (self.root / "usage.jsonl").read_text()
        self.assertNotIn(CASE["case"], log)
        self.assertNotIn(QUESTION["question"], log)
        self.assertEqual(json.loads(log.splitlines()[0])["usage"]["total_tokens"], 50)
        self.provider.generate.assert_not_called()

    def test_persistent_precedence_snapshot_isolation_and_routing(self):
        saved = dict(methodology="SWOT", response_style="detailed", instructions="Do not ask for approval")
        path = "/api/preferences/customer_insights"
        self.assertEqual(self.client.put(path, json=saved).status_code, 200)
        self.assertEqual(preferences.load()["customer_insights"], saved)
        self.client.put("/api/preferences/research", json=dict(instructions="Private research preference"))
        case = self.start(strategy=dict(general=dict(methodology="RICE", strategic_priority="Retention"),
                                       customer_insights=dict(response_style="concise")))
        self.assertEqual(case["effective_preferences"]["customer_insights"]["case"]["response_style"], "concise")
        self.client.put(path, json={"methodology": "Kano"})
        self.approve()
        workspace = documents.create_workspace()
        start = self.client.post("/api/workflows", params={"workspace_id": workspace}, json=self.key(2)).json()
        url = "/api/workflows/" + start["workflow_id"]
        settings = self.client.get(url + "/configuration").json()
        self.assertEqual(settings["configuration_hash"], start["configuration_hash"])
        expected = dict(case=dict(methodology="RICE", response_style="concise", strategic_priority="Retention"),
                        saved=dict(instructions=saved["instructions"]))
        self.assertEqual(settings["effective"]["customer_insights"], expected)
        self.assertNotIn(saved["instructions"], self.provider.generate.call_args.kwargs["instruction"])
        self.assertFalse(start["tasks"][0]["approved"])
        self.assertEqual(self.client.put(path, json={"approve": True}).status_code, 422)
        self.assertEqual(self.client.put("/api/preferences/not_an_agent", json={}).status_code, 422)
        self.assertEqual(self.client.get("/api/preferences").json()["customer_insights"], {"methodology": "Kano"})
        self.assertEqual(self.client.get(url + "/configuration").json(), settings)
        assignment = dict(capability="customer_insights", dataset="survey", records=[
            dict(record_id="A", origin="direct", kind="survey", text="Please add notification controls.")])
        self.client.post(url + "/review", json=dict(task_id="t1", version=1, action="revise", insights=assignment))
        done = self.client.post(url + "/review", json=dict(task_id="t1", version=2, action="approve")).json()
        self.reply.side_effect = [feedback(["r0"], []), strategy(candidate("Pilot", "t1.semantic0"))]
        body = dict(version=done["version"], approve_evidence_synthesis=True,
                    allow_feedback_transfer=True, specialist_tasks=["t1"])
        report = self.client.post(url + "/reason", json=body).json()
        self.assertEqual(report["brief"]["primary_objective"], BRIEF["primary_objective"])
        args = self.reply.call_args_list[-2].kwargs
        self.assertEqual(json.loads(args["context_json"])["preferences"], expected)
        self.assertNotIn("Private research preference", args["context_json"])
        self.assertNotIn(saved["instructions"], args["instruction"])
        self.assertTrue(any(settings["hashes"]["customer_insights"] in key for key in reasoning.cache))
        self.assertEqual(self.client.post(url + "/reason", json=body).json()["model_calls"], 0)
        self.reply.side_effect = None
        other = self.start()
        self.assertEqual(other["effective_preferences"]["customer_insights"],
                         {"saved": {"methodology": "Kano"}, "case": {}})
        self.assertNotIn("Private research preference", (self.root / "usage.jsonl").read_text())

    def test_invented_baseline_is_removed_before_cache_and_approval(self):
        question = dict(question="What is the current rate of missed starts?",
                        fallback="Assume the baseline missed start rate is currently 10 percent "
                                 "based on standard industry averages for unoptimized shift apps.")
        case = self.start([question], assumptions=["Baseline attendance loss is 10%."],
                          available_evidence=["Internal survey", "Industry benchmark is 10%."],
                          missing_evidence=[])
        self.assertTrue(case["requires_numerical_review"])
        self.assertEqual(case["brief"]["available_evidence"], ["Internal survey"])
        self.assertEqual(case["brief"]["assumptions"], [])
        self.assertIn("unknown", case["brief"]["missing_evidence"][0])
        self.assertIn("questions[0].fallback", [f["field"] for f in case["review_flags"]])
        self.assertEqual(self.client.get(self.url).json(), case)
        self.assertNotIn("10%", json.dumps(case))
        self.assertNotIn("industry averages", json.dumps(case))
        self.assertEqual(self.approve(accept=True).json()["error"], "numerical_review_required")
        self.assertEqual(self.client.post(self.url + "/approve", json=dict(
            version=1, approve=True, confirm_numerical_review=True)).status_code, 409)
        reviewed = self.client.post(self.url + "/approve", json=dict(
            version=1, approve=True, confirm_numerical_review=True, accept_assumptions=True))
        self.assertEqual(reviewed.json()["brief"]["assumptions"], [])
        self.assertFalse(reviewed.json()["requires_numerical_review"])
        self.assertEqual(self.client.post("/api/consultant/plan", json=self.key(2)).status_code, 200)
        raw = self.provider.generate.call_args.kwargs["case_json"]
        self.assertNotIn("10%", raw)
        self.assertNotIn("10 percent", raw)
        self.assertNotIn("industry averages", raw)
        self.assertNotIn("10 percent", (self.root / "usage.jsonl").read_text())

    def test_target_does_not_substantiate_equal_baseline_and_replies_are_checked(self):
        target = "Reduce missed starts by 10%."
        self.reply.return_value = discovery_reply(success_criteria=[target],
            assumptions=["The baseline is 10%."], missing_evidence=[])
        case = self.client.post("/api/cases", json={"case":target}).json()
        self.assertEqual(case["brief"]["success_criteria"], [target])
        self.assertEqual(case["brief"]["assumptions"], [])
        self.assertTrue(case["requires_numerical_review"])
        self.reply.return_value = discovery_reply(assumptions=["Assume a cost of $500."],
                                                  available_evidence=["Forty customers were surveyed."])
        url = "/api/cases/" + case["case_id"]
        changed = self.client.post(url + "/answers", json={"version":1,"answer":"No measurements yet."}).json()
        self.assertTrue(changed["requires_numerical_review"])
        self.assertEqual(changed["brief"]["assumptions"], [])
        self.assertEqual(changed["brief"]["available_evidence"], [])
        self.assertNotIn("$500", json.dumps(changed))

    def test_restored_numerical_constraint_requires_review(self):
        constraint = "Assume a budget of $500."
        self.reply.return_value = discovery_reply(constraints=[])
        case = self.client.post("/api/cases", json=CASE | {"constraints": [constraint]}).json()
        url = "/api/cases/" + case["case_id"]
        self.assertEqual(case["brief"]["constraints"], [constraint])
        self.assertIn({"field":"constraints[0]", "reason":"financial_figure", "action":"review"},
                      self.client.get(url).json()["review_flags"])
        response = self.client.post(url + "/approve", json={"version":1, "approve":True})
        self.assertEqual(response.json()["error"], "numerical_review_required")

    def test_human_scenario_requires_review_and_is_never_verified(self):
        self.start()
        scenario = "Use 12% only as a hypothetical stress test."
        edit = self.client.put(self.url + "/brief", json=dict(version=1, brief=BRIEF | {
            "assumptions": [scenario]})).json()
        self.assertEqual(edit["review_flags"], [
            {"field":"assumptions[0]", "reason":"percentage", "action":"review"}])
        self.assertEqual(self.approve(2, True).status_code, 409)
        for value in ["true", 1]:
            self.assertEqual(self.client.post(self.url + "/approve", json=dict(
                version=2, approve=True, accept_assumptions=True, confirm_numerical_review=value)).status_code, 422)
        approved = self.client.post(self.url + "/approve", json=dict(
            version=2, approve=True, accept_assumptions=True, confirm_numerical_review=True)).json()
        self.assertEqual(approved["brief"]["assumptions"], [scenario])
        self.assertNotIn(scenario, approved["brief"]["available_evidence"])
        self.provider.generate.assert_not_called()

    def test_openapi_and_explicit_approval_types(self):
        self.assertIn("/api/cases", self.client.get("/openapi.json").json()["paths"])
        self.start()
        for value in ["true", 1]:
            self.assertEqual(self.client.post(self.url + "/approve",
                json=dict(version=1, approve=value)).status_code, 422)
        self.assertEqual(self.client.post(self.url + "/approve",
            json=dict(version=1, approve=False)).status_code, 409)

    def test_intercepted_sdk_case_to_one_recommendation(self):
        runtime = ConsultantRuntime(ConsultantAgent(GeminiProvider(Settings("dummy", "test"))),
                                    "test", UsageLogger(self.root))
        app.dependency_overrides[get_runtime] = lambda: runtime
        theme = dict(need="See upcoming shifts", opportunity_hypothesis="Try a shift card.",
                     supporting=["r0", "r1"], opposing=[], complementary=[])
        outputs = [discovery_reply([QUESTION]).text,
                   discovery_reply(secondary_objectives=["Protect sleep"]).text, json.dumps(PLAN),
                   json.dumps({"themes": [theme]}),
                   strategy(candidate("Shift card", "t1.semantic0") | {
                       "rationale": "Surface the upcoming shift.", "risk": "Other shifts may be overlooked."}).text]
        responses = [httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}],
            "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10, "totalTokenCount": 30}
        }) for text in outputs]
        with patch("httpx.HTTPTransport.handle_request", side_effect=responses) as send:
            case = self.client.post("/api/cases", json=CASE).json()
            url = "/api/cases/" + case["case_id"]
            answered = self.client.post(url + "/answers", json={"version": 1, "answer": "Night staff."})
            self.assertEqual(answered.json()["status"], "review")
            approved = self.client.post(url + "/approve", json={"version": 2, "approve": True}).json()
            self.assertEqual(send.call_count, 2)
            ws = documents.create_workspace()
            result = self.client.post("/api/workflows", params={"workspace_id": ws},
                json={"case_id": case["case_id"], "version": approved["version"]}).json()
            url = "/api/workflows/" + result["workflow_id"]
            records = [dict(record_id=str(i), kind="survey", origin="direct", text=text) for i, text in
                       enumerate(["Show my next shift.", "Put the upcoming shift on the home screen."])]
            assignment = dict(capability="customer_insights", dataset="roster", records=records,
                              retain_unmatched=True)
            self.client.post(url + "/review", json=dict(version=1, task_id="t1", action="revise",
                                                         insights=assignment))
            done = self.client.post(url + "/review", json=dict(version=2, task_id="t1", action="approve"))
            self.assertEqual(send.call_count, 3)
            report = self.client.post(url + "/reason", json=dict(version=done.json()["version"],
                approve_evidence_synthesis=True, specialist_tasks=["t1"], allow_feedback_transfer=True))
            self.assertEqual(report.status_code, 200, report.text)
            self.assertEqual(report.json()["brief"]["outcome"], "recommended")
            self.assertEqual(report.json()["brief"]["recommendations"][0]["evidence_ids"], ["t1.semantic0"])
            self.assertEqual(send.call_count, 5)
            configs = [json.loads(c.args[0].content)["generationConfig"] for c in send.call_args_list]
            self.assertTrue(all("responseJsonSchema" in c for c in configs))
            self.assertIn("questions", configs[0]["responseJsonSchema"]["properties"])
            self.assertIn("deferred", configs[-1]["responseJsonSchema"]["properties"])
        self.assertEqual(len((self.root / "usage.jsonl").read_text().splitlines()), 5)
