"""Only the provider is scripted. Use real intake, approvals, graph, storage and scoring."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from app import decision, planning, tasks
from app.providers import ProviderError, _response_schema
from app.reasoning_contracts import Strategy
from tests import test_discovery as fixture
from tests.test_milestone1 import PLAN
from tests.test_persistence import restart
from tests.test_reasoning import candidate, response
from tests.test_scenario import NAMES, TABLE


class ReleaseJourney(unittest.TestCase):
    setUp = fixture.DiscoveryTests.setUp

    def prepare(self, names=NAMES):
        key = str(uuid4())
        text = TABLE
        for old, new in zip(NAMES, names):
            text = text.replace(old, new)
        if names != NAMES:
            text = text.replace("$16M", "$3M").replace("0.40", "0.25")
        url = f"/api/intake/{key}/documents/scenario.txt"
        self.assertEqual(self.client.put(url, content=text.encode()).status_code, 200)
        self.assertTrue(self.client.put(url, content=text.encode()).json()["index_hit"])
        objective = "Compare pilot proposals for " + ", ".join(names)
        brief = dict(problem=objective, primary_objective="Choose a pilot under uncertain demand",
                     success_criteria=["Check feasibility and exposure"], available_evidence=["Scenario table"])
        self.reply.return_value = fixture.discovery_reply([dict(question="Which constraint matters?",
            fallback="Preserve flexibility.")], **brief)
        intake = dict(revision=1, approve_excerpts=True)
        c = self.client.post("/api/cases", headers={"Idempotency-Key": key},
                             json=dict(case=objective, documents=intake)).json()
        self.assertEqual(c["status"], "clarifying")
        self.assertTrue(json.loads(self.reply.call_args.kwargs["context_json"])["untrusted_passages"])
        self.case = "/api/cases/" + c["case_id"]
        self.reply.return_value = fixture.discovery_reply(**brief, constraints=["Limit spending before launch"])
        answer = self.client.post(self.case+"/answers", json=dict(version=1,
            answer="Limit spending before launch.", documents=intake)).json()
        self.assertEqual(answer["status"], "review")
        self.provider.generate.assert_not_called()
        approved = self.client.post(self.case+"/approve", json=dict(version=2, approve=True,
            accept_assumptions=True, confirm_numerical_review=True)).json()
        self.assertEqual(approved["status"], "approved")
        work = planning.step("Compare launch scenarios", "Compare conditional costs and expected ARR",
                             "expected_net_arr", alternatives=names)
        self.provider.generate.return_value = response(**(PLAN | dict(summary=objective, objectives=[objective],
            workstreams=[work.model_dump()], assumptions=[], risks=[], evidence_needs=[])))
        flow = self.client.post("/api/workflows", params=dict(workspace_id=c["attachment_workspace"]),
            json=dict(case_id=c["case_id"], version=approved["version"])).json()
        self.path = "/api/workflows/" + flow["workflow_id"]
        self.assertEqual(flow["status"], "awaiting_review")
        pending = self.client.post(self.path+"/review", json=dict(action="approve_plan", version=1,
            task_ids=["t1","t2"], search_ids=[], embedding_ids=[])).json()
        self.assertEqual(pending["status"], "awaiting_verification")
        table = pending["tasks"][0]["scenario_table"]
        self.assertEqual([r["name"] for r in table["rows"]], names)
        self.assertEqual(self.client.post(self.path+"/reason",json=dict(version=pending["version"],
            approve_evidence_synthesis=True, case_simulation=True, allow_evidence_summary=True,
            specialist_tasks=[])).status_code,409)
        done = self.client.post(self.path+"/review", json=dict(action="confirm_scenario",
            task_id="t1", version=pending["version"], fingerprint=table["fingerprint"])).json()
        self.assertEqual(done["status"], "finished")
        self.assertEqual(len(done["tasks"][1]["comparison"]), 3)
        self.consent = dict(version=done["version"], approve_evidence_synthesis=True,
                            case_simulation=True, allow_evidence_summary=True, specialist_tasks=[])
        self.assertEqual(self.reply.call_count, 2)
        self.provider.generate.assert_called_once()
        return done

    def scripted(self, mode, names=NAMES):
        def generate(*, context_json, schema, **kw):
            choices = json.loads(context_json)["choices"]
            wire = _response_schema(schema, context_json)
            assert schema is Strategy
            fields = wire["$defs"]["Candidate"]["properties"]
            self.assertNotIn("option_id", fields)
            self.assertEqual(fields["support"]["items"]["enum"], choices["support"])
            self.assertEqual(fields["counterevidence"]["items"]["enum"],
                             list(json.loads(context_json)["catalog"]["evidence"]))
            self.assertNotIn("deferred", wire["properties"])
            if mode == "provider":
                raise ProviderError(503)
            options = []
            for i, name in enumerate(names):
                ref, = [k for k, summary in choices["financial"].items() if name in summary]
                option = candidate("Pilot "+name, ref) | dict(
                    rationale="Test the proposal within the simulated budget. Launch depends on pilot success.",
                    trade_off="Staging the rollout reduces exposure but slows adoption.",
                    risk="Demand remains untested outside the simulation.", impact_estimate=5-i)
                del option["option_id"], option["counterevidence"]
                options.append(option)
            if mode == "citation":
                options[0]["support"] = ["invented"]
            if mode == "duplicate":
                options[1]["title"] = options[0]["title"]
            if mode == "claim":
                options[1]["risk"] = "Guaranteed profit of $600."
            if mode == "wrong":
                options[1]["support"] = options[0]["support"]
            if mode == "counter":
                options[0]["counterevidence"] = ["outside"]
            return response(options=options, assumption_challenge="Would pilot success translate into demand?",
                            uncertainty="The launch probabilities are scenario assumptions.",
                            next_investigation="Test demand before committing launch funds.")
        return generate

    def deliver(self, mode, names=NAMES):
        self.reply.side_effect = self.scripted(mode, names)
        result = self.client.post(self.path+"/reason", json=self.consent)
        self.assertEqual(result.status_code, 200)
        return result.json()

    def exercise(self, mode, names=NAMES):
        with patch("app.workflow.run_calculation", wraps=tasks.run_calculation) as calculation:
            done = self.prepare(names)
            result = self.deliver(mode, names)
            self.assertEqual(result["fallback"], mode != "success")
            brief = result["brief"]
            self.assertEqual(len(brief["scenario_support"]), 3)
            for ref in brief["scenario_support"]:
                row = brief["evidence"][ref]
                self.assertIn("Simulated", row["financial_summary"])
                self.assertIn("scenario.txt", brief["evidence"][row["sources"][0]]["sources"][0])
            if mode == "success":
                self.assertEqual(brief["outcome"], "conditional")
                self.assertEqual(len(brief["recommendations"]), 3)
            else:
                self.assertIsNone(result["strategy"])
                self.assertEqual(brief["recommendations"], [])
                self.assertIn("Inconclusive", brief["text"])
                self.assertNotIn("$600", str(result))
                self.assertEqual(result["events"][-1]["outcome"],
                                 "provider_error" if mode=="provider" else "invalid_output")
            restart(self)
            self.assertEqual(self.client.get(self.case).json()["status"], "approved")
            again = self.client.post(self.path+"/reason", json=self.consent).json()
            self.assertEqual(again["model_calls"], 0)
            self.assertEqual(again["brief"], brief)
            history = self.client.get(self.path+"/decisions").json()
            self.assertEqual([d["result"] for d in history], [result])
            self.assertEqual(self.client.get(self.path).json()["tasks"], done["tasks"])
            self.assertEqual(self.reply.call_count, 3)
            calculation.assert_called_once()

    def test_valid_strategic_delivery(self):
        self.exercise("success")

    def test_provider_failure_other_packet(self):
        self.exercise("provider", ["Willow", "Birch", "Elm"])

    def test_untrusted_response_never_used_as_summary(self):
        for mode in ("citation", "counter", "claim", "duplicate", "wrong"):
            with self.subTest(mode=mode):
                self.reply.side_effect = None
                self.provider.reset_mock()
                self.exercise(mode)

    def test_approval_and_stale_requests_cannot_trigger_fallback(self):
        self.prepare()
        for changes in [dict(version=1), dict(approve_evidence_synthesis=False)]:
            self.assertIn(self.client.post(self.path+"/reason", json=self.consent | changes).status_code, (409,422))
        self.assertEqual(self.client.get(self.path+"/decisions").json(), [])
        self.assertEqual(self.reply.call_count, 2)

    def test_summary_omits_conflicts_simulations_and_nested_assumptions(self):
        def calculation(*inputs):
            return decision.Evidence(task_id="t", kind="calculation", qualified=True,
                detail="Calculation", sources=[inputs[0]], inputs=list(inputs))
        source = decision.Evidence(task_id="t", kind="document", qualified=True,
                                   detail="Source", sources=["table.txt"])
        pool = decision.Catalog(workflow_id="example", version=1, gaps=[], evidence={
            "source": source, "mixed": source.model_copy(update={"conflict": True}),
            "scenario": source.model_copy(update={"kind": "simulation", "qualified": False}),
            "derived": calculation("source", "assumed 5"), "nested": calculation("derived")})
        self.assertEqual(list(decision.evidence_summary(pool, "Compare").evidence), ["source"])
        del pool.evidence["nested"], pool.evidence["derived"], pool.evidence["source"]
        brief = decision.evidence_summary(pool, "Compare")
        self.assertFalse(brief.evidence)
        self.assertEqual(brief.outcome, "insufficient_evidence")
