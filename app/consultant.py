"""Plan and interpret approved evidence. Never execute or delegate work."""

import json

from pydantic import ValidationError

from app.consultant_instructions import INSTRUCTION
from app import companies, decision, planning
from app.reasoning_contracts import CONSULTANT, Strategy
from app.insights import InsightResult
from app.providers import PlanProvider
from app.schemas import ExecutionPlan, TokenUsage


class InvalidPlanError(Exception):
    def __init__(self, usage: TokenUsage):
        super().__init__("The model did not return a valid plan.")
        self.usage = usage


class ConsultantAgent:
    def synthesize(self, ask, plan, pool, interpretations) -> Strategy | None:
        """Propose options through the workflow's metered structured call."""
        if not any(pool.supports(k) and not e.conflict for k, e in pool.evidence.items()):
            return None
        payload = dict(planning=plan, catalog=pool.model_dump(exclude={"workflow_id"}),
                       interpretations={k: v.model_dump() for k, v in interpretations.items()})
        instruction = CONSULTANT
        if any(".scenario" in k for k in pool.evidence):
            from app.scenario import ASSUMPTIONS
            instruction += "\n" + ASSUMPTIONS + """
Use the matching column ID for each alternative. Challenge the estimates and discuss
sensitivity alongside strategic fit, timing and risk. No automatic winner by proxy.
Never treat simulations as observed performance."""
        if pool.scenario_support is not None:
            instruction += """
Case simulation mode is active. Use only catalog.scenario_support IDs for conditional
packet comparisons. Explain that launch spending depends on pilot success. Simulated
testimony may inform qualitative trade-offs only. Never claim observed demand or returns."""
        return ask("consultant", None, instruction, payload, Strategy,
                   lambda result: self.comparison(result, pool))

    @staticmethod
    def comparison(strategy: Strategy | None, pool: decision.Catalog) -> decision.Comparison | None:
        if not strategy:
            return None
        used = {ref for option in strategy.options for ref in option.support + option.counterevidence}
        for entry in strategy.deferred:
            item = pool.evidence.get(entry.evidence_id)
            if not item or item.kind not in ("feedback", "note") or entry.evidence_id in used:
                raise ValueError("Invalid deferred theme")
            used.add(entry.evidence_id)
        if not strategy.options:
            return None
        options = []
        for option in strategy.options:
            if not set(option.support + option.counterevidence) <= pool.evidence.keys():
                raise ValueError("Unknown evidence")
            if any(not pool.supports(k) for k in option.support):
                raise ValueError("Unqualified support")
            options.append(decision.Option.model_validate(option.model_dump(exclude={"risk", "rationale"})))
        return decision.Comparison(version=pool.version, options=options)

    @staticmethod
    def feedback_context(task_id: str, result: InsightResult) -> list[dict]:
        """Compact local references. Do not forward private feedback to Gemini."""
        return [
            {"task_id": task_id, "topic": theme.topic, "record_count": theme.record_count,
             "signal_record_counts": theme.signal_record_counts,
             "mixed_signals": theme.mixed_signals, "hypothesis": theme.opportunity_hypothesis,
             "evidence_refs": list(dict.fromkeys(e.reference for e in theme.evidence))[:3]}
            for theme in result.themes
        ]

    def __init__(self, provider: PlanProvider):
        self.provider = provider

    def discover(self, instruction, context, schema):
        return self.provider.generate_structured(instruction=instruction, context_json=context, schema=schema)

    def propose(self, case: dict) -> tuple[ExecutionPlan, TokenUsage]:
        brief = {k: v for k, v in case["brief"].items() if k != "strategy"}
        payload = dict(brief=brief, preferences={
            agent: settings for agent, settings in case["settings"]["effective"].items()
            if any(settings.values())})
        payload.update(companies.context(case.get("company")))
        if "linked_documents" in case:
            payload["linked_documents"] = case["linked_documents"]
        result = self.provider.generate(
            instruction=INSTRUCTION, case_json=json.dumps(payload)
        )
        try:
            plan = ExecutionPlan.model_validate_json(result.text)
        except ValidationError:
            # Never expose validation errors containing the generated payload.
            raise InvalidPlanError(result.usage) from None
        return planning.normalize(plan, brief), result.usage
