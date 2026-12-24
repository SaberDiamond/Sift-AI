import json
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

from pydantic import ValidationError

from app.config import Settings
from app.providers import GeminiProvider, ProviderError, ProviderResult
from app.reasoning_contracts import CustomerReview, ResearchReview, Strategy
from app.schemas import TokenUsage
from app.usage import UsageLogger
from app.main import app, get_runtime
from tests import test_decision as fixtures
from tests.test_insights import record


def response(**kwargs):
    return ProviderResult(json.dumps(kwargs), TokenUsage(input_tokens=100, output_tokens=20,
                                                         thought_tokens=5, total_tokens=125))


def candidate(name="Alerts", ref="t3.theme1"):
    return dict(fixtures.option(name, ref), rationale="Test control over interruptions.",
                risk="Settings could be confusing.", counterevidence=[])


def strategy(*options):
    return response(options=options, assumption_challenge="Is frequency really the problem?",
                    uncertainty="Adoption remains unclear.", next_investigation="Test a prototype.")


def feedback(supporting, opposing):
    return response(themes=[dict(need="Control interruptions", supporting=supporting,
                                 opposing=opposing, opportunity_hypothesis="Pilot quiet hours.")])


LIVE_TENSION = (
    "Source zero states that urgent shift changes always bypass quiet hours by default on mobile, "
    "whereas source one asserts that default settings suppress urgent shift changes during scheduled quiet hours."
)


