"""Offline FastAPI concurrency checks using isolated graph checkpoints."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock
from unittest.mock import Mock, patch

from app import workflow
from app.config import Settings
from app.providers import GeminiProvider
from tests import test_workflow
from tests.test_persistence import restart


class ConcurrentReviews(unittest.TestCase):
    setUp = test_workflow.WorkflowTests.setUp
    start = test_workflow.WorkflowTests.start
    review = test_workflow.WorkflowTests.review
    revise = test_workflow.WorkflowTests.revise
    research = test_workflow.WorkflowTests.research

    def activity(self):
        return self.client.get("/api/cases/" + self.state["case_id"] + "/activity").json()

    def executions(self):
        return [(e["task_id"], e["outcome"]) for e in self.activity()["events"]
                if e["stage"] == "execution"]

    def test_two_slots_search_serialization_duplicate_review_and_reopen(self):
        self.start(5)
        self.research("t1")
        self.research("t2")
        self.revise("t3", "sum", [2, 3])
        self.revise("t4", "sum", [7, 8])
        self.revise("t5", "sum", [{"task_id": "t3"}, 10])
        for i in range(1, 5):
            self.review(f"t{i}", "approve")
        self.assertEqual(self.executions(), [])
        self.search.assert_not_awaited()
        self.calc.assert_not_called()
        gate, release = Barrier(3), Event()

        async def search(*args):
            if self.search.await_count == 1:
                gate.wait(5)
                release.wait(5)
            return self.search.return_value

        def calculate(op, values):
            if values == [2, 3]:
                gate.wait(5)
                release.wait(5)
            return sum(values)

        self.search.side_effect = search
        self.calc.side_effect = calculate
        body = dict(version=self.state["version"], task_id="t5", action="approve")
        with ThreadPoolExecutor(max_workers=2) as clients:
            first = clients.submit(self.client.post, self.url + "/review", json=body)
            try:
                gate.wait(5)
                duplicate = clients.submit(self.client.post, self.url + "/review", json=body)
                events = self.executions()
                self.assertCountEqual([tid for tid, phase in events if phase == "started"], ["t1", "t3"])
                self.assertEqual(sum(phase == "waiting" for _, phase in events), 5)
                self.assertEqual(self.activity()["pending"][0]["stage"], "review")
            finally:
                release.set()
            self.assertEqual(first.result().status_code, 200)
            self.assertEqual(duplicate.result().status_code, 409)
        events = self.executions()
        for predecessor, successor in [("t1", "t2"), ("t3", "t5")]:
            self.assertLess(events.index((predecessor, "completed")), events.index((successor, "started")))
        active = 0
        for _, phase in events:
            active += int(phase == "started") - int(phase == "completed")
            self.assertIn(active, range(3))
        self.assertEqual(active, 0)
        restart(self)
        saved = self.client.get(self.url).json()
        self.assertEqual(saved, first.result().json())
        self.assertEqual([t["value"] for t in saved["tasks"]], [None, None, 5, 15, 15])
        self.assertEqual(self.executions(), events)
        self.assertEqual(self.client.post(self.url + "/review", json=body).status_code, 409)
        self.assertEqual(self.search.await_count, 2)
        self.assertEqual(self.calc.call_count, 3)

    def test_failure_only_skips_dependent_and_does_not_leak_exception(self):
        self.start(3)
        self.revise("t1", "sum", [1, 2])
        self.revise("t2", "mean", [{"task_id": "t1"}, 4])
        self.research("t3")
        self.calc.side_effect = RuntimeError("PRIVATE_SENTINEL")
        for i in range(1, 4):
            self.review(f"t{i}", "approve")
        self.assertEqual([t["status"] for t in self.state["tasks"]], ["failed", "skipped", "completed"])
        self.assertNotIn("PRIVATE_SENTINEL", str(self.activity()) + str(self.state))
        self.assertIn(("t1", "failed"), self.executions())
        self.assertNotIn(("t2", "started"), self.executions())
        self.search.assert_awaited_once()

    def test_verified_dependency_waits_and_independent_output_never_replays(self):
        self.start(3)
        self.research()
        self.revise("t2", "ratio", [{"task_id": "t1"}, 3])
        self.revise("t3", "sum", [2, 3])
        for i in range(1, 4):
            self.review(f"t{i}", "approve")
        self.assertNotIn(("t2", "started"), self.executions())
        self.assertEqual(self.state["tasks"][2]["value"], 5)
        restart(self)
        self.review("t1", "verify", 409, source_index=0, number="15")
        self.review("t1", "verify", source_index=0, number="150")
        self.assertEqual(self.state["tasks"][1]["value"], 50)
        self.assertEqual(self.executions().count(("t3", "started")), 1)
        self.search.assert_awaited_once()

    def test_interruption_after_external_call_is_not_retried(self):
        self.start()
        self.research()
        original = workflow.execution_event

        def interrupt_after_call(state, task, outcome):
            if outcome == "completed":
                raise RuntimeError("simulated persistence failure")
            original(state, task, outcome)

        with patch.object(workflow, "execution_event", interrupt_after_call):
            with self.assertRaises(RuntimeError):
                self.review("t1", "approve")
        self.assertEqual(self.activity()["pending"][0]["status"], "interrupted")
        restart(self)
        self.assertEqual(self.client.get(self.url).json()["status"], "interrupted")
        self.review("t1", "approve", 409)
        self.search.assert_awaited_once()

    def test_generation_is_serial_across_provider_instances(self):
        barrier = Barrier(2)
        release, entered, overlap = Event(), Event(), Event()
        lock = Lock()

        def generate(**kwargs):
            if not lock.acquire(blocking=False):
                overlap.set()
                raise AssertionError("overlapping generation")
            try:
                entered.set()
                release.wait(3)
                return Mock(text="{}", usage_metadata=None)
            finally:
                lock.release()

        def request():
            provider = GeminiProvider(Settings("offline", "fixture"))
            barrier.wait(4)
            return provider.generate(instruction="Test", case_json="{}")

        with patch("app.providers.genai.Client") as factory, ThreadPoolExecutor(max_workers=2) as pool:
            call = factory.return_value.__enter__.return_value.models.generate_content
            call.side_effect = generate
            jobs = [pool.submit(request) for _ in range(2)]
            try:
                self.assertTrue(entered.wait(4))
                self.assertFalse(overlap.wait(.1))
            finally:
                release.set()
            self.assertEqual([j.result().text for j in jobs], ["{}", "{}"])
            self.assertEqual(call.call_count, 2)
