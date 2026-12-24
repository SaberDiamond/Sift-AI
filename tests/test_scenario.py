"""Isolated, simulated figures. Strategy selection stays independent of proxy ordering."""
from copy import deepcopy
from decimal import Decimal
import json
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
        self.reply.return_value = strategy(candidate("Beacon", self.refs(done)[1]))
        result = self.client.post(self.path+"/reason",json=dict(version=done["version"],
            approve_evidence_synthesis=True,specialist_tasks=[],case_simulation=True)).json()
        self.assertEqual(result["brief"]["outcome"],"conditional")
        self.assertIn("Modeled net-ARR proxy", result["brief"]["text"])
        self.assertIn("realized profit", result["brief"]["text"])

    def confirmed(self, text=TABLE):
        w = self.start_review(text)
        table = w["tasks"][0]["scenario_table"]
        done = self.review(version=w["version"], task_id="t1", action="confirm_scenario",
                           fingerprint=table["fingerprint"]).json()
        self.assertEqual(done["status"], "finished")
        self.consent = dict(version=done["version"], approve_evidence_synthesis=True,
                            specialist_tasks=[], case_simulation=True)
        return done

    def refs(self, done):
        wid = done["workflow_id"]
        state = workflow.current_state(workflow.config(wid)).values
        return decision.catalog(wid, state).for_simulation(synthesis=True).scenario_support

    def submit(self, *options):
        self.reply.return_value = strategy(*options)
        return self.client.post(self.path+"/reason", json=self.consent)

    def test_realistic_synthesis_ties_replay_and_recovery(self):
        from app.consultant import ConsultantAgent
        from app.reasoning_contracts import Strategy
        done = self.confirmed()
        refs = self.refs(done)
        options = [
            candidate("Pilot Atlas", refs[0]) | dict(option_id="Choice 1",
                rationale=("Atlas most closely aligns with a retention strategy. The simulated "
                           "interviews suggest a need for simpler onboarding, but willingness to pay "
                           "is uncertain. Launch spending depends on pilot success."),
                risk="Integration is the most demanding step.",
                trade_off="A one-time migration could slow adoption."),
            candidate("Validate Beacon", refs[1]) | dict(option_id="B.2!",
                rationale="Beacon could reduce friction for existing accounts.",
                risk="The simulated interviews may overstate the need.",
                trade_off="A narrower release defers broader platform work."),
            candidate("Explore Cedar Lane", refs[2]) | dict(option_id="3",
                rationale="Cedar Lane limits launch exposure while demand remains uncertain.",
                risk=("Integration presents the most substantial execution risk. Pilot conversion "
                      "may fall short even if early participants respond positively."),
                trade_off="A one-off review competes with engineering capacity."),
        ]
        with patch("app.workflow.run_calculation") as calc:
            response = self.submit(*options)
            self.assertEqual(response.status_code, 200)
            first = response.json()
            ranked = first["brief"]["recommendations"]
            self.assertEqual(len(ranked), 3)
            self.assertEqual(len({r["score"] for r in ranked}), 1)
            ids = [r["option"]["option_id"] for r in ranked]
            self.assertEqual(len(set(ids)), 3)
            self.assertEqual(set(ids), {o["option_id"] for o in first["strategy"]["options"]})
            wid = done["workflow_id"]
            state = workflow.current_state(workflow.config(wid)).values
            pool = decision.catalog(wid, state).for_simulation(synthesis=True)
            for o in options:
                del o["option_id"]
            reverse = Strategy.model_validate_json(strategy(*reversed(options)).text, strict=True)
            brief = decision.synthesize(pool, state["planning"],
                                        ConsultantAgent.comparison(reverse, pool), estimator="model")
            self.assertEqual(ids, [r.option.option_id for r in brief.recommendations])
            restart(self)
            replay = self.client.post(self.path+"/reason", json=self.consent).json()
            self.assertEqual(replay["model_calls"], 0)
            history = self.client.get(self.path+"/decisions").json()
            self.assertEqual([item["result"] for item in history], [first])
            self.reply.assert_called_once()
            calc.assert_not_called()

    def test_multiple_quantity_claims_with_confirmed_references(self):
        refs = self.refs(self.confirmed())
        options = [candidate(name, ref) for name, ref in zip(NAMES, refs)]
        options[0]["rationale"] = "The most durable option is Atlas. Most surveyed customers prefer this."
        options[2]["risk"] = "A one-time migration may slow onboarding. The implementation costs twice as much."
        response = self.submit(*options)
        self.assertEqual(response.status_code, 502)
        event = response.json()["events"][0]
        self.assertEqual(event["validation_count"], 2)
        self.assertEqual(event["validation_errors"], [
            dict(path=path, stage="qualitative", reason="quantity_word")
            for path in ("options[0].rationale", "options[2].risk")])
        self.assertEqual(self.client.get(self.path+"/decisions").json(), [])
        self.reply.assert_called_once()

    def test_duplicate_row_and_wrong_attribution_fail_before_save(self):
        refs = self.refs(self.confirmed())
        for second in (candidate("Reconsider Atlas", refs[0]), candidate("Beacon", refs[2])):
            result = self.submit(candidate("Pilot Atlas", refs[0]), second, candidate("Cedar Lane", refs[2]))
            self.assertEqual(result.status_code, 502)
            event = result.json()["events"][0]
            self.assertEqual(event["validation_errors"][0],
                             dict(path="options[1].support", stage="evidence", reason="evidence_check"))
        self.assertEqual(self.client.get(self.path+"/decisions").json(), [])

    def test_bounded_diagnostics_in_activity_and_log(self):
        from app.providers import ProviderResult
        from app.schemas import TokenUsage
        done = self.confirmed()
        refs = self.refs(done)
        private = "PRIVATE_SENTINEL"
        bad = [candidate(name, ref) | dict(option_id=9, risk=private+" 12%",
                                          trade_off=private+" $250.") for name, ref in zip(NAMES, refs)]
        bad[-1][private] = private
        result = self.submit(*bad)
        self.assertEqual(result.status_code, 502)
        event = result.json()["events"][0]
        errors = event["validation_errors"]
        self.assertEqual((event["validation_count"],len(errors)), (10,5))
        self.assertIn(dict(path="options[0].option_id", stage="schema", reason="string_type"), errors)
        self.assertIn(dict(path="options[0].trade_off", stage="qualitative", reason="financial_figure"), errors)
        self.assertIn(dict(path="options[0].risk", stage="qualitative", reason="percentage"), errors)
        activity = self.client.get("/api/cases/"+done["case_id"]+"/activity")
        log = (self.root/"usage.jsonl").read_text()
        for stored in (activity.json()["events"][-1], json.loads(log.splitlines()[-1])):
            for key in ("validation_count","validation_errors","contract_revision"):
                self.assertEqual(stored[key], event[key])
        self.assertNotIn(private, result.text+activity.text+log)
        self.reply.return_value = ProviderResult("{" + private, TokenUsage())
        invalid = self.client.post(self.path+"/reason", json=self.consent)
        parsed = invalid.json()["events"][0]
        self.assertEqual(parsed["validation_errors"], [dict(path="response",stage="parsing",reason="json_invalid")])
        self.assertRegex(parsed["contract_revision"], "^[a-f0-9]{16}$")
        self.assertEqual(parsed["contract_revision"], event["contract_revision"])
        self.assertNotIn(private, invalid.text+(self.root/"usage.jsonl").read_text())

    def test_financial_rows_reopen_and_revalidate_cache(self):
        from app import reasoning
        done = self.confirmed()
        refs = self.refs(done)
        with patch("app.workflow.run_calculation") as calc:
            first = self.submit(*(candidate(name, ref) for name, ref in zip(NAMES, refs)))
            self.assertEqual(first.status_code, 200)
            result = first.json()
            brief = result["brief"]
            context = json.loads(self.reply.call_args.kwargs["context_json"])
            catalog = context["catalog"]
            self.assertEqual(context["choices"]["financial"], dict(zip(refs, NAMES)))
            self.assertEqual(catalog["scenario_support"], refs)
            order = catalog["simulated_high_to_low"]
            self.assertEqual(order["expected_added_arr"], [["Atlas"], ["Cedar Lane"], ["Beacon"]])
            self.assertEqual(order["expected_cost"], [["Beacon"], ["Atlas"], ["Cedar Lane"]])
            self.assertEqual(order["modeled_net_arr_proxy"], [["Atlas"], ["Cedar Lane"], ["Beacon"]])
            self.assertEqual(order["pilot_pass_probability"], [["Cedar Lane"], ["Beacon"], ["Atlas"]])
            self.assertTrue(catalog["evidence"][refs[0]]["has_proxy_crossover"])
            self.assertNotIn("$", json.dumps(catalog))
            self.assertNotIn("2,480,000", json.dumps(context))
            self.assertIn("$16M", brief["evidence"]["t1.source0"]["detail"])
            self.assertEqual(brief["outcome"], "conditional")
            amounts = [("3,840,000","1,360,000","2,480,000"), ("2,250,000","1,700,000","550,000"),
                       ("2,600,000","960,000","1,640,000")]
            for name, ref, (arr, cost, proxy) in zip(NAMES, refs, amounts):
                item = brief["evidence"][ref]
                projected = catalog["evidence"][ref]
                self.assertEqual(projected["sources"], item["sources"])
                self.assertEqual(projected["proxy_sign"], "positive")
                self.assertFalse({"financial_summary", "value", "detail"} & projected.keys())
                self.assertIn("Expected cost:", item["detail"])
                self.assertFalse(item["qualified"])
                self.assertEqual(item["sources"], ["t1.source0"])
                self.assertIn("simulation.txt", brief["evidence"]["t1.source0"]["sources"][0])
                summary = item["financial_summary"]
                self.assertIn(f"Simulated · {name} · USD", summary)
                self.assertIn(f"Expected added ARR two years after launch {arr}", summary)
                self.assertIn(f"Expected cost {cost}", summary)
                self.assertIn(f"Modeled net-ARR proxy {proxy}", summary)
                self.assertIn(summary, brief["text"])
            self.assertEqual(result["model_calls"], 1)
            restart(self)
            history = self.client.get(self.path+"/decisions").json()
            self.assertEqual(history[0]["result"], result)
            for _ in range(2):
                replay = self.client.post(self.path+"/reason", json=self.consent).json()
                self.assertEqual(replay["model_calls"], 0)
            cached = next(v for k,v in reasoning.cache.items() if k[0] == done["workflow_id"])
            cached.options[0].support = [refs[1]]
            self.assertEqual(self.client.post(self.path+"/reason", json=self.consent).status_code, 502)
            cached.options[0].support = [refs[0]]
            cached.options[0].risk = "Cost is $42."
            self.assertEqual(self.client.post(self.path+"/reason", json=self.consent).status_code, 502)
            self.assertEqual(self.client.get(self.path+"/decisions").json(), history)
            calc.assert_not_called()
            self.reply.assert_called_once()

    def test_simulation_context_preserves_ties_and_downside(self):
        done = self.confirmed(TABLE.replace("$1.4M", "$1.2M").replace("$16M", "$3M"))
        refs = self.refs(done)
        result = self.submit(*(candidate(name, ref) for name, ref in zip(NAMES, refs)))
        self.assertEqual(result.status_code, 200)
        catalog = json.loads(self.reply.call_args.kwargs["context_json"])["catalog"]
        self.assertEqual(catalog["simulated_high_to_low"]["upfront_build_cost"],
                         [["Atlas", "Beacon"], ["Cedar Lane"]])
        self.assertEqual(catalog["evidence"][refs[0]]["proxy_sign"], "negative")
        self.assertLess(result.json()["brief"]["evidence"][refs[0]]["value"], 0)

    def test_reject_misattribution_or_untrusted_financial_fields(self):
        refs = self.refs(self.confirmed())
        base = candidate("Atlas", refs[0])
        for changes in [dict(title="Fund Beacon"), dict(title="Atlas and Beacon"),
                        dict(support=[]), dict(support=refs[:2]), dict(support=["t1.source0"]),
                        dict(support=["t2.scenario0"]), dict(support=[refs[1]]),
                        dict(support=[refs[0]+".profit"]), dict(support=["missing"]),
                        dict(metric="profit"), dict(financial_summary="Fake"), dict(amount=2480000)]:
            with self.subTest(index=self.reply.call_count):
                self.assertEqual(self.submit(base | changes).status_code, 502)
        self.assertEqual(self.client.get(self.path+"/decisions").json(), [])

    def test_keep_all_generated_prose_qualitative(self):
        from app.reasoning_contracts import Strategy
        base = candidate("Atlas", self.refs(self.confirmed())[0])
        for field in ("rationale", "trade_off", "risk", "title"):
            text = "Atlas has a simulated net-ARR proxy of $2.48M."
            rejected = self.submit(base | {field:text})
            self.assertEqual(rejected.status_code, 502)
            self.assertNotIn(text, rejected.text)
            self.assertEqual(rejected.json()["events"][0]["validation_reason"], "financial_figure")
        for text in ("Guaranteed returns", "Earned revenue", "Verified ARR", "High ROI",
                     "Reliable profitability", "Realized revenue", "USD 3690K", "Costs £3.690 million"):
            self.assertEqual(self.submit(base | dict(risk=text)).status_code, 502)
        ordinary = strategy(candidate() | dict(rationale="Costs $3,690,000."))
        with self.assertRaises(ValueError):
            Strategy.model_validate_json(ordinary.text, strict=True)
        self.assertEqual(self.client.get(self.path+"/decisions").json(), [])

    def test_ordinary_mode_allows_separate_qualitative_support(self):
        from app.consultant import ConsultantAgent
        from app.reasoning_contracts import Strategy
        done = self.confirmed()
        wid = done["workflow_id"]
        pool = decision.catalog(wid, workflow.current_state(workflow.config(wid)).values)
        pool.evidence["other"] = decision.Evidence(task_id="t3", kind="document",
                                                   detail="Preference for quiet alerts", qualified=True)
        ordinary = Strategy.model_validate_json(strategy(candidate("Alerts", "other")).text)
        self.assertIsNotNone(ConsultantAgent.comparison(ordinary, pool))
        ordinary.options[0].support = ["t2.scenario0"]
        with self.assertRaises(ValueError):
            ConsultantAgent.comparison(ordinary, pool)

    def test_stale_and_cross_workflow_references(self):
        done = self.confirmed()
        old = self.refs(done)[0]
        wid = done["workflow_id"]
        state = workflow.current_state(workflow.config(wid)).values
        stale = decision.catalog(wid, state | dict(version=done["version"]-1)).for_simulation(synthesis=True)
        self.assertNotIn(old, stale.scenario_support)
        self.assertEqual(self.client.post(self.path+"/reason", json=self.consent | {"version":1}).status_code,409)
        documents.remove(done["workspace_id"], "simulation.txt")
        self.assertEqual(self.client.post(self.path+"/reason", json=self.consent).status_code,409)
        self.reply.assert_not_called()
        other = self.confirmed()
        self.assertNotEqual(other["workflow_id"], wid)
        self.assertNotIn(old, self.refs(other))
        for ref in (old, stale.scenario_support[0]):
            self.assertEqual(self.submit(candidate("Atlas", ref)).status_code, 502)
