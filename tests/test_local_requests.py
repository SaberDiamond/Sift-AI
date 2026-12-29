"""Exercise the browser boundary without creating real workspaces."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class LocalRequests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:5173"))
        self.create = self.enterContext(patch("app.main.documents.create_workspace", return_value="demo"))

    def test_same_origin_frontend_api_and_previews(self):
        for host in ("127.0.0.1:5173", "localhost:8000", "[::1]:8000", "127.0.0.1:5198", "127.0.0.1:5199"):
            with self.subTest(host=host):
                response = self.client.post("/api/workspaces", headers={"Host": host, "Origin": "http://" + host})
                self.assertEqual(response.status_code, 201)
        self.assertEqual(self.create.call_count, 5)

    def test_form_and_cross_origin_requests_never_write(self):
        for origin in ("null", "https://example.org", "http://localhost:5173", "http://127.0.0.1:9999",
                       "http://127.0.0.1:5173.example.org", "http://127.0.0.1:5173/"):
            for method, path in [("POST", "/api/workspaces"), ("POST", "/api/cases"),
                                 ("PUT", "/api/preferences"), ("DELETE", "/api/companies/invalid")]:
                response = self.client.request(method, path, headers={"Origin": origin, "X-Sift-Local": "1"})
                self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post("/api/workspaces", data={"form": "1"}).status_code, 403)
        self.create.assert_not_called()

    def test_host_and_duplicate_headers(self):
        for host in ("example.org", "localhost.example.org", "0.0.0.0", "localhost:123@other"):
            self.assertEqual(self.client.get("/health", headers={"Host": host}).status_code, 400)
        headers = [("Origin", "http://127.0.0.1:5173"), ("Origin", "https://example.org")]
        self.assertEqual(self.client.post("/api/workspaces", headers=headers).status_code, 403)
        self.create.assert_not_called()

    def test_explicit_local_client_and_reads(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.post("/api/workspaces", headers={"X-Sift-Local": "1"}).status_code, 201)
        self.create.assert_called_once()
