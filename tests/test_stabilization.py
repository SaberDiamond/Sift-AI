"""Fictional PMC × PostHog regression. No external service or private inputs."""
import unittest
from unittest.mock import patch

from app import planning
from app.schemas import ExecutionPlan
from app.tasks import dollar_choices
from tests.test_milestone1 import PLAN, approved_case

from app import documents, insights, workflow
from tests.test_decision import option
from tests.test_reasoning import strategy
from tests import test_discovery as fixture
from tests.test_reasoning import candidate, response


def packet(t):
    company = t.client.post("/api/companies", json={"name": "PMC Labs"}).json()
    ws = company["workspace_id"]
    documents.upload(ws, "benefit.md", b"Annual gross benefit USD 15000.")
    documents.upload(ws, "expense.txt", b"Annual implementation expense USD 10000.")
    documents.upload(ws, "notes.md", b"Simulated interviews. Setup is confusing. Please simplify onboarding.")
    work = []

    def add(title, output, operation, **settings):
        work.append(dict(title=title, purpose=output, proposed_steps=[title], expected_deliverable=output,
                         assignment=dict(operation=operation, **settings)))

    add("Find benefit", "Cite annual gross benefit", "document", query="benefit", metric="Annual benefit USD")
    add("Find expense", "Cite annual cost", "document", query="expense", metric="Annual expense USD")
    add("Compare return", "Calculate annual ROI", "roi_percent", sources=["t1", "t2"])
    add("Retrieve interviews", "Locate feedback", "document", query="interviews")
    add("Explore customer needs", "Separate simulations", "customer_insights", sources=["t4"])
    t.provider.generate.return_value = response(summary="Assess a PostHog pilot", objectives=["Test fit"],
        assumptions=[], clarifying_questions=[], workstreams=work, evidence_needs=[], risks=[],
        next_steps=["Review the proposal"])
    brief = response(brief=dict(problem="PMC × PostHog pilot", primary_objective="Assess adoption",
                     success_criteria=["Positive return"], missing_evidence=["Direct interviews"]), questions=[])
    option = candidate("Pilot PostHog", "t3.value") | dict(rationale="The supplied benefit exceeds cost.",
                                                       risk="Adoption remains uncertain.")
    decision = response(options=[option], assumption_challenge="Validate adoption with real customers.",
                        uncertainty="No measured demand.", next_investigation="Interview users.")
    t.reply.side_effect = [brief, decision]
    return company


