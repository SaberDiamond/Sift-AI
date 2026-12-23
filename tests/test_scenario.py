"""Isolated, simulated figures. Strategy selection stays independent of proxy ordering."""
from copy import deepcopy
from decimal import Decimal
import unittest
from unittest.mock import patch

from app import decision, documents, planning, scenario, tasks, workflow
from tests import test_discovery as fixture
from tests.test_milestone1 import PLAN, approved_case
from tests.test_persistence import restart
from tests.test_reasoning import candidate, response, strategy

NAMES = ["Atlas", "Beacon", "Cedar Lane"]
TABLE = """Simulated. Table C1. Item Atlas Beacon Cedar Lane
Cost to build $1.2M $1.4M $0.8M
Probability the feature passes its pilot 0.40 0.5 0.8
Cost to launch if it passes $0.4M $0.6M $0.2M
Probability the launch hits its target 0.6 0.5 0.75
Added ARR if the launch hits its target $16M $8M $4M
Added ARR if the launch misses $0 $1M $1M
ARR is annual recurring revenue. Added ARR is measured two years after launch.
The cost to build is paid once."""


def parse(text=TABLE, names=NAMES):
    f = documents.Passage(document="packet.pdf", page=7, chunk_id="chunk", sha256="digest", evidence=text)
    return scenario.extract([f], names)[1].rows


class Arithmetic(unittest.TestCase):
    def test_binary(self):
        for op, expected in (("multiply", 0.02), ("subtract", -0.1)):
            self.assertEqual(tasks.calculate(op, [0.1, 0.2]), expected)
            for bad in ([True, 1], [1], [1, 2, 3], [1, "3"], [float("inf"), 4]):
                with self.assertRaises(ValueError):
                    tasks.Calculation(capability="data", operation=op, inputs=bad)

    def test_values_and_thresholds(self):
        rows = parse(names=NAMES[::-1])
        results = scenario.compare(rows)
        self.assertEqual([(o.pass_spend, o.expected_arr, o.expected_cost, o.net_arr_proxy) for o in results],
            [(1600000,3840000,1360000,2480000), (2000000,2250000,1700000,550000),
             (1000000,2600000,960000,1640000)])
        self.assertEqual(results[1].miss_probability, Decimal("0.25"))
        self.assertIn("30.8696%", results[0].sensitivity[0])
        rows[0].pilot = Decimal("0.30")
        changed = scenario.compare(rows)
        self.assertLess(changed[0].net_arr_proxy, changed[2].net_arr_proxy)
        rows[0].pilot = Decimal(0)
        rows[1].pilot = Decimal(1)
        rows[1].hit = Decimal(0)
        a,b,_ = scenario.compare(rows)
        self.assertEqual((a.expected_launch,a.net_arr_proxy), (0,-1200000))
        self.assertEqual((b.expected_arr,b.expected_cost), (1000000,2000000))
        self.assertEqual(parse(TABLE.replace("0.40","40%")), parse())

    def test_payoff_terms_must_come_from_the_same_document(self):
        f = documents.Passage(document="packet.pdf", page=7, chunk_id="table", sha256="a", evidence=TABLE)
        rules = f.model_copy(update=dict(page=13,chunk_id="rules",evidence=(
            "An option that fails its pilot does not pay its launch cost and does not "
            "earn a payoff. Payoffs are added ARR measured two years after launch, and costs are paid once.")))
        first = scenario.extract([f,rules], NAMES)[1]
        self.assertEqual(first.rules_index,1)
        rules.sha256 = "b"
        second = scenario.extract([f,rules], NAMES)[1]
        self.assertIsNone(second.rules_index)
        self.assertNotEqual(first.fingerprint,second.fingerprint)

    def test_bad_table(self):
        for old,new in (("0.40","101%"),("0.40","-0.1"),("0.5","1.01"),("$4M",""),
                        ("$0 ",""),("$8M","8"),("two years","one year"),("Beacon","Atlas")):
            with self.subTest(old=old,new=new), self.assertRaises(ValueError):
                parse(TABLE.replace(old,new))
        with self.assertRaises(ValueError):
            tasks.Calculation(capability="data", operation="expected_net_arr", inputs=[1])


