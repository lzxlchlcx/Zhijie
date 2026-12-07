import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from defender.audit.queue import BoundedAuditQueue
from defender.contracts import ExecutionContext
from defender.enforcement import Enforcer
from defender.guard import AuditLog
from defender.policy import decide


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class BoundedAuditQueueTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.audit_dir = self.root / "audit"
        self.log = AuditLog(self.audit_dir)
        self.addCleanup(self.log.close)
        self.spill_path = self.root / "spill" / "audit-spill.jsonl"
        self.queues = []
        self.addCleanup(self._stop_queues)

    def _stop_queues(self):
        for queue in self.queues:
            queue.stop()

    def make_queue(self, maxsize=8):
        queue = BoundedAuditQueue(self.log, maxsize=maxsize, spill_path=self.spill_path)
        self.queues.append(queue)
        return queue

    def context(self, index):
        return ExecutionContext(tool="knowledge.search", arguments={"q": f"query-{index}"},
                                mode="enforce", subject="lwang", role="support-agent",
                                tenant_scope={"tenant": "acme"}, run_id=f"run-{index}",
                                event_id=f"event-{index}")

    def decision_record(self, index):
        return decide(self.context(index))

    def enforcement_record(self, index):
        context = self.context(index)
        return Enforcer().apply(decide(context), context).as_dict()

    def sink_lines(self, name):
        path = self.audit_dir / name
        if not path.exists():
            return []
        return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def spill_lines(self):
        if not self.spill_path.exists():
            return []
        return [line for line in self.spill_path.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def test_enqueue_below_maxsize_drains_to_sinks(self):
        queue = self.make_queue(maxsize=8)
        queue.start()
        references = [queue.submit("decisions.jsonl", self.decision_record(index))
                      for index in range(5)]
        self.assertTrue(all(reference.startswith("queued:") for reference in references))
        self.assertTrue(wait_until(lambda: len(self.sink_lines("decisions.jsonl")) == 5))
        queue.stop()
        stats = queue.stats()
        self.assertEqual((stats["queued"], stats["spilled"], stats["dropped"]), (0, 0, 0))

    def test_burst_above_maxsize_spills(self):
        queue = self.make_queue(maxsize=4)
        for index in range(7):
            self.assertIsNotNone(queue.submit("decisions.jsonl", self.decision_record(index)))
        stats = queue.stats()
        self.assertEqual((stats["spilled"], stats["dropped"], stats["degraded"]), (3, 0, False))
        self.assertEqual(len(self.spill_lines()), 3)
        self.assertEqual(stats["depth_max"], 4)

    def test_recover_replays_spill_in_order_and_truncates(self):
        source = self.make_queue(maxsize=4)
        for index in range(7):
            source.submit("decisions.jsonl", self.decision_record(index))
        source.stop()
        self.assertEqual(len(self.sink_lines("decisions.jsonl")), 4)
        with tempfile.TemporaryDirectory() as restart:
            log = AuditLog(Path(restart))
            try:
                queue = BoundedAuditQueue(log, maxsize=4, spill_path=self.spill_path)
                self.queues.append(queue)
                self.assertEqual(queue.recover(), 3)
                replayed = [line for line in
                            (Path(restart) / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
                            if line.strip()]
                self.assertEqual(len(replayed), 3)
                event_ids = [json.loads(line)["event_id"] for line in replayed]
                self.assertEqual(event_ids, ["event-4", "event-5", "event-6"])
                self.assertEqual(self.spill_path.read_text(encoding="utf-8").strip(), "")
                self.assertEqual(queue.stats()["recovered"], 3)
                self.assertEqual(queue.stats()["corrupt_spill_lines"], 0)
            finally:
                log.close()

    def test_corrupt_trailing_line_skipped_and_counted(self):
        source = self.make_queue(maxsize=4)
        for index in range(6):
            source.submit("decisions.jsonl", self.decision_record(index))
        source.stop()
        with self.spill_path.open("ab") as handle:
            # A partial write from a crash: no trailing newline, no valid JSON.
            handle.write(b'{"sink": "decisions.jsonl", "record": {"schema_ver')
        with tempfile.TemporaryDirectory() as restart:
            log = AuditLog(Path(restart))
            try:
                queue = BoundedAuditQueue(log, maxsize=4, spill_path=self.spill_path)
                self.queues.append(queue)
                self.assertEqual(queue.recover(), 2)
                stats = queue.stats()
                self.assertEqual(stats["corrupt_spill_lines"], 1)
                self.assertEqual(stats["dropped"], 0)
                self.assertEqual(self.spill_path.read_text(encoding="utf-8").strip(), "")
            finally:
                log.close()

    def test_submit_critical_writes_synchronously_while_worker_stalled(self):
        queue = self.make_queue(maxsize=8)
        gate = threading.Event()
        entered = threading.Event()
        original_write = queue._write

        def stalling_write(sink, record):
            entered.set()
            gate.wait(5)
            return original_write(sink, record)

        queue._write = stalling_write
        queue.start()
        self.assertIsNotNone(queue.submit("decisions.jsonl", self.decision_record(0)))
        self.assertTrue(entered.wait(5))
        # The async path is stalled before it ever touches the audit log, and
        # the critical record is fsynced before submit_critical returns.
        reference = queue.submit_critical("enforcements.jsonl", self.enforcement_record(0))
        self.assertIsNotNone(reference)
        self.assertTrue(reference.startswith("enforcements.jsonl:"))
        self.assertEqual(len(self.sink_lines("enforcements.jsonl")), 1)
        gate.set()
        self.assertTrue(wait_until(lambda: len(self.sink_lines("decisions.jsonl")) == 1))
        queue.stop()
        self.assertEqual(queue.stats()["critical"], 1)

    def test_stop_drains_queue(self):
        queue = self.make_queue(maxsize=100)
        queue.start()
        for index in range(20):
            self.assertIsNotNone(queue.submit("decisions.jsonl", self.decision_record(index)))
        queue.stop()
        stats = queue.stats()
        self.assertEqual(stats["queued"], 0)
        self.assertEqual(len(self.sink_lines("decisions.jsonl")), 20)
        self.assertEqual((stats["dropped"], stats["degraded"]), (0, False))
        self.assertGreaterEqual(stats["drain_ms_on_stop"], 0.0)

    def test_normal_operation_keeps_dropped_zero_and_degraded_false(self):
        queue = self.make_queue(maxsize=8)
        queue.start()
        for index in range(20):
            self.assertIsNotNone(queue.submit("decisions.jsonl", self.decision_record(index)))
        queue.submit_critical("enforcements.jsonl", self.enforcement_record(0))
        self.assertTrue(wait_until(lambda: queue.stats()["queued"] == 0))
        queue.stop()
        # The worker drains concurrently with the submissions, so how many
        # records went to the sinks versus the spill depends on timing — but
        # every record lands in exactly one of the two, and none is lost.
        written = len(self.sink_lines("decisions.jsonl"))
        stats = queue.stats()
        self.assertEqual(stats["submitted"], 20)
        self.assertEqual(stats["spilled"], 20 - written)
        self.assertEqual(len(self.sink_lines("enforcements.jsonl")), 1)
        self.assertEqual((stats["dropped"], stats["degraded"],
                          stats["rejected_validation"]), (0, False, 0))

    def test_stats_fields_present(self):
        stats = self.make_queue().stats()
        self.assertTrue({"submitted", "spilled", "recovered", "dropped", "rejected_validation",
                         "depth_max", "drain_ms_on_stop", "degraded", "corrupt_spill_lines",
                         "queued"} <= set(stats))

    def test_validation_reject_returns_none_and_counts(self):
        queue = self.make_queue()
        self.assertIsNone(queue.submit("decisions.jsonl", {"schema_version": "g0.v1"}))
        self.assertIsNone(queue.submit_critical("decisions.jsonl", {"schema_version": "g0.v1"}))
        stats = queue.stats()
        # submit() refuses invalid records before buffering (queue counter);
        # submit_critical's refusal is the AuditLog's own rejection counter.
        self.assertEqual(stats["rejected_validation"], 2)
        self.assertEqual(stats["queued"], 0)
        self.assertEqual(len(self.spill_lines()), 0)
        self.assertEqual(self.log.rejected_records, 1)

    def test_unknown_sink_rejected(self):
        queue = self.make_queue()
        with self.assertRaises(ValueError):
            queue.submit("observations.jsonl", self.decision_record(0))
        with self.assertRaises(ValueError):
            queue.submit_critical("observations.jsonl", self.decision_record(0))

    def test_spill_failure_is_visible(self):
        queue = self.make_queue(maxsize=4)
        no_write = self.root / "no-write"
        no_write.mkdir()
        os.chmod(no_write, 0o500)
        queue.spill_path = no_write / "spill.jsonl"
        try:
            for index in range(4):
                self.assertIsNotNone(queue.submit("decisions.jsonl", self.decision_record(index)))
            self.assertIsNone(queue.submit("decisions.jsonl", self.decision_record(4)))
            stats = queue.stats()
            self.assertEqual(stats["dropped"], 1)
            self.assertTrue(stats["degraded"])
        finally:
            os.chmod(no_write, 0o700)


if __name__ == "__main__":
    unittest.main()
