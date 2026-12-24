"""Only the provider is scripted. Use real intake, approvals, graph, storage and scoring."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from app import decision, planning, tasks
from app.config import Settings
from app.providers import GeminiProvider, ProviderError, _response_schema
from app.reasoning_contracts import Strategy
from tests import test_discovery as fixture
from tests.test_milestone1 import PLAN
from tests.test_persistence import restart
from tests.test_reasoning import candidate, response
from tests.test_scenario import NAMES, TABLE


class ReleaseJourney(unittest.TestCase):
    setUp = fixture.DiscoveryTests.setUp

    def prepare(self, names=NAMES, *, feedback=False):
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
        if feedback:
            notes = b"Simulated interviews. Setup is confusing. Please simplify onboarding."
            upload = self.client.put(f"/api/intake/{key}/documents/needs.md", content=notes)
            self.assertEqual(upload.status_code, 200)
        intake = dict(revision=2 if feedback else 1, approve_excerpts=True)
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
        workstreams = [work.model_dump()]
        if feedback:
            workstreams.append(planning.step("Compare needs", "Review interviews", "customer_insights").model_dump())
        self.provider.generate.return_value = response(**(PLAN | dict(summary=objective, objectives=[objective],
            workstreams=workstreams, assumptions=[], risks=[], evidence_needs=[])))
        flow = self.client.post("/api/workflows", params=dict(workspace_id=c["attachment_workspace"]),
            json=dict(case_id=c["case_id"], version=approved["version"])).json()
        self.path = "/api/workflows/" + flow["workflow_id"]
        self.assertEqual(flow["status"], "awaiting_review")
        pending = self.client.post(self.path+"/review", json=dict(action="approve_plan", version=1,
            task_ids=[task["task_id"] for task in flow["tasks"]], search_ids=[], embedding_ids=[])).json()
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
            fields = wire["properties"]["options"]["items"]["properties"]
            self.assertNotIn("option_id", fields)
            self.assertEqual(fields["support"]["items"], {"type": "string"})
            self.assertEqual(fields["counterevidence"]["items"], {"type": "string"})
            self.assertNotIn("deferred", wire["properties"])
            if mode == "provider":
                raise ProviderError(503)
            options = []
            judgments = [
                ("The simulated upside warrants a pilot if the team can tolerate upfront exposure.",
                 "Testing demand before launch limits spending but delays learning at scale.",
                 "A weak pilot could leave build costs unrecovered."),
                ("Consider a narrower rollout if it fits current implementation capacity.",
                 "The higher expected cost competes with other product priorities.",
                 "Customer willingness to switch is uncertain."),
                ("Lower build exposure preserves flexibility under the simulated assumptions.",
                 "Conserving budget may mean passing up a larger opportunity.",
                 "A favorable pilot alone cannot establish sustained demand.")]
            for i, name in enumerate(names):
                ref, = [k for k, alternative in choices["financial"].items() if name == alternative]
                rationale, trade, risk = judgments[i]
                option = candidate(name, ref) | dict(
                    rationale=rationale, trade_off=trade, risk=risk, impact_estimate=5-i)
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
            challenge = "Would pilot success translate into demand?"
            if mode == "monetary":
                options[0].update(rationale="The modeled proxy is $2.48M.", trade_off="Expected cost is $1.36M.")
                options[1]["trade_off"] = "Expected cost is $1.70M."
                options[2]["rationale"] = "Expected cost is $960K."
                challenge = "What if the $1.2M build estimate changes?"
            if mode == "ambiguous":
                options[0]["title"] = "Atlas and Beacon"
            if mode == "missing":
                options[0]["support"] = []
            return response(options=options, assumption_challenge=challenge,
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
                if mode == "monetary":
                    errors = result["events"][-1]["validation_errors"]
                    self.assertEqual([error["path"] for error in errors], [
                        "options[0].trade_off", "options[0].rationale", "options[1].trade_off",
                        "options[2].rationale", "assumption_challenge"])
                    self.assertTrue(all(e["reason"] == "financial_figure" for e in errors))
                    self.assertNotIn("What if the $1.2M", str(result))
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

    def test_sdk_strategy_shape_and_catalog_independence(self):
        # Compare the exact JSON serialized by the installed SDK, including
        # the optional feedback branch. Local conversion cannot prove acceptance.
        text = {"type": "string"}
        keys = {"type": "array", "items": text}
        option = dict(title=text, impact_estimate={"type": "integer"},
                      feasibility_estimate={"type": "integer"}, support=keys,
                      counterevidence=keys, trade_off=text, rationale=text, risk=text)

        def records(fields, optional=()):
            return {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "properties": fields,
                "required": [k for k in fields if k not in optional]}}

        fields = dict(options=records(option, ("counterevidence",)), assumption_challenge=text,
                      uncertainty=text, next_investigation=text)
        expected = dict(type="object", additionalProperties=False, properties=fields, required=list(fields))
        provider = GeminiProvider(Settings("dummy", "gemini-3.5-flash-lite"))
        for count, deferred in [(33, []), (100, []), (100, ["t1.theme0"])]:
            refs = [f"t1.source{i}" for i in range(count)]
            context = json.dumps(dict(choices=dict(support=refs[:3], financial=refs[:3], deferred=deferred),
                                      catalog=dict(evidence=dict.fromkeys(refs))))
            if deferred:
                fields["deferred"] = records(dict(evidence_id=text, reason=text))
            reply = httpx.Response(200, json={"candidates": [
                {"content": {"role": "model", "parts": [{"text": "{}"}]}}]})
            with patch("httpx.HTTPTransport.handle_request", return_value=reply) as send:
                provider.generate_structured(instruction="Offline", context_json=context, schema=Strategy)
            send.assert_called_once()
            config = json.loads(send.call_args.args[0].content)["generationConfig"]
            self.assertEqual(config["responseMimeType"], "application/json")
            self.assertNotIn("responseSchema", config)
            self.assertEqual(config["responseJsonSchema"], expected)
            self.assertEqual(_response_schema(Strategy, context), expected)

    def test_sdk_delivery_and_complexity_failure_recover_without_replay(self):
        for rejected in (False, True):
            with self.subTest(rejected=rejected):
                self.provider.reset_mock()
                self.reply.side_effect = None
                self.prepare()
                provider = GeminiProvider(Settings("dummy", "gemini-3.5-flash-lite"))
                self.reply.side_effect = provider.generate_structured

                def transport(request):
                    if rejected:
                        return httpx.Response(400, json={"error": {
                            "code": 400, "message": "Schema is too complex", "status": "INVALID_ARGUMENT"}})
                    payload = json.loads(request.content)
                    context = payload["contents"][0]["parts"][0]["text"]
                    self.assertNotIn("$", context)
                    self.assertNotIn("2,480,000", context)
                    self.assertIn("simulated_high_to_low", json.loads(context)["catalog"])
                    result = self.scripted("success")(context_json=context, schema=Strategy)
                    return httpx.Response(200, json={"candidates": [
                        {"content": {"role": "model", "parts": [{"text": result.text}]}}]})

                with patch("httpx.HTTPTransport.handle_request", side_effect=transport) as send:
                    saved = self.client.post(self.path+"/reason", json=self.consent).json()
                    self.assertEqual(saved["fallback"], rejected)
                    brief = saved["brief"]
                    self.assertEqual(len(brief["recommendations"]), 0 if rejected else 3)
                    if rejected:
                        self.assertEqual(saved["events"][0]["provider_category"], "schema_complexity")
                        self.assertIsNone(saved["strategy"])
                    else:
                        for row in brief["recommendations"]:
                            option = row["option"]
                            evidence = brief["evidence"][option["support"][0]]
                            self.assertIn(option["title"], evidence["financial_summary"])
                            self.assertEqual(evidence["kind"], "simulation")
                    restart(self)
                    replay = self.client.post(self.path+"/reason", json=self.consent).json()
                    self.assertEqual(replay["model_calls"], 0)
                    self.assertEqual(replay["brief"], brief)
                    self.assertEqual(len(self.client.get(self.path+"/decisions").json()), 1)
                    send.assert_called_once()

    def test_valid_strategic_delivery(self):
        self.exercise("success")

    def test_monetary_prose_fails_closed_even_for_matching_values(self):
        self.exercise("monetary")

    def test_customer_context_requires_consent_and_cannot_replace_financial_support(self):
        done = self.prepare(feedback=True)
        self.assertEqual([t["status"] for t in done["tasks"]], ["completed"] * 4)
        self.assertEqual(self.client.post(self.path+"/reason", json=self.consent).status_code, 409)
        self.assertEqual(self.reply.call_count, 2)
        self.consent["allow_feedback_transfer"] = True
        result = self.deliver("success")
        self.assertFalse(result["fallback"])
        context = json.loads(self.reply.call_args.kwargs["context_json"])
        evidence = context["catalog"]["evidence"]
        self.assertIn("Setup is confusing", evidence["t3.source0"]["detail"])
        self.assertEqual(evidence["t4.simulation0"]["kind"], "simulation")
        self.assertNotIn("t4.simulation0", context["choices"]["support"])
        self.assertEqual(result["brief"]["evidence"]["t3.source0"]["detail"], evidence["t3.source0"]["detail"])
        self.assertEqual(result["brief"]["outcome"], "conditional")

    def test_provider_failure_other_packet(self):
        self.exercise("provider", ["Willow", "Birch", "Elm"])

    def test_untrusted_response_never_used_as_summary(self):
        for mode in ("citation", "counter", "claim", "duplicate", "wrong", "ambiguous", "missing"):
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