class ScenarioWorkflow(unittest.TestCase):
    setUp = fixture.DiscoveryTests.setUp

    def start_review(self, text=TABLE):
        ws = documents.create_workspace()
        documents.upload(ws, "simulation.txt", text.encode())
        work = planning.step("Compare alternatives","Model added ARR","expected_net_arr",alternatives=NAMES)
        self.provider.generate.return_value = response(**(PLAN | {"workstreams":[work.model_dump()]}))
        w = self.client.post("/api/workflows", params=dict(workspace_id=ws), json=approved_case()).json()
        self.path = "/api/workflows/" + w["workflow_id"]
        self.assertEqual([t["capability"] for t in w["tasks"]], ["document","data"])
        self.assertEqual(w["tasks"][1]["dependencies"], ["t1"])
        return self.review(version=1,action="approve_plan",task_ids=["t1","t2"],search_ids=[],embedding_ids=[]).json()

    def review(self, **params):
        return self.client.post(self.path+"/review",json=params)

    def test_missing_and_declined(self):
        w = self.start_review(TABLE.replace("$16M",""))
        self.assertEqual([t["error"] for t in w["tasks"]], ["invalid_scenario","dependency_failed"])

    def test_decline(self):
        w = self.start_review()
        result = self.review(version=w["version"],task_id="t1",action="decline").json()
        self.assertEqual(result["tasks"][1]["status"],"skipped")

    def test_verified_recovery_citations_and_duplicate(self):
        w = self.start_review()
        self.assertEqual(w["status"],"awaiting_verification")
        table = w["tasks"][0]["scenario_table"]
        self.assertNotIn("comparison", w["tasks"][1])
        confirm = dict(version=w["version"],task_id="t1",action="confirm_scenario",fingerprint=table["fingerprint"])
        self.assertEqual(self.review(**(confirm | dict(fingerprint="0"*64))).status_code,409)
        self.assertEqual(self.review(version=w["version"],task_id="t1",action="verify",number="0.40",source_index=0).status_code,409)
        restart(self)
        with patch("app.workflow.run_calculation", wraps=tasks.run_calculation) as calc:
            done = self.review(**confirm).json()
            restart(self)
            self.assertEqual(self.review(**confirm).status_code,409)
            self.assertEqual(self.client.get(self.path).json()["tasks"],done["tasks"])
            calc.assert_called_once()
        self.assertEqual(len(done["tasks"][1]["comparison"]),3)
        state = workflow.current_state(workflow.config(w["workflow_id"])).values
        pool = decision.catalog("test",state)
        self.assertEqual(pool.for_simulation().scenario_support, ["t2.scenario0","t2.scenario1","t2.scenario2"])
        for i,name in enumerate(NAMES):
            item = pool.evidence[f"t2.scenario{i}"]
            self.assertFalse(item.qualified)
            self.assertIn(name,item.detail)
            self.assertEqual(item.sources, ["t1.source0"])
            self.assertIn("simulation.txt",pool.evidence[item.sources[0]].sources[0])
        for tamper in ("source","result"):
            bad = deepcopy(state)
            if tamper == "source":
                bad["tasks"][0]["result"]["findings"][0]["page"] = 5
            else:
                bad["tasks"][1]["comparison"][0]["expected_cost"] = "0"
            self.assertFalse(decision.catalog("test",bad).for_simulation().scenario_support)
        self.reply.return_value = strategy(candidate("Beacon", "t2.scenario1"))
        result = self.client.post(self.path+"/reason",json=dict(version=done["version"],
            approve_evidence_synthesis=True,specialist_tasks=[],case_simulation=True)).json()
        self.assertEqual(result["brief"]["outcome"],"conditional")
        self.assertIn("Modeled net-ARR proxy", result["brief"]["text"])
        self.assertIn("realized profit", result["brief"]["text"])
