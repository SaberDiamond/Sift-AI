"""Analyze a case and propose a plan; never execute or delegate work."""

from pydantic import ValidationError

from app.consultant_instructions import INSTRUCTION
from app.insights import InsightResult
from app.providers import PlanProvider
from app.schemas import ExecutionPlan, PlanRequest, TokenUsage


class InvalidPlanError(Exception):
    def __init__(self, usage: TokenUsage):
        super().__init__("The model did not return a valid plan.")
        self.usage = usage


class ConsultantAgent:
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

    def propose(self, request: PlanRequest) -> tuple[ExecutionPlan, TokenUsage]:
        result = self.provider.generate(
            instruction=INSTRUCTION, case_json=request.model_dump_json()
        )
        try:
            plan = ExecutionPlan.model_validate_json(result.text)
        except ValidationError:
            # Never expose validation errors containing the generated payload.
            raise InvalidPlanError(result.usage) from None
        return plan, result.usage
