"""One narrow provider seam; orchestration does not belong here."""

import json
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.config import Settings
from app.reasoning_contracts import CustomerReview, Strategy
from app.schemas import ExecutionPlan, TokenUsage


_generation_lock = Lock()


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

    def generate_structured(self, *, instruction: str, context_json: str,
                            schema: type[BaseModel]) -> ProviderResult: ...


def _token_count(metadata: object, name: str) -> int | None:
    value = getattr(metadata, name, None)
    return value if type(value) is int and value >= 0 else None


def _response_schema(schema: type[BaseModel], context_json: str) -> dict:
    """Project only the Gemini request. The workflow validates the original model."""
    contract = schema.model_json_schema()
    if schema is ExecutionPlan:
        # Repeated nested bounds can exhaust Gemini's structured decoder.
        # Keep object shapes, operation enums and required fields on the wire.
        # ConsultantAgent validates every bound against the original contract.
        def simplify(node):
            if not isinstance(node, dict):
                return
            for key in ("minItems", "maxItems", "minLength", "maxLength", "title", "default"):
                node.pop(key, None)
            for child in node.get("properties", {}).values():
                simplify(child)
            for child in node.get("anyOf", []):
                simplify(child)
            simplify(node.get("items"))

        simplify(contract)
        for definition in contract["$defs"].values():
            simplify(definition)
        return contract
    if schema is Strategy:
        payload = json.loads(context_json)
        choices = payload.get("choices")
        if not choices:
            return contract
        # A short closed list for ordinary cases. Avoid blowing up decoder
        # complexity on large catalogs. Local eligibility checks always run.
        candidate = contract["$defs"]["Candidate"]["properties"]
        support = candidate["support"]
        if len(choices["support"]) <= 64:
            support["items"] = {"type": "string", "enum": choices["support"]}
        references = list(payload.get("catalog", {}).get("evidence", {}))
        if 0 < len(references) <= 64:
            candidate["counterevidence"]["items"] = {"type": "string", "enum": references}
        if choices["financial"]:
            support["maxItems"] = 1
        if not choices["deferred"]:
            contract["properties"].pop("deferred")
            contract["$defs"].pop("DeferredTheme")
        elif len(choices["deferred"]) <= 64:
            contract["$defs"]["DeferredTheme"]["properties"]["evidence_id"] = {
                "type": "string", "enum": choices["deferred"]}
        for node in (candidate["counterevidence"], contract["properties"].get("deferred", {})):
            node.pop("default", None)
        return contract
    if schema is not CustomerReview:
        return contract

    # Count only the eligible aliases sent to this task, including linked passages.
    count = len(json.loads(context_json)["sources"])
    theme = contract["$defs"]["SemanticTheme"]
    fields = theme["properties"]
    for name in ("supporting", "opposing", "complementary"):
        refs = fields[name]
        # Avoid large nested bounds. Above this wire-only threshold the
        # Pydantic limit and distinct, in-scope citation checks still apply.
        if count <= 10:
            refs["maxItems"] = count
        else:
            refs.pop("maxItems")

    # Inline the single definition and omit SDK-irrelevant metadata and
    # string lengths. Keep all required fields and reject extra properties.
    themes = contract["properties"]["themes"]
    themes["items"] = theme
    del contract["$defs"]
    for node in (contract, themes, theme, *fields.values(),
                 *(field["items"] for field in fields.values() if "items" in field)):
        for key in ("title", "minLength", "maxLength"):
            node.pop(key, None)
    return contract


def _provider_error(exc: errors.APIError) -> ProviderError:
    error = ProviderError(exc.code)
    if error.status == 400 and isinstance(exc.message, str):
        # Never return provider text, field values or upstream exception details.
        message = exc.message.lower()
        if "schema" in message:
            complexity = ("too many states", "too complex", "too large", "too deeply nested",
                          "exceeds the maximum", "too many nesting levels")
            error.category = ("schema_complexity" if any(s in message for s in complexity)
                              else "schema_rejected")
    return error


class GeminiProvider:
    def __init__(self, settings: Settings):
        self.settings = settings

    def generate(self, *, instruction: str, case_json: str) -> ProviderResult:
        return self.generate_structured(instruction=instruction, context_json=case_json,
                                        schema=ExecutionPlan)

    def generate_structured(self, *, instruction: str, context_json: str,
                            schema: type[BaseModel]) -> ProviderResult:
        try:
            with _generation_lock, genai.Client(
                api_key=self.settings.api_key,
                http_options=types.HttpOptions(
                    timeout=30000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            ) as client:
                response = client.models.generate_content(
                    model=self.settings.model,
                    contents=context_json,
                    config=types.GenerateContentConfig(
                        system_instruction=instruction,
                        response_mime_type="application/json",
                        response_json_schema=_response_schema(schema, context_json),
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
            raise _provider_error(exc) from None
        except Exception:
            # SDK errors may contain request data or credentials. Do not forward them.
            raise ProviderError() from None
