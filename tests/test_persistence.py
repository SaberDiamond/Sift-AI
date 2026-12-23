"""Offline recovery tests including a new Python process with no inherited provider."""
import json
import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from app import discovery, documents, reasoning, storage, workflow
from app.config import REPOSITORY_ROOT
from tests import test_decision, test_discovery, test_workflow
from tests.test_reasoning import candidate, feedback, strategy


def restart(test):
    """Fresh graph runtimes over the original SQLite directory."""
    for module, name in [(workflow, "workflow"), (discovery, "discovery")]:
        graph = module.builder.compile(checkpointer=storage.SQLiteSaver(name))
        test.enterContext(patch.object(module, "graph", graph))
    reasoning.cache.clear()
    test.enterContext(patch.object(storage, "INSTANCE", str(uuid4())))


class CaseRecovery(unittest.TestCase):
    setUp = test_discovery.DiscoveryTests.setUp
    start = test_discovery.DiscoveryTests.start
    approve = test_discovery.DiscoveryTests.approve
    key = test_discovery.DiscoveryTests.key

    def test_conversation_survives_restarts_and_stays_out_of_planning(self):
        first = self.start([test_discovery.QUESTION])
        self.assertEqual(first["conversation"], [dict(version=1, kind="description",
            text=test_discovery.CASE["case"], questions=[test_discovery.QUESTION])])
        restart(self)
        self.assertEqual(self.client.get(self.url).json(), first)
        self.reply.return_value = test_discovery.discovery_reply()
        answer = dict(version=1, answer="Night shifts only.")
        second = self.client.post(self.url + "/answers", json=answer).json()
        self.assertEqual(self.client.post(self.url + "/answers", json=answer).status_code, 409)
        brief = second["brief"] | {"problem": "Missed night shifts"}
        self.assertEqual(self.client.put(self.url + "/brief", json=dict(version=2, brief=brief)).status_code, 200)
        restart(self)
        approved = self.approve(3).json()
        restart(self)
        self.assertEqual(self.client.get(self.url).json(), approved)
        self.assertEqual(approved["brief"], brief)
        turns = approved["conversation"]
        self.assertEqual([t["kind"] for t in turns], ["description", "answer", "correction", "approval"])
        self.assertEqual([t["version"] for t in turns], [1, 2, 3, 4])
        self.assertEqual(turns[1]["text"], answer["answer"])
        self.assertEqual(self.reply.call_count, 2)
        self.assertNotIn("conversation", discovery.approved(discovery.PlanInput(**self.key(4)), "test"))
        self.assertNotIn(answer["answer"], self.client.get(self.url + "/activity").text)
        self.assertNotIn(answer["answer"], self.client.get("/api/cases").text)
        self.assertNotIn(answer["answer"], str(self.start()["conversation"]))

    def test_legacy_checkpoint_without_conversation(self):
        self.start([test_discovery.QUESTION])
        state = discovery.current(self.cid)
        del state["conversation"]
        legacy_id = str(uuid4())
        state["case_id"] = legacy_id
        discovery.graph.invoke(state, discovery.config(legacy_id), durability="sync")
        restart(self)
        url = "/api/cases/" + legacy_id
        previous = self.client.get(url).json()
        self.assertEqual(previous["conversation"], [])
        self.assertEqual(previous["questions"], [test_discovery.QUESTION])
        self.assertEqual(self.client.post(url + "/approve", json=dict(version=1, approve=True)).status_code, 409)
        self.assertEqual(self.client.get(url).json(), previous)
        self.reply.return_value = test_discovery.discovery_reply()
        updated = self.client.post(url + "/answers", json=dict(version=1, answer="Evening staff")).json()
        self.assertEqual(updated["conversation"], [dict(version=2, kind="answer", text="Evening staff", questions=[])])

    def test_creation_idempotency_clarification_and_plan(self):
        headers = {"Idempotency-Key": str(uuid4())}
        self.reply.return_value = test_discovery.discovery_reply([test_discovery.QUESTION])
        first = self.client.post("/api/cases", json=test_discovery.CASE, headers=headers).json()
        self.cid = first["case_id"]
        self.url = "/api/cases/" + self.cid
        restart(self)
        repeat = self.client.post("/api/cases", json=test_discovery.CASE, headers=headers)
        self.assertEqual(first, repeat.json())
        self.assertEqual(self.client.post("/api/cases", headers=headers,
            json={"case": "A completely different fictional case."}).status_code, 409)
        self.reply.assert_called_once()
        self.assertEqual(self.client.get("/api/cases").json()[0]["status"], "clarifying")
        self.assertEqual(self.approve().status_code, 409)
        self.assertEqual(self.approve(accept=True).status_code, 200)
        plan = self.client.post("/api/consultant/plan", json=self.key(2)).json()
        restart(self)
        self.assertEqual(self.client.get(self.url + "/plan").json(), plan)
        self.assertEqual(self.client.get(self.url).json()["status"], "approved")
        start = self.client.post("/api/workflows", json=self.key(2)).json()
        self.assertEqual(start["proposal"], plan)
        self.provider.generate.assert_called_once()
        item = self.client.get("/api/cases").json()[0]
        self.assertEqual(item["workflow_id"], start["workflow_id"])
        self.assertEqual(item["workflow_status"], "awaiting_review")
        self.assertTrue(item["has_plan"])
        self.assertNotIn("brief", item)

    def test_unknown_outcome_prevents_paid_replay(self):
        self.start()
        self.approve()
        storage.reserve(f"plan:{self.cid}", self.cid, "planning")
        restart(self)
        self.assertEqual(self.client.post("/api/workflows", json=self.key(2)).status_code, 409)
        self.assertEqual(self.client.get(self.url + "/activity").json()["pending"][0]["stage"], "planning")
        self.assertTrue(self.client.get("/api/cases").json()[0]["interrupted"])
        self.assertEqual(self.client.get(self.url + "/activity").json()["pending"][0]["status"], "interrupted")
        self.provider.generate.assert_not_called()

    def test_new_interpreter_reopens_paused_case_and_resumes_review(self):
        self.start()
        self.approve()
        start = self.client.post("/api/workflows", json=self.key(2)).json()
        wid = start["workflow_id"]
        program = """
import os,sys
def guard(event,args):
    if event.startswith('socket.') or (event=='open' and os.path.basename(str(args[0])).startswith('.env')):
        raise PermissionError('Offline')
sys.addaudithook(guard)
sys.path.insert(0,os.getcwd())
from pathlib import Path
from app import documents,workflow,discovery,storage
from app.tasks import Review
documents.ROOT=Path(sys.argv[1])
cid,wid=sys.argv[2:]
assert discovery.current(cid)['status']=='approved'
assert storage.read('plan:'+cid)['request_id']==wid
assert workflow.inspect_or_review(wid)['version']==1
assert workflow.inspect_or_review(wid,Review(task_id='t1',version=1,action='reject'))['status']=='finished'
"""
        subprocess.run([sys.executable, "-I", "-B", "-c", program, str(self.root), self.cid, wid],
                       cwd=REPOSITORY_ROOT, env={"TMPDIR":str(self.root),"HOME":str(self.root),
                       "PATH":"/usr/bin:/bin"}, check=True, timeout=30)
        state = self.client.get("/api/workflows/" + wid).json()
        self.assertEqual(state["tasks"][0]["status"], "rejected")
        self.assertEqual(state["version"], 2)