class JudgmentTests(unittest.TestCase):
    def test_qualitative_idioms_do_not_mask_claims(self):
        for phrase, claim in [
            ("The most demanding step is integration.", "Most customers demand integration."),
            ("Integration is the most complex step.", "Integration is the most complex step for 75% of teams."),
            ("A one-time migration may delay adoption.", "A one-time migration costs $900."),
            ("A one-off review could slow launch.", "A one-off review takes four hours."),
            ("The most likely risk is confusion.", "The most likely risk affects seven customers."),
            ("A one-time cost is possible.", "A one-time change doubles throughput."),
            ("Projected ARR remains uncertain.", "Verified ARR improved."),
            ("Demand is unproven.", "Guaranteed revenue is substantial."),
            ("Compare costs cautiously.", "We expect positive ROI."),
            ("Pilot results may vary.", "Profitability is assured."),
        ]:
            with self.subTest(phrase=phrase):
                result = Strategy.model_validate_json(strategy(candidate() | dict(risk=phrase)).text, strict=True)
                self.assertEqual(result.options[0].risk, phrase)
                with self.assertRaises(ValidationError):
                    Strategy.model_validate_json(strategy(candidate() | dict(risk=claim)).text, strict=True)

    def test_strategic_comparisons_and_measurable_claims(self):
        pairs = [
            ("This is the strongest strategic option.", "Most surveyed customers prefer this."),
            ("Integration presents the most significant execution risk.", "Half of users experienced the issue."),
            ("A one-time migration may slow onboarding.", "Revenue could double."),
            ("The alternative has higher implementation complexity.", "The implementation costs twice as much."),
            ("This is the most durable strategic option.", "80% of customers would adopt the feature."),
            ("It most closely aligns with our strategy.", "In interviews, most monthly users agreed."),
            ("It protects what matters most.", "It protects most of our revenue."),
            ("This is the most cost-effective path.", "This is the most costly path at $20 per user."),
            ("The safer one still carries risk.", "One paying customer requested this."),
            ("One of the most significant risks is adoption.", "One of the surveyed customers requested this."),
            ("The team should double-check integration risk.", "Doubling revenue looks achievable."),
            ("This is the most likely to succeed.", "This would halve latency."),
            ("The most practical solution is staged rollout.", "Conversion could grow tenfold."),
            ("The most developer-friendly option reduces friction.", "The most durable option cuts costs by a third."),
            ("The most promising customer opportunity is retention.", "The most users prefer this option."),
        ]
        for good, bad in pairs:
            with self.subTest(good=good):
                option = candidate() | dict(rationale=good, risk=good)
                parsed = Strategy.model_validate_json(strategy(option).text, strict=True)
                self.assertEqual(parsed.options[0].rationale, good)
                for risk in (bad, good + " " + bad):
                    with self.assertRaises(ValidationError):
                        Strategy.model_validate_json(strategy(option | dict(risk=risk)).text, strict=True)

    def test_generation_schema_and_stable_option_identity(self):
        fields = Strategy.model_json_schema()["$defs"]["Candidate"]
        self.assertNotIn("option_id", fields["properties"])
        self.assertNotIn("option_id", fields["required"])
        self.assertEqual(fields["properties"]["title"]["maxLength"], 120)
        option = candidate("Pilot quiet hours")
        del option["option_id"]
        def parse(item):
            return Strategy.model_validate_json(strategy(item).text, strict=True).options[0]
        identity = parse(option).option_id
        for label in ("3", "Option 3", "Pilot #3!", "A.2"):
            self.assertEqual(parse(option | dict(option_id=label)).option_id, identity)
        for bad in (dict(title="A"*121), dict(option_id=42), dict(option_id=None)):
            with self.assertRaises(ValidationError):
                parse(option | bad)
        self.assertEqual(parse(option | dict(title="PILOT quiet-hours!")).option_id, identity)
        with self.assertRaises(ValidationError):
            Strategy.model_validate_json(strategy(option, option | dict(title="PILOT quiet-hours!")).text)

    def test_risk_uses_dated_sources_without_suppressing_quantitative_checks(self):
        option = candidate("Pilot", "t1.source0")
        for risk in ("Source zero describes version 2.1 before 2025-08-17.",
                     "A one-size-fits-all pilot could miss changes in Q1 2027.",
                     "Check t1.source0 against the March 12, 2025 release.",
                     "An unknown attendance baseline makes impact uncertain."):
            with self.subTest(risk=risk):
                result = Strategy.model_validate_json(strategy(option | {"risk": risk}).text, strict=True)
                self.assertEqual(result.options[0].risk, risk)
        for risk in ("Source one contradicts the release.", "See t1.source1 for details.",
                     "Source zero predicts 8% churn in 2027.", "In Q1 2027 we may lose USD 1300.",
                     "Before 2025-08-17 we lost 35 users.",
                     "Assume ten percent absenteeism.", "Assume 25 additional support tickets.",
                     "Version 2.1 doubles latency.", "Implementation could cost £250."):
            with self.subTest(risk=risk), self.assertRaises(ValidationError):
                Strategy.model_validate_json(strategy(option | {"risk": risk}).text, strict=True)

    def test_numerical_context_across_agents(self):
        research = ResearchReview(assessments=[dict(source_id="t1.source0", relevance="high",
            credibility="limited", rationale="Source 0 covers v2.1.3 on 2025-09-30.",
            implication="Recheck t1.source0 in Q2 2026.")], contradictions=[])
        self.assertEqual(research.assessments[0].source_id, "t1.source0")
        CustomerReview(themes=[dict(need="r0 describes a two-step flow in version 3.2.",
            opportunity_hypothesis="Compare two options.", supporting=["r0"], opposing=[])])
        Strategy.model_validate_json(strategy(candidate("Phase one") | {
            "trade_off": "Compare option 2 with the March 12, 2025 release.",
            "risk": "One of the alternatives may delay rollout in 2026."}).text)

    def test_reject_unlinked_inline_labels(self):
        for text in ["Source two disagrees.", "t9.source0 disagrees.", "Source 1 disagrees."]:
            with self.subTest(text=text), self.assertRaises(ValidationError):
                ResearchReview(assessments=[dict(source_id="t1.source0", relevance="high",
                    credibility="limited", rationale=text, implication="Check scope")], contradictions=[])
        with self.assertRaises(ValidationError):
            CustomerReview(themes=[dict(need="r5 describes friction.", opportunity_hypothesis="Test.",
                                        supporting=["r0"], opposing=[])])
        with self.assertRaises(ValidationError):
            Strategy.model_validate_json(strategy(candidate() | {"risk": "See t1.value."}).text)

    def test_reject_unverified_metrics_across_agents(self):
        for text in ["In 2025 revenue grew by 35%.", "Version 2.1 saved $100.",
                     "Two hundred customers agree.", "Gained 500 users.", "Cost USD 450.",
                     "Runs in 2025 milliseconds.", "Latency fell by twenty percent.",
                     "Version 2 is 3x faster.", "Double retention.", "One customer complained."]:
            with self.subTest(text=text):
                with self.assertRaises(ValidationError):
                    ResearchReview(assessments=[dict(source_id="t1.source0", relevance="high",
                        credibility="limited", rationale=text, implication="Check scope")], contradictions=[])
                with self.assertRaises(ValidationError):
                    CustomerReview(themes=[dict(need=text, opportunity_hypothesis="Test.",
                                                 supporting=["r0"], opposing=[])])
                with self.assertRaises(ValidationError):
                    Strategy.model_validate_json(strategy(candidate() | {"trade_off": text}).text)


