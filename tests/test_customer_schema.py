"""Exercise the installed SDK at the HTTP boundary without sending requests."""

import json
import unittest
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.providers import GeminiProvider, ProviderError
from app.reasoning import validate_specialist
from app.reasoning_contracts import CustomerReview


class CustomerSchemaTests(unittest.TestCase):
    def setUp(self):
        self.provider = GeminiProvider(Settings("dummy", "offline"))

    def generate(self, count):
        sources = {f"r{i}": {"origin": "direct", "text": "Private survey"} for i in range(count)}
        return self.provider.generate_structured(
            instruction="Review feedback", context_json=json.dumps({"sources": sources}),
            schema=CustomerReview)

    def serialized(self, count):
        reply = httpx.Response(200, json={"candidates": [
            {"content": {"role": "model", "parts": [{"text": '{"themes":[]}'}]}}]})
        with patch("httpx.HTTPTransport.handle_request", return_value=reply) as send:
            result = self.generate(count)
        send.assert_called_once()
        self.assertEqual(CustomerReview.model_validate_json(result.text).themes, [])
        config = json.loads(send.call_args.args[0].content)["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertNotIn("responseSchema", config)
        return config["responseJsonSchema"]

    def test_seven_record_request_is_compact_and_keeps_structure(self):
        original = CustomerReview.model_json_schema()
        wire = self.serialized(7)
        self.assertLess(len(json.dumps(wire)), len(json.dumps(original)))
        self.assertNotIn("$defs", wire)
        self.assertNotIn("Private survey", json.dumps(wire))
        themes = wire["properties"]["themes"]
        self.assertEqual(themes["maxItems"], 10)
        item = themes["items"]
        self.assertFalse(item["additionalProperties"])
        self.assertEqual(set(item["required"]), {"need", "opportunity_hypothesis", "supporting", "opposing"})
        self.assertEqual(item["properties"]["complementary"]["maxItems"], 7)
        fields = item["properties"]
        self.assertEqual(fields["supporting"]["minItems"], 1)
        for key in ("supporting", "opposing"):
            self.assertEqual(fields[key]["maxItems"], 7)
            self.assertEqual(fields[key]["items"], {"type": "string"})
        self.assertEqual(original, CustomerReview.model_json_schema())

    def test_bounds_do_not_leak_between_requests_or_cap_large_local_reviews(self):
        for count in (1, 10, 11, 100, 2):
            fields = self.serialized(count)["properties"]["themes"]["items"]["properties"]
            for key in ("supporting", "opposing"):
                self.assertEqual(fields[key].get("maxItems"), count if count <= 10 else None)
        theme = dict(need="Quiet hours", opportunity_hypothesis="Test scheduling",
                     supporting=[f"r{i}" for i in range(100)], opposing=[])
        review = CustomerReview(themes=[theme])
        validate_specialist(review, theme["supporting"])
        for change in [dict(supporting=theme["supporting"] + ["r100"]), dict(need="x" * 1001),
                       dict(supporting=[]), dict(customer_count=100)]:
            with self.assertRaises(ValidationError):
                CustomerReview(themes=[theme | change])
        for change in [dict(supporting=["r7"]), dict(supporting=["r0", "r0"]),
                       dict(supporting=["r0"], opposing=["r0"])]:
            with self.assertRaises(ValueError):
                validate_specialist(CustomerReview(themes=[theme | change]), {"r0"})

    def test_http_errors_only_expose_fixed_categories(self):
        for message, category in [
            ("The supplied schema produces a constraint with too many states", "schema_complexity"),
            ("Invalid response_json_schema", "schema_rejected"),
            ("Invalid request", "invalid_request"),
        ]:
            failure = httpx.Response(400, json={"error": {
                "code": 400, "message": message + " PRIVATE_SENTINEL"}})
            with patch("httpx.HTTPTransport.handle_request", return_value=failure) as send:
                with self.assertRaises(ProviderError) as caught:
                    self.generate(7)
            send.assert_called_once()
            self.assertEqual(caught.exception.status, 400)
            self.assertEqual(caught.exception.category, category)
            self.assertNotIn("PRIVATE_SENTINEL", str(caught.exception) + repr(vars(caught.exception)))
