"""G3 tiered-durability AuditLog tests: critical fsync vs group commit."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from defender.guard import AuditLog


def decision(action):
    return {'schema_version': 'g0.v1', 'run_id': 'r', 'event_id': 'e', 'alerted': action == 'alert',
            'action': action, 'policy_version': 'b2.v1', 'reason': 'x', 'evidence_ids': []}


class TieredDurabilityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.log = AuditLog(self.root, group_commit=True)

    def test_allow_records_are_readable_immediately_without_wait(self):
        self.log.write_record('decisions.jsonl', decision('allow'))
        # Page-cache flush means the line is readable before any fsync.
        lines = (self.root / 'decisions.jsonl').read_text().splitlines()
        self.assertEqual(json.loads(lines[0])['action'], 'allow')
        self.assertIn('decisions.jsonl', self.log._dirty)

    def test_deny_record_flushes_everything(self):
        self.log.write_record('decisions.jsonl', decision('allow'))
        self.log.write_record('decisions.jsonl', decision('deny'))
        # The critical append piggyback-fsyncs all dirty sinks; nothing stays
        # pending afterwards.
        self.assertEqual(self.log._dirty, set())

    def test_sync_now_clears_dirty(self):
        self.log.write_record('decisions.jsonl', decision('allow'))
        self.log.sync_now()
        self.assertEqual(self.log._dirty, set())

    def test_legacy_mode_keeps_every_record_synchronous(self):
        legacy = AuditLog(Path(tempfile.mkdtemp()), group_commit=False)
        legacy.write_record('decisions.jsonl', decision('allow'))
        self.assertEqual(legacy._dirty, set())

    def test_enforcement_criticality_follows_execution_status(self):
        self.assertFalse(AuditLog._is_critical('enforcements.jsonl',
                                               {'execution_status': 'forwarded'}))
        self.assertTrue(AuditLog._is_critical('enforcements.jsonl',
                                              {'execution_status': 'enforced_deny'}))
        self.assertTrue(AuditLog._is_critical('decisions.jsonl', decision('alert')))
        self.assertFalse(AuditLog._is_critical('events.jsonl', {}))

    def test_close_syncs_pending(self):
        self.log.write_record('decisions.jsonl', decision('allow'))
        self.log.close()
        self.assertEqual(self.log._dirty, set())


if __name__ == '__main__':
    unittest.main()
