"""Plan and interpret approved evidence. Never execute or delegate work."""

import json

from pydantic import ValidationError

from app.consultant_instructions import INSTRUCTION
from app import companies, decision, planning
from app.reasoning_contracts import CONSULTANT, OptionEvidenceError, Strategy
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
        eligible = [k for k, e in pool.evidence.items() if pool.supports(k) and not e.conflict]
        if not eligible:
            return None
        catalog, rows = pool.strategy_context()
        payload = dict(planning=plan, catalog=catalog,
                       interpretations={k: v.model_dump() for k, v in interpretations.items()})
        payload["choices"] = dict(support=list(rows) or eligible, financial=rows,
                                  deferred=[k for k, e in pool.evidence.items() if e.kind in ("feedback", "note")])
        instruction = CONSULTANT
        if pool.scenario_support is not None:
            instruction += """
Case simulation only. Use simulated testimony as context, never evidence of real demand.
Launch spending depends on pilot success. Recommendations must be conditional."""
        if rows:
            instruction += """
choices.financial maps support keys to alternative names. For each proposed option,
copy its name as title and its single matching key into support. Use each key once.
Do not cite table passages as support. The app attaches exact figures and sources.
simulated_high_to_low orders each metric separately, with ties grouped. Do not infer
gap sizes. Build is paid regardless of pilot outcome. Failure means no launch or added
ARR. The proxy compares expected added annual recurring revenue at the scenario horizon
less expected upfront and conditional spending. It is not a measure of realized returns.
has_proxy_crossover means varying a pilot or launch probability alone can change
the proxy leader. It does not predict that change. Discuss sensitivity to pilot and launch assumptions, customer fit and execution risk.
Do not select a winner solely by proxy. Explain implications in words only."""
        return ask("consultant", None, instruction, payload, Strategy,
                   lambda result: self.comparison(result, pool))

    @staticmethod
    def comparison(strategy: Strategy | None, pool: decision.Catalog) -> decision.Comparison | None:
        if not strategy:
            return None
        used = {ref for option in strategy.options for ref in option.support + option.counterevidence}
        for index, entry in enumerate(strategy.deferred):
            item = pool.evidence.get(entry.evidence_id)
            if not item or item.kind not in ("feedback", "note") or entry.evidence_id in used:
                raise OptionEvidenceError(index, "evidence_id")
            used.add(entry.evidence_id)
        if not strategy.options:
            return None
        options = []
        selected_rows = set()
        for index, option in enumerate(strategy.options):
            if not set(option.counterevidence) <= pool.evidence.keys():
                raise OptionEvidenceError(index, "counterevidence")
            if any(k not in pool.evidence or not pool.supports(k) for k in option.support):
                raise OptionEvidenceError(index, "support")
            try:
                pool.check_financial_support(option)
            except ValueError:
                raise OptionEvidenceError(index, "support") from None
            for ref in option.support:
                if pool.evidence[ref].financial_summary:
                    if ref in selected_rows:
                        raise OptionEvidenceError(index, "support")
                    selected_rows.add(ref)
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