class ReasoningTests(unittest.TestCase):
    setUp = fixtures.DecisionTests.setUp
    review = fixtures.DecisionTests.review
    finish = fixtures.DecisionTests.finish

    def request(self, ids=None, **kwargs):
        body = dict(version=self.version, approve_evidence_synthesis=True,
                    specialist_tasks=ids or [], allow_feedback_transfer=True)
        return self.client.post(self.url + "/reason", json=body | kwargs)

    def test_explicit_approvals_before_any_calls(self):
        self.assertEqual(self.request().status_code, 409)
        self.finish()
        self.assertEqual(self.request(approve_evidence_synthesis=1).status_code, 422)
        self.assertEqual(self.request(["t3"], allow_feedback_transfer=False).status_code, 409)
        self.assertEqual(self.request(["t3", "t4"]).status_code, 409)
        self.assertEqual(self.request(version=1).status_code, 409)
        self.provider.generate_structured.assert_not_called()

    @patch.dict(os.environ, GEMINI_INPUT_USD_PER_MILLION="1", GEMINI_OUTPUT_USD_PER_MILLION="4")
    def test_shortlist_cache_cost_and_attribution(self):
        self.finish()
        call = self.provider.generate_structured
        call.side_effect = [feedback(["r4"], []), strategy(candidate("Controls", "t3.semantic0"),
                                                           candidate("Pilot", "t1.value"))]
        result = self.request(["t3"]).json()
        self.assertEqual(result["brief"]["outcome"], "recommended")
        self.assertEqual(result["feedback_references"]["t3"]["r4"], "S5")
        self.assertNotIn("r5", result["feedback_references"]["t3"])
        self.assertIn("direct | sample | S5", result["brief"]["evidence"]["t3.semantic0"]["sources"])
        self.assertEqual([e["agent"] for e in result["events"]], ["customer_insights", "consultant"])
        self.assertEqual(result["events"][0]["estimated_cost_usd"], 0.0002)
        self.assertEqual(result["model_calls"], 2)
        self.assertNotIn("Users would buy", call.call_args_list[0].kwargs["context_json"])
        self.assertIn("Control interruptions", call.call_args.kwargs["context_json"])
        again = self.request(["t3"]).json()
        self.assertEqual(again["model_calls"], 0)
        self.assertTrue(all(e["cache_hit"] for e in again["events"]))
        self.assertEqual(call.call_count, 2)
        fixtures.documents.upload(self.workspace, "pilot.md", b"Updated")
        self.assertEqual(self.request(["t3"]).status_code, 409)

    def test_conflicting_feedback_cannot_be_repackaged(self):
        self.finish()
        self.provider.generate_structured.side_effect = [
            feedback(["r0"], ["r2"]), strategy(candidate("Pilot", "t1.value"),
                                               candidate("Export", "t3.semantic0"))]
        brief = self.request(["t3"]).json()["brief"]
        self.assertTrue(brief["evidence"]["t3.semantic0"]["conflict"])
        self.assertEqual(brief["outcome"], "recommended")
        self.assertEqual([a["option"]["title"] for a in brief["recommendations"]], ["Pilot"])

    def test_no_keyword_needed_and_no_forced_options(self):
        self.review("t1", "revise", insights=dict(capability="customer_insights", dataset="survey",
                    records=[record("A", "The chimes wake my baby."), record("B", "The bells interrupt naps.")],
                    retain_unmatched=True))
        self.review("t1", "approve")
        for key in ("t2", "t3", "t4"):
            self.review(key, "reject")
        self.provider.generate_structured.side_effect = [feedback(["r0", "r1"], []), strategy()]
        result = self.request(["t1"]).json()
        self.assertIn("records: 2", result["brief"]["evidence"]["t1.semantic0"]["detail"])
        self.assertEqual(result["brief"]["recommendations"], [])
        self.assertIsNotNone(result["strategy"])

    def test_invalid_refs_and_quantities_are_sanitized_and_not_cached(self):
        self.finish()
        for bad in [candidate("Fake", "t4.value"), candidate("Double retention"),
                    candidate() | {"risk": "Loss of 99% PRIVATE"}, candidate("Idea", "t3.theme1.idea")]:
            self.provider.generate_structured.return_value = strategy(bad)
            res = self.request()
            self.assertEqual(res.status_code, 502)
            self.assertEqual(res.json()["events"][0]["usage"]["input_tokens"], 100)
            self.assertNotIn("PRIVATE", res.text + str(self.logger.record.call_args))
        for refs in [["r5"], ["r0", "r0"]]:
            self.provider.generate_structured.return_value = feedback(refs, [])
            self.assertEqual(self.request(["t3"]).status_code, 502)

    def test_safe_validation_reasons_in_api_and_activity(self):
        self.finish()
        for risk, reason in [("Estimated decline of 11%", "percentage"),
                             ("Budget may exceed $400", "financial_figure"),
                             ("Delays of 15 minutes", "count_or_measurement"),
                             ("A 3x slowdown", "numeric_literal"),
                             ("Double handling time", "quantity_word"),
                             ('An unsupported "claim"', "inline_markup")]:
            with self.subTest(reason=reason):
                self.provider.generate_structured.return_value = strategy(
                    candidate() | {"risk": "PRIVATE_SENTINEL " + risk})
                res = self.request()
                self.assertEqual(res.status_code, 502)
                event = res.json()["events"][-1]
                self.assertEqual(event["validation_path"], "options[0].risk")
                self.assertEqual(event["validation_reason"], reason)
                self.assertEqual(self.logger.record.call_args.kwargs["validation_reason"], reason)
                cid = self.client.get(self.url).json()["case_id"]
                activity = self.client.get("/api/cases/" + cid + "/activity")
                self.assertEqual(activity.json()["events"][-1]["validation_reason"], reason)
                self.assertNotIn("PRIVATE_SENTINEL", res.text + activity.text + str(self.logger.record.call_args))
        self.provider.generate_structured.return_value = strategy(candidate() | {"PRIVATE_KEY": "PRIVATE_VALUE"})
        res = self.request()
        self.assertEqual(res.json()["events"][-1]["validation_reason"], "extra_forbidden")
        self.assertNotIn("PRIVATE", res.text + str(self.logger.record.call_args))
        self.provider.generate_structured.return_value = strategy(candidate() | {"risk": "See t9.source0."})
        self.assertEqual(self.request().json()["events"][-1]["validation_reason"], "unlinked_reference")
        self.provider.generate_structured.return_value = strategy(candidate("Fake", "t9.value"))
        self.assertEqual(self.request().json()["events"][-1]["validation_reason"], "evidence_check")

    def test_provider_failure(self):
        self.finish()
        self.provider.generate_structured.side_effect = ProviderError(429)
        res = self.request()
        self.assertEqual(res.status_code, 502)
        self.assertEqual(res.json()["events"][0]["provider_category"], "quota_or_rate_limit")
        self.provider.generate_structured.assert_called_once()

    def test_combined_graph_and_safe_ledger(self):
        self.review("t1", "revise", research=dict(capability="research", query="availability"))
        self.review("t2", "revise", insights=dict(capability="customer_insights", dataset="survey",
                    records=[record("private-id", "The chimes wake my baby."),
                             record("B", "The bells interrupt naps.")], retain_unmatched=True))
        self.review("t3", "revise", document=dict(capability="document", query="annual benefit"))
        for tid in ["t1", "t2", "t3"]:
            self.review(tid, "approve")
        tool = Mock(search=AsyncMock(return_value=[
            dict(title="News", url="https://example.org/pilot", evidence="Pilot open")]))
        with patch("app.research.configured_tool", return_value=tool):
            self.review("t4", "reject")
        runtime = app.dependency_overrides[get_runtime]()
        app.dependency_overrides[get_runtime] = lambda: fixtures.ConsultantRuntime(
            runtime.agent, runtime.model, UsageLogger(fixtures.documents.ROOT))
        call = self.provider.generate_structured
        call.side_effect = [
            response(assessments=[dict(source_id="t1.source0", relevance="partial",
                     credibility="limited", rationale="Unclear market", implication="Check pilot scope")],
                     contradictions=[]),
            feedback(["r0", "r1"], []),
            strategy(candidate("Quiet hours", "t2.semantic0"), candidate("Pilot", "t3.source0"))]
        result = self.request(["t1", "t2"]).json()
        self.assertEqual(result["model_calls"], 3)
        self.assertEqual(result["brief"]["evidence"]["t2.semantic0"]["supporting_direct_records"], 2)
        self.assertEqual(len(result["brief"]["recommendations"]), 2)
        context = json.loads(call.call_args.kwargs["context_json"])
        self.assertEqual(set(context["interpretations"]), {"t1", "t2"})
        self.assertFalse(context["catalog"]["evidence"]["t1.source0"]["qualified"])
        self.assertNotIn("private-id", call.call_args_list[1].kwargs["context_json"])
        log = (fixtures.documents.ROOT / "usage.jsonl").read_text()
        self.assertEqual([json.loads(row)["agent"] for row in log.splitlines()],
                         ["research", "customer_insights", "consultant"])
        for private in ("private-id", "chimes", "Quiet hours", "example.org", "Pilot open"):
            self.assertNotIn(private, log)

    def test_semantic_conflict_cannot_be_hidden_by_duplicate_theme(self):
        self.finish()
        theme = json.loads(feedback(["r4"], []).text)["themes"][0]
        self.provider.generate_structured.side_effect = [
            response(themes=[theme, theme | {"opposing": ["r0"]}]),
            strategy(candidate("Pilot", "t1.value"), candidate("Alerts", "t3.semantic0"))]
        result = self.request(["t3"]).json()
        self.assertTrue(result["brief"]["evidence"]["t3.semantic0"]["conflict"])
        self.assertTrue(result["brief"]["evidence"]["t3.theme1"]["conflict"])
        self.assertEqual([a["option"]["title"] for a in result["brief"]["recommendations"]], ["Pilot"])

    def test_research_conflict_and_no_promotion(self):
        self.review("t1", "revise", research=dict(capability="research", query="urgent alerts in quiet hours"))
        self.review("t1", "approve")
        tool = Mock(search=AsyncMock(return_value=[
            dict(title="A", url="https://example.org/a", evidence="Urgent changes bypass quiet hours."),
            dict(title="B", url="https://example.org/b", evidence="Urgent changes are suppressed.")]))
        with patch("app.research.configured_tool", return_value=tool):
            for key in ("t2", "t3", "t4"):
                self.review(key, "reject")
        keys = ["t1.source0", "t1.source1"]
        assessments = [dict(source_id=k, relevance="high", credibility="limited",
                        rationale="Scope unclear", implication="Check timing") for k in keys]
        call = self.provider.generate_structured
        call.return_value = response(assessments=assessments, contradictions=[
            dict(sources=keys + ["t9.fake"], tension="Timing differs")])
        self.assertEqual(self.request(["t1"]).status_code, 502)
        call.return_value = response(assessments=assessments, contradictions=[
            dict(sources=keys, tension=LIVE_TENSION)])
        result = self.request(["t1"]).json()
        self.assertEqual(result["interpretations"]["t1"]["contradictions"],
                         [dict(sources=keys, tension=LIVE_TENSION)])
        self.assertEqual(result["model_calls"], 1)
        self.assertTrue(all(e["conflict"] and not e["qualified"] for e in result["brief"]["evidence"].values()))
        self.assertEqual(self.client.get(self.url).json()["tasks"][0]["tool_invocations"], 1)
        tool.search.assert_awaited_once()

    def test_complementary_feedback_is_a_condition_not_an_opposing_vote(self):
        self.review("t1", "revise", insights=dict(capability="customer_insights", dataset="survey",
            retain_unmatched=True, records=[record("A", "Mute routine chatter."),
                record("B", "Silence routine messages at night."), record("C", "Keep urgent calls audible.")]))
        self.review("t1", "approve")
        for tid in ["t2", "t3", "t4"]:
            self.review(tid, "reject")
        theme = json.loads(feedback(["r0", "r1"], []).text)["themes"][0]
        call = self.provider.generate_structured
        for invalid in [["r1"], ["r3"]]:
            call.return_value = response(themes=[theme | dict(complementary=invalid)])
            self.assertEqual(self.request(["t1"]).status_code, 502)
        call.side_effect = [response(themes=[theme | dict(complementary=["r2"])]),
                            strategy(candidate("Quiet hours", "t1.semantic0"))]
        brief = self.request(["t1"]).json()["brief"]
        entry = brief["evidence"]["t1.semantic0"]
        self.assertFalse(entry["conflict"])
        self.assertEqual(entry["supporting_direct_records"], 2)
        self.assertEqual(entry["complementary_sources"], ["direct | survey | C"])
        self.assertEqual(brief["outcome"], "conditional")
        self.assertIn("coverage 2/3", brief["text"])

    def test_unused_themes_are_explained_or_flagged(self):
        self.finish()
        body = json.loads(strategy(candidate("Pilot", "t1.value")).text)
        call = self.provider.generate_structured
        for key in ("t4.theme0", "t1.value"):
            call.return_value = response(**body, deferred=[dict(evidence_id=key, reason="Limited relevance")])
            self.assertEqual(self.request().status_code, 502)
        call.return_value = response(**body, deferred=[dict(evidence_id="t3.theme1", reason="Limited relevance")])
        brief = self.request().json()["brief"]
        self.assertIn("Deferred [t3.theme1] — Limited relevance", brief["text"])
        self.assertIn("unaddressed feedback [t3.theme0]", brief["text"])
        self.assertNotIn("unaddressed feedback [t3.theme1]", brief["text"])

    def test_schema_forwarded_to_mock_sdk(self):
        with patch("app.providers.genai.Client") as factory:
            generate = factory.return_value.__enter__.return_value.models.generate_content
            generate.return_value = Mock(text="{}", usage_metadata=None)
            for schema in (ResearchReview, Strategy):
                GeminiProvider(Settings("dummy", "mock")).generate_structured(
                    instruction="Review", context_json="{}", schema=schema)
                wire = generate.call_args.kwargs["config"].response_json_schema
                if schema is Strategy:
                    self.assertNotIn("$defs", wire)
                    self.assertIn("options", wire["required"])
                else:
                    self.assertEqual(wire, schema.model_json_schema())