class WorkflowRecovery(unittest.TestCase):
    setUp = test_workflow.WorkflowTests.setUp
    start = test_workflow.WorkflowTests.start
    review = test_workflow.WorkflowTests.review
    revise = test_workflow.WorkflowTests.revise
    research = test_workflow.WorkflowTests.research

    def test_partial_approvals_then_number_verification_never_repeat_search(self):
        self.start(2)
        self.research()
        self.revise("t2", "roi_percent", [{"task_id":"t1"}, 100])
        self.review("t1", "approve")
        restart(self)
        self.assertEqual(self.client.get(self.url).json(), self.state)
        self.review("t1", "approve", 409)
        self.review("t2", "approve")
        self.assertEqual(self.state["status"], "awaiting_verification")
        restart(self)
        self.review("t1", "verify", source_index=0, number="150")
        restart(self)
        self.assertEqual(self.client.get(self.url).json()["tasks"][1]["value"], 50)
        self.review("t1", "verify", 409, source_index=0, number="150")
        self.search.assert_awaited_once()
        self.calc.assert_called_once()
        timeline = self.client.get("/api/cases/" + self.state["case_id"] + "/activity").json()
        self.assertEqual(sum(e.get("tool_invocations", 0) for e in timeline["events"]), 2)
        self.assertNotIn("Fictional annual report", json.dumps(timeline))
        self.assertEqual(timeline["pending"], [])

    def test_crash_after_reservation_never_reissues_task(self):
        self.start()
        self.research()
        storage.reserve("review:" + self.state["workflow_id"] + ":2", self.state["workflow_id"], "review")
        restart(self)
        self.review("t1", "approve", 409)
        self.search.assert_not_awaited()

    def test_recovered_decision_with_expired_search_is_withheld(self):
        self.start(2)
        self.research()
        self.revise("t2", "sum", [{"task_id":"t1"}])
        self.review("t1", "approve")
        self.review("t2", "approve")
        self.review("t1", "verify", source_index=0, number="150")
        result = self.client.post(self.url + "/brief", json={
            "version": self.state["version"], "options": [test_decision.option("Pilot", "t1.value")]})
        self.assertEqual(result.json()["outcome"], "recommended")
        restart(self)
        with patch("app.decision.datetime") as clock:
            clock.now.return_value = datetime.now(timezone.utc) + timedelta(days=2)
            history = self.client.get(self.url + "/decisions").json()
            self.assertTrue(history[0]["stale"])
            self.assertIsNone(history[0]["result"])
        self.search.assert_awaited_once()


