"""One narrow provider seam; orchestration does not belong here."""

from dataclasses import dataclass
from typing import Protocol

from google import genai
from google.genai import errors, types

from app.config import Settings
from app.schemas import ExecutionPlan, TokenUsage


class ProviderError(Exception):
    """Provider failure whose upstream details must not reach clients or logs."""

    def __init__(self, status: int | None = None):
        super().__init__("The model request could not be completed.")
        self.status = status if type(status) is int and 400 <= status <= 599 else None
        self.category = {
            400: "invalid_request",
            401: "unauthenticated",
            403: "permission_denied",
            404: "not_found",
            429: "quota_or_rate_limit",
            500: "provider_internal_error",
            503: "provider_unavailable",
        }.get(self.status, "http_error" if self.status else "unknown")


@dataclass(frozen=True)
class ProviderResult:
    text: str
    usage: TokenUsage


class PlanProvider(Protocol):
    def generate(self, *, instruction: str, case_json: str) -> ProviderResult: ...


def _token_count(metadata: object, name: str) -> int | None:
    value = getattr(metadata, name, None)
    return value if type(value) is int and value >= 0 else None


class GeminiProvider:
    def __init__(self, settings: Settings):
        self.settings = settings

    def generate(self, *, instruction: str, case_json: str) -> ProviderResult:
        try:
            with genai.Client(
                api_key=self.settings.api_key,
                http_options=types.HttpOptions(
                    timeout=30000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            ) as client:
                response = client.models.generate_content(
                    model=self.settings.model,
                    contents=case_json,
                    config=types.GenerateContentConfig(
                        system_instruction=instruction,
                        response_mime_type="application/json",
                        response_json_schema=ExecutionPlan.model_json_schema(),
                        max_output_tokens=8192,
                    ),
                )
                metadata = response.usage_metadata
                usage = TokenUsage(
                    input_tokens=_token_count(metadata, "prompt_token_count"),
                    output_tokens=_token_count(metadata, "candidates_token_count"),
                    thought_tokens=_token_count(metadata, "thoughts_token_count"),
                    total_tokens=_token_count(metadata, "total_token_count"),
                )
                return ProviderResult(text=response.text or "", usage=usage)
        except errors.APIError as exc:
            raise ProviderError(exc.code) from None
        except Exception:
            # SDK errors may contain request data or credentials. Do not forward them.
            raise ProviderError() from None
