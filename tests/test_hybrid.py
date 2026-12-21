import json
import unittest
from unittest.mock import patch

import httpx
from google.genai import errors

from app import documents as docs, embeddings as emb
from app.config import ConfigurationError, Settings
from tests import test_documents


class HybridTests(unittest.TestCase):
    setUp = test_documents.DocumentTests.setUp

    def setup_index(self):
        self.spec = docs.Retrieval(capability="document", query="employee retention", hybrid=True)
        self.url = self.base + "/embeddings"
        self.enterContext(patch.object(emb, "load_settings", return_value=Settings("dummy", "test")))

        def fake(settings, kind, texts):
            return [[0., 1.] + [0.] * (emb.DIM - 2) if "budget" in t else
                    [1., 0.] + [0.] * (emb.DIM - 2) for t in texts]

        self.calls = self.enterContext(patch.object(emb, "generate", side_effect=fake))
        docs.upload(self.ws, "staff.txt", b"Keep our team from quitting")
        docs.upload(self.ws, "cost.txt", b"Annual budget")

    def index(self):
        approval = dict(revision=docs.stats(self.ws)["revision"], approve_document_transfer=True)
        response = self.client.post(self.url, json=approval)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_consent_synonyms_reuse_and_isolation(self):
        self.setup_index()
        self.assertEqual(self.client.post(self.url, json=dict(revision=2, approve_document_transfer=False)).status_code, 422)
        self.assertEqual(self.client.post(self.url, json=dict(revision=1, approve_document_transfer=True)).status_code, 409)
        self.assertEqual(docs.retrieve(self.ws,self.spec).fallback_reason, "index_pending")
        self.calls.assert_not_called()
        self.assertEqual(self.index()["indexed"], 2)
        docs.upload(self.ws, "staff.txt", b"Keep our team from quitting")
        self.assertEqual(self.index()["requests"], 0)
        result = docs.retrieve(self.ws, self.spec)
        self.assertEqual(result.retrieval_mode,"hybrid")
        self.assertEqual(result.findings[0].document, "staff.txt")
        self.assertTrue(docs.retrieve(self.ws,self.spec).cache_hit)
        self.assertFalse(docs.retrieve(self.ws, self.spec.model_copy(update={"hybrid":False})).findings)
        self.assertEqual(docs.retrieve(self.ws,self.spec.model_copy(update={"limit":1})).embedding_requests,0)
        self.assertEqual(self.calls.call_count,2)
        other = docs.create_workspace()
        docs.upload(other, "staff.txt", b"Keep our team from quitting")
        self.assertEqual(docs.retrieve(other,self.spec).fallback_reason, "index_pending")
        self.assertEqual(docs.stats(other)["embedding_requests"],0)

    def test_fusion_exact_citation_dedup_and_invalidation(self):
        self.setup_index()
        docs.upload(self.ws, "exact.txt", b"employee retention budget")
        docs.upload(self.ws, "copy.txt", b"employee retention budget  ")
        self.assertEqual(self.index()["indexed"],3)
        result = docs.retrieve(self.ws,self.spec)
        self.assertEqual(len(result.findings),2)
        self.assertEqual(result.findings[0].evidence,"employee retention budget")
        hit=result.findings[0]
        self.assertEqual(hit.chunk_id,hit.sha256+":0:0")
        docs.remove(self.ws,"staff.txt")
        changed=docs.retrieve(self.ws,self.spec)
        self.assertFalse(changed.cache_hit)
        self.assertEqual(len(changed.findings),1)
        docs.upload(self.ws,"cost.txt",b"Different text")
        self.assertEqual(docs.retrieve(self.ws,self.spec).retrieval_mode,"keyword")
        self.assertEqual(self.index()["indexed"],1)

    def test_partial_batch_config_and_malformed_vectors(self):
        self.setup_index()
        with patch.object(emb,"BATCH",1):
            self.assertEqual(self.index()["indexed"],1)
            self.assertEqual(docs.retrieve(self.ws,self.spec).fallback_reason,"index_pending")
            self.index()
        docs.retrieve(self.ws,self.spec)
        with patch.object(emb,"DIM",512):
            self.assertEqual(docs.retrieve(self.ws,self.spec).fallback_reason,"index_pending")
            self.assertEqual(self.index()["indexed"],2)
        with patch.object(emb,"MODEL","other"):
            self.calls.side_effect=lambda *_:[[0.0]]
            self.assertEqual(self.index()["error"],"invalid_response")
            self.assertEqual(docs.stats(self.ws)["pending_chunks"],2)

    def test_safe_failure_and_keyword_fallback(self):
        self.setup_index()
        with patch.object(emb,"load_settings",side_effect=ConfigurationError("sensitive")):
            self.assertEqual(self.index()["error"],"missing_configuration")
            self.calls.assert_not_called()
        self.index()
        self.calls.side_effect=errors.APIError(429,{"error":{"message":"sensitive"}})
        result=docs.retrieve(self.ws,self.spec.model_copy(update={"query":"budget"}))
        self.assertEqual(result.fallback_reason,"rate_limited")
        self.assertEqual(result.findings[0].document,"cost.txt")
        self.assertEqual(result.retrieval_mode,"keyword")
        self.assertNotIn("sensitive",json.dumps(docs.stats(self.ws)))
        self.assertEqual(self.calls.call_count,2)

    def test_sdk_separate_content_and_limit(self):
        reply=httpx.Response(200,json={"embeddings":[{"values":[1.]},{"values":[2.]}]})
        with patch("httpx.HTTPTransport.handle_request",return_value=reply) as send:
            values=emb.generate(Settings("dummy","test"),"document",["First","Second"])
        self.assertEqual(values,[[1.],[2.]])
        send.assert_called_once()
        batch=json.loads(send.call_args.args[0].content)["requests"]
        self.assertEqual(len(batch),2)
        self.assertEqual(batch[0]["outputDimensionality"],768)
        self.assertEqual(batch[1]["content"]["parts"][0]["text"],"title: none | text: Second")
