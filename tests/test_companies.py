import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

from app import documents, embeddings, storage
from app.config import REPOSITORY_ROOT, Settings
from tests import test_discovery as fixture
from tests.test_persistence import restart


class CompanyTests(unittest.TestCase):
    setUp = fixture.DiscoveryTests.setUp

    def create(self, name="North", **extra):
        response = self.client.post("/api/companies", json=dict(name=name, **extra))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["name"], name)
        return response.json()

    def link(self, profile, consent=True):
        return dict(company_id=profile["company_id"], version=profile["version"],
                    approve_background_transfer=consent)

    def start(self, profile, key=None):
        self.reply.return_value = fixture.discovery_reply()
        headers = {"Idempotency-Key": key} if key else {}
        response = self.client.post("/api/cases", headers=headers,
                                    json=fixture.CASE | {"company": self.link(profile)})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def approved(self, case):
        r = self.client.post("/api/cases/"+case["case_id"]+"/approve",
                             json=dict(version=case["version"], approve=True))
        self.assertEqual(r.status_code, 200)
        return dict(version=r.json()["version"], case_id=case["case_id"])

    def change(self, p, **updates):
        return self.client.put("/api/companies/"+p["company_id"], json={
            k: v for k, v in (p | updates).items() if k != "company_id"})

    def test_profile_restart_and_version_guards(self):
        p = self.create(product="Calendar", industry="Retail", business_model="Subscription",
                        strategic_priorities="Retention", notes="Internal", target_customers="Managers")
        url = "/api/companies/"+p["company_id"]
        updated = self.change(p, name="South").json()
        self.assertEqual(updated["version"], 2)
        self.assertEqual(self.change(p).status_code, 409)
        self.assertEqual(self.client.delete(url+"?version=1").status_code, 409)
        self.assertEqual(self.client.get("/api/companies").json(), [updated])
        case = self.start(updated)
        code = """
import os,sys
sys.path.insert(0,os.getcwd())
from pathlib import Path
from app import documents,discovery,companies
documents.ROOT=Path(sys.argv[1])
profile=companies.get(sys.argv[2])
assert profile.version==2 and profile.product=='Calendar'
assert discovery.current(sys.argv[3])['company']==profile.model_dump(mode='json')
"""
        subprocess.run([sys.executable, "-I", "-B", "-c", code, str(self.root),
                        p["company_id"], case["case_id"]], check=True, cwd=REPOSITORY_ROOT,
                       env={"TMPDIR":str(self.root), "PATH":"/usr/bin:/bin"})
        self.assertEqual(self.client.delete(url+"?version=2").status_code,204)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get("/api/cases/"+case["case_id"]).json()["company"],updated)

    def test_approval_version_and_missing_reference_before_model(self):
        p = self.create()
        self.assertEqual(self.client.post("/api/companies",json={"name":"  "}).status_code,422)
        self.assertEqual(self.client.post("/api/companies", json={"name":"Unknown","workspace_id":str(uuid4())}).status_code,404)
        for selection,code in [(self.link(p, False),409),(self.link(p, "true"),422),
                               (self.link(p)|{"version":9},409),(self.link(p)|{"company_id":str(uuid4())},404)]:
            r=self.client.post("/api/cases",json=fixture.CASE|{"company":selection})
            self.assertEqual(r.status_code,code)
        self.reply.assert_not_called()

    def test_snapshot_precedence_approval_and_replay(self):
        p = self.create(strategic_priorities="Expansion",notes="unverified context")
        key = str(uuid4())
        c = self.start(p,key)
        payload = json.loads(self.reply.call_args.kwargs["context_json"])
        self.assertEqual(payload["user"],fixture.CASE)
        self.assertNotIn("workspace_id", payload["unverified_company_background"])
        self.assertIn("Case details win",self.reply.call_args.kwargs["instruction"])
        url = "/api/cases/"+c["case_id"]
        newer = self.change(p,notes="new context").json()
        self.assertEqual(self.start(p,key),c)
        self.reply.assert_called_once()
        answer=self.client.post(url+"/answers",json=dict(version=1,answer="Night shifts")).json()
        self.assertEqual(answer["company"],p)
        self.assertIn("unverified context", self.reply.call_args.kwargs["context_json"])
        ref=self.approved(answer)
        before=self.client.get(url).json()
        self.change(newer,product="New product")
        restart(self)
        self.assertEqual(self.client.get(url).json(),before)
        self.assertEqual(self.client.post("/api/consultant/plan",json=ref).status_code,200)
        plan=json.loads(self.provider.generate.call_args.kwargs["case_json"])
        self.assertEqual(plan["unverified_company_background"]["notes"],p["notes"])
        self.assertNotIn("new context",json.dumps(plan))
        self.assertNotIn(p["notes"],json.dumps(self.client.get(url+"/activity").json()))

    def test_company_workspaces_cannot_cross(self):
        a,b=self.create(),self.create("South")
        self.assertEqual(self.change(a,workspace_id=b["workspace_id"]).status_code,409)
        c=self.start(a)
        ref=self.approved(c)
        self.assertEqual(self.client.post("/api/workflows?workspace_id="+b["workspace_id"],json=ref).status_code,409)
        self.provider.generate.assert_not_called()
        self.assertEqual(self.client.post("/api/workflows",json=ref).json()["workspace_id"],None)

    def test_two_cases_reuse_documents_and_vectors_after_restart(self):
        p=self.create()
        workspace=p["workspace_id"]
        documents.upload(workspace,"notes.txt",b"Keep staff from leaving")
        with patch.object(embeddings,"load_settings",return_value=Settings("dummy","test")), patch.object(
                embeddings,"generate",return_value=[[1.0]*embeddings.DIM]) as generate:
            self.client.post("/api/workspaces/"+workspace+"/embeddings",
                json={"revision":1,"approve_document_transfer":True}).raise_for_status()
            traces=[]
            for i in range(2):
                ref=self.approved(self.start(p))
                w=self.client.post("/api/workflows?workspace_id="+workspace,json=ref).json()
                url="/api/workflows/"+w["workflow_id"]
                self.client.post(url+"/review",json=dict(action="revise",task_id="t1",version=1,
                    document=dict(capability="document",query="retention",hybrid=True))).raise_for_status()
                task=self.client.post(url+"/review",json=dict(action="approve",task_id="t1",version=2)).json()["tasks"][0]
                self.assertEqual(task["result"]["cache_hit"],bool(i))
                self.assertEqual(task["result"]["retrieval_mode"],"hybrid")
                source=self.client.get(url+"/evidence").json()["evidence"]["t1.source0"]
                self.assertIn("notes.txt",source["sources"][0])
                self.assertIn("company profile v1",source["sources"][0])
                traces.append(source)
                restart(self)
            self.assertEqual(traces[0],traces[1])
            self.assertEqual(generate.call_count,2)
        self.assertEqual([r["company_id"] for r in storage.cases()],[p["company_id"]]*2)
        self.client.post(url+"/brief",json=dict(version=3,options=[dict(option_id="p",title="Pilot",
            impact_estimate=4,feasibility_estimate=4,trade_off="Time",support=["t1.source0"])] )).raise_for_status()
        self.client.delete("/api/companies/"+p["company_id"]+"?version=1").raise_for_status()
        self.assertEqual(documents.stats(workspace)["documents"][0]["embedded"],1)
        self.assertFalse(self.client.get(url+"/decisions").json()[0]["stale"])
        self.assertEqual(self.client.get(url+"/evidence").json()["evidence"]["t1.source0"],traces[0])

    def test_pre_company_schema_and_standalone_case(self):
        self.reply.return_value=fixture.discovery_reply()
        c=self.client.post("/api/cases", json=fixture.CASE).json()
        self.assertNotIn("company",c)
        with storage.store() as db:
            for table in ("companies","case_companies","company_spaces"):
                db.execute("DROP TABLE "+table)
        restart(self)
        self.assertEqual(self.client.get("/api/cases/"+c["case_id"]).json(),c)
        p=self.create()
        self.assertIsNone(storage.cases()[0]["company_id"])
        ref=self.approved(c)
        self.assertEqual(self.client.post("/api/workflows?workspace_id="+p["workspace_id"],json=ref).status_code,409)
        self.assertEqual(self.client.post("/api/workflows",json=ref).status_code,200)