class DecisionRecovery(unittest.TestCase):
    setUp = test_decision.DecisionTests.setUp
    review = test_decision.DecisionTests.review
    finish = test_decision.DecisionTests.finish
    brief = test_decision.DecisionTests.brief

    def test_reopen_local_and_reasoned_decisions_without_model_replay(self):
        self.finish()
        local = self.brief(test_decision.demo_options())
        self.provider.generate_structured.side_effect = [
            feedback(["r4"], []), strategy(candidate("Alerts", "t3.semantic0"))]
        body = dict(version=self.version, approve_evidence_synthesis=True,
                    specialist_tasks=["t3"], allow_feedback_transfer=True)
        first = self.client.post(self.url + "/reason", json=body).json()
        self.assertEqual(first["model_calls"], 2)
        restart(self)
        history = self.client.get(self.url + "/decisions").json()
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["result"], first)
        self.assertEqual(history[1]["result"], local)
        self.assertEqual(history[0]["decision_id"], self.client.get("/api/cases").json()[0]["decision_id"])
        again = self.client.post(self.url + "/reason", json=body).json()
        self.assertEqual(again["model_calls"], 0)
        self.assertEqual(self.provider.generate_structured.call_count, 2)
        self.assertEqual(self.client.get(self.url + "/decisions").json(), history)
        documents.remove(self.workspace, "pilot.md")
        restart(self)
        self.assertEqual(self.client.get(self.url + "/decisions").status_code, 409)
        self.assertEqual(self.client.post(self.url + "/reason", json=body).status_code, 409)

    def test_isolated_data_directory_cannot_reopen_case(self):
        self.finish()
        self.brief(test_decision.demo_options())
        with patch.object(documents, "ROOT", documents.ROOT / "empty"):
            self.assertEqual(self.client.get("/api/cases").json(), [])
            self.assertEqual(self.client.get(self.url).status_code, 404)
            self.assertEqual(self.client.get(self.url + "/decisions").status_code, 404)