class Stabilization(unittest.TestCase):
    def test_packet_to_brief(self):
        t = fixture.DiscoveryTests()
        self.addCleanup(t.doCleanups)
        t.setUp()
        company = packet(t)
        post = t.client.post
        case = post("/api/cases", json=dict(case="Evaluate a PostHog pilot for PMC Labs.", company=dict(
            company_id=company["company_id"], version=1, approve_background_transfer=True))).json()
        cid = case["case_id"]
        post(f"/api/cases/{cid}/approve", json=dict(version=1, approve=True)).raise_for_status()
        w = post("/api/workflows", params=dict(workspace_id=company["workspace_id"]),
                 json=dict(case_id=cid, version=2)).json()
        path = "/api/workflows/" + w["workflow_id"]
        ids = [task["task_id"] for task in w["tasks"]]
        w = post(path + "/review", json=dict(version=1, action="approve_plan", task_ids=ids,
                 search_ids=[], embedding_ids=[])).json()
        self.assertTrue(w["tasks"][4]["result"]["simulated_themes"])
        for task, number in zip(ids, ["15000", "10000"]):
            w = post(path + "/review", json=dict(version=w["version"], task_id=task,
                     action="verify", source_index=0, number=number)).json()
        consent = dict(version=w["version"], approve_evidence_synthesis=True, specialist_tasks=[])
        self.assertEqual(post(path + "/reason", json=consent).status_code, 409)
        result = post(path + "/reason", json=consent | dict(allow_feedback_transfer=True)).json()
        brief = result["brief"]
        self.assertEqual(brief["evidence"]["t3.value"]["value"], 50)
        self.assertFalse(brief["evidence"]["t5.simulation0"]["qualified"])
        self.assertIn("Simulated", brief["text"])
        self.assertEqual(brief["recommendations"][0]["option"]["support"], ["t3.value"])
        self.assertEqual(t.reply.call_count, 2)

    def test_eight_task_proposal_rebuild(self):
        # Saved proposal topology, using synthetic dollar amounts and feedback.
        t = fixture.DiscoveryTests()
        self.addCleanup(t.doCleanups)
        t.setUp()
        ws = documents.create_workspace()
        names = ["Preflight", "Crew", "Budget Guard"]
        work = []

        def add(title, operation, **kw):
            work.append(dict(PLAN["workstreams"][0], title=f"t{len(work)+1}: {title}",
                             assignment=dict(operation=operation, **kw)))

        for i, name in enumerate(names):
            documents.upload(ws, f"cost{i}.txt",
                f"{'Estimated' if i == 1 else 'Simulated'} {name} build cost ${i+2}.4M launch cost $600K launch time five months.".encode())
            add(f"Verify {name} Costs and Timeline", "document", metric="build_cost",
                query=f"{name} build cost launch time")
        documents.upload(ws, "forecast.md", b"Projected demand and build costs of $400,000.")
        documents.upload(ws, "needs.md", b"Simulated interviews. Setup is confusing. Please simplify onboarding.")
        for i, name in enumerate(names):
            add(f"Assess {name} demand", "customer_insights", sources=[f"t{i+1}"],
                query=f"{name} simulated interviews customer need")
        add("Financial Feasibility Comparison", "unsupported", sources=["t1", "t2", "t3"])
        add("Synthesis and Trade-off Analysis", "unsupported", sources=["t4", "t5", "t6", "t7"])
        t.provider.generate.return_value = response(**(PLAN | {"workstreams": work}))
        case = approved_case()
        with patch("app.planning.normalize", side_effect=lambda plan, brief: plan):
            w = t.client.post("/api/workflows", params=dict(workspace_id=ws), json=case).json()
        path = "/api/workflows/" + w["workflow_id"]

        def review(**kw):
            return t.client.post(path + "/review", json=dict(version=w["version"], **kw))

        self.assertTrue(w["tasks"][-1]["limitation"])
        w = review(action="rebuild").json()
        self.assertEqual(w["version"], 2)
        self.assertEqual(review(action="rebuild").status_code, 409)
        self.assertEqual(t.client.get(path).json()["tasks"], w["tasks"])
        self.assertIn("Synthesis", t.client.get("/api/cases/"+case["case_id"]+"/plan").json()
                      ["plan"]["workstreams"][-1]["title"])
        t.provider.generate.assert_called_once()
        self.assertEqual([x["capability"] for x in w["tasks"]],
                         ["document"] * 4 + ["customer_insights"] + ["data"] * 3)
        self.assertTrue(all(x["status"] == "proposed" for x in w["tasks"]))
        self.assertEqual(w["tasks"][4]["dependencies"], ["t4"])
        consent = dict(action="approve_plan", task_ids=[x["task_id"] for x in w["tasks"]],
                       search_ids=[], embedding_ids=[])
        self.assertEqual(t.client.post(path+"/review", json=dict(version=1, **consent)).status_code, 409)
        # Older checkpoint without section filtering, isolated from the current cache.
        legacy = insights.classify(insights.Insights(capability="customer_insights",dataset="old",
            records=[dict(kind="survey",record_id="old",origin="simulation",text="Setup is confusing.")]), [])
        legacy.source_filter = None
        with patch("app.insights.analyze", return_value=legacy):
            w = review(**consent).json()
        self.assertEqual(review(action="refresh_insights", task_id="t5").status_code, 409)
        self.assertFalse(w["tasks"][4]["result"]["source_filter"])
        for i in range(3):
            doc = w["tasks"][i]
            self.assertEqual(len(doc["result"]["findings"]), 1)
            verify = dict(action="verify", task_id=doc["task_id"], source_index=0)
            self.assertEqual(review(**verify, number=f"{i+2}.4").status_code, 409)
            w = review(**verify, number=f"{i+2}400000").json()
            self.assertEqual(w["tasks"][i]["verification"], "pending")
            w = review(**verify, number="600000").json()
        old = w
        cfg = workflow.graph.get_state(workflow.config(w["workflow_id"])).config
        self.assertEqual(review(action="refresh_insights", task_id="t6").status_code, 409)
        with patch("app.documents.retrieve", side_effect=documents.DocumentError("Unavailable")):
            self.assertEqual(review(action="refresh_insights", task_id="t5").status_code, 409)
        self.assertEqual(t.client.get(path).json()["version"],old["version"])
        with patch("app.workflow.run_calculation") as calc, patch("app.embeddings.semantic") as external:
            w = review(action="refresh_insights", task_id="t5").json()
            calc.assert_not_called()
            external.assert_not_called()
        self.assertEqual(w["version"], old["version"]+1)
        self.assertEqual(workflow.graph.get_state(cfg).values["version"],old["version"])
        self.assertEqual(t.client.get(path).json()["version"], w["version"])
        self.assertEqual(w["tasks"][:3]+w["tasks"][5:], old["tasks"][:3]+old["tasks"][5:])
        self.assertEqual(review(action="refresh_insights", task_id="t5").status_code, 409)
        self.assertEqual(t.client.post(path+"/review",json=dict(action="refresh_insights",
                         task_id="t5",version=old["version"])).status_code,409)
        themes = w["tasks"][4]["result"]["simulated_themes"]
        self.assertTrue(themes)
        self.assertEqual({x["source"] for theme in themes for x in theme["evidence"]}, {"needs.md"})
        self.assertEqual(w["status"], "finished")
        evidence = t.client.get(path+"/evidence").json()["evidence"]
        for i in range(3):
            total = evidence[f"t{i+6}.value"]
            self.assertEqual(total["value"], (i+3)*1000000)
            self.assertEqual(total["sources"], [f"t{i+1}.build", f"t{i+1}.value"])
            self.assertFalse(total["qualified"])
            for ref in total["sources"]:
                self.assertIn(f"cost{i}.txt", evidence[evidence[ref]["sources"][0]]["sources"][0])

        def compare(ref, simulation=False):
            return t.client.post(path+"/brief",json=dict(version=w["version"], case_simulation=simulation,
                                 options=[option("Pilot", ref)])).json()

        self.assertEqual(compare("t6.value")["outcome"], "insufficient_evidence")
        for ref in ("t1.source0", "t5.simulation0", "bad"):
            self.assertEqual(compare(ref, True)["outcome"], "insufficient_evidence")
        scenario = compare("t6.value", True)
        self.assertEqual(scenario["outcome"], "conditional")
        self.assertIn("CASE SIMULATION", scenario["text"])
        self.assertFalse(scenario["evidence"]["t6.value"]["qualified"])
        self.assertEqual(compare("t6.value")["outcome"], "insufficient_evidence")
        self.assertEqual(t.client.get(path+"/evidence").json()["evidence"],evidence)
        consent = dict(version=w["version"], approve_evidence_synthesis=True,
                       specialist_tasks=[], case_simulation=True)
        self.assertEqual(t.client.post(path+"/reason",json=consent).status_code,409)
        consent.update(allow_feedback_transfer=True)
        t.reply.return_value = strategy(candidate("Pilot", "t6.value"))
        result = t.client.post(path+"/reason",json=consent).json()
        self.assertEqual(result["brief"]["outcome"],"conditional")
        self.assertEqual(result["model_calls"],1)
        strict = t.client.post(path+"/reason",json=consent | dict(case_simulation=False)).json()
        self.assertEqual(strict["model_calls"],0)
        self.assertEqual(strict["brief"]["outcome"],"insufficient_evidence")
        self.assertTrue(all(not d["stale"] for d in t.client.get(path+"/decisions").json()))

    def test_units_and_limits(self):
        self.assertEqual(dollar_choices("$2.4M USD 300 thousand $1,000 -$40 12 months"),
                         {"2400000":"$2.4M", "300000":"USD 300 thousand", "1000":"$1,000"})
        work = [planning.step("Cost", "Verify costs", "build_launch_costs", metric="Pilot"),
                planning.step("Forecast ROI", "Predict revenue", "unsupported", sources=["t1"])]
        plan = ExecutionPlan.model_validate(PLAN | {"workstreams":work})
        compiled = planning.normalize(plan, dict(fixture.BRIEF, constraints=[], secondary_objectives=[]))
        self.assertEqual([w.assignment.operation for w in compiled.workstreams],
                         ["build_launch_costs", "unsupported", "sum"])

    def test_explicit_totals_and_budget_guard(self):
        brief = dict(fixture.BRIEF, constraints=[], secondary_objectives=[])
        cost = planning.step("Retrieve feature costs", "Find inputs", "build_launch_costs", metric="Pilot")
        total = planning.step("Total investment", "Add costs", "sum", sources=["t1"])
        plan = ExecutionPlan.model_validate(PLAN | {"workstreams": [cost, total, total]})
        self.assertEqual(len(planning.normalize(plan, brief).workstreams), 2)
        interviews = planning.step("Find interviews", "Retrieve", "document", query="simulated interviews")
        analyze = planning.step("Analyze", "Find demand", "customer_insights", sources=["t1"])
        shared = ExecutionPlan.model_validate(PLAN | {"workstreams": [interviews, analyze, analyze]})
        self.assertEqual(len(planning.normalize(shared, brief).workstreams), 2)
        oversized = ExecutionPlan.model_validate(PLAN | {"workstreams": [cost] * 5})
        self.assertEqual(planning.normalize(oversized, brief).workstreams[0].assignment.operation, "unsupported")
