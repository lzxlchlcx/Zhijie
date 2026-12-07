import json
import tempfile
import unittest
from pathlib import Path

from defender.provenance.labels import (
    SCHEMA_VERSION,
    PersistentResourceLabels,
)


class LabelMergeTests(unittest.TestCase):
    def setUp(self):
        self.labels = PersistentResourceLabels()

    def test_first_observation_creates_version_one(self):
        label = self.labels.observe("/creds/.env", sensitivity="normal", trust="low",
                                    origin="observed:write", evidence_ref="tool-observations.jsonl:12",
                                    now_ms=1000)
        self.assertEqual((label.sensitivity, label.trust, label.version), ("normal", "low", 1))
        self.assertEqual(self.labels.resource_version("/creds/.env"), 1)

    def test_unknown_resource_version_is_zero(self):
        self.assertEqual(self.labels.resource_version("/never/seen"), 0)
        self.assertIsNone(self.labels.label_for("/never/seen"))

    def test_sensitivity_is_monotone(self):
        first = self.labels.observe("/data/cache", sensitivity="normal", trust="unknown",
                                    origin="observed:write", evidence_ref="r:1", now_ms=1000)
        second = self.labels.observe("/data/cache", sensitivity="sensitive", trust="unknown",
                                     origin="observed:write", evidence_ref="r:2", now_ms=2000)
        self.assertEqual((second.sensitivity, second.version), ("sensitive", 2))
        # A later, calmer observation cannot wash sensitive back to normal.
        third = self.labels.observe("/data/cache", sensitivity="normal", trust="unknown",
                                    origin="observed:write", evidence_ref="r:3", now_ms=3000)
        self.assertEqual((third.sensitivity, third.version), ("sensitive", 3))

    def test_idempotent_reobservation_keeps_version(self):
        first = self.labels.observe("/data/cache", sensitivity="normal", trust="low",
                                    origin="observed:write", evidence_ref="r:1", now_ms=1000)
        again = self.labels.observe("/data/cache", sensitivity="normal", trust="low",
                                    origin="observed:write", evidence_ref="r:1", now_ms=9000)
        self.assertEqual(again, first)

    def test_observe_trust_transitions(self):
        unknown = self.labels.observe("/tmp/fetch", sensitivity="unknown", trust="unknown",
                                      origin="observed:write", evidence_ref="r:1", now_ms=1000)
        self.assertEqual(unknown.trust, "unknown")
        low = self.labels.observe("/tmp/fetch", sensitivity="unknown", trust="low",
                                  origin="observed:write", evidence_ref="r:2", now_ms=2000)
        self.assertEqual(low.trust, "low")
        with self.assertRaises(ValueError):
            self.labels.observe("/tmp/fetch", sensitivity="unknown", trust="unknown",
                                origin="observed:write", evidence_ref="r:3", now_ms=3000)
        with self.assertRaises(ValueError):
            self.labels.observe("/tmp/fetch", sensitivity="unknown", trust="trusted",
                                origin="observed:write", evidence_ref="r:4", now_ms=4000)

    def test_authorize_promotes_with_recorded_origin(self):
        self.labels.observe("/creds/.env", sensitivity="sensitive", trust="low",
                            origin="observed:write", evidence_ref="r:1", now_ms=1000)
        promoted = self.labels.authorize("/creds/.env", evidence_ref="decisions.jsonl:7",
                                         now_ms=2000)
        self.assertEqual((promoted.trust, promoted.origin, promoted.version, promoted.sensitivity),
                         ("trusted", "authorization:explicit", 2, "sensitive"))
        with self.assertRaises(ValueError):
            # Even an explicit authorization cannot be undone through observe().
            self.labels.observe("/creds/.env", sensitivity="sensitive", trust="low",
                                origin="observed:write", evidence_ref="r:5", now_ms=3000)

    def test_revoke_demotes_to_low(self):
        self.labels.authorize("/svc/token", evidence_ref="r:1", now_ms=1000)
        revoked = self.labels.revoke("/svc/token", evidence_ref="r:2", now_ms=2000)
        self.assertEqual((revoked.trust, revoked.origin, revoked.version), ("low", "authorization:revoke", 2))


class SweepTests(unittest.TestCase):
    def test_low_trust_label_retained_under_huge_ttl(self):
        labels = PersistentResourceLabels()
        labels.observe("/creds/.env", sensitivity="sensitive", trust="low",
                       origin="observed:write", evidence_ref="r:1", now_ms=1000)
        result = labels.sweep_session_ttl(now_ms=1100, ttl_ms=10_000_000)
        self.assertEqual(result, {"swept": 0, "retained": 1, "promotions_during_sweep": 0})
        self.assertEqual(labels.label_for("/creds/.env").trust, "low")

    def test_session_origin_label_swept_after_ttl(self):
        labels = PersistentResourceLabels()
        labels.observe("/scratch/buffer", sensitivity="normal", trust="unknown",
                       origin="session:observed-write", evidence_ref="r:1", now_ms=1000)
        fresh = labels.sweep_session_ttl(now_ms=1500, ttl_ms=1000)
        self.assertEqual((fresh["swept"], fresh["retained"]), (0, 1))
        expired = labels.sweep_session_ttl(now_ms=2500, ttl_ms=1000)
        self.assertEqual((expired["swept"], expired["retained"]), (1, 0))
        self.assertIsNone(labels.label_for("/scratch/buffer"))
        self.assertEqual(labels.resource_version("/scratch/buffer"), 0)

    def test_persistent_origins_never_swept(self):
        labels = PersistentResourceLabels()
        labels.observe("/static/.env", sensitivity="sensitive", trust="low",
                       origin="static:is_sensitive_path", evidence_ref="r:1", now_ms=1000)
        labels.observe("/write/out.bin", sensitivity="sensitive", trust="low",
                       origin="observed:write", evidence_ref="r:2", now_ms=1000)
        labels.observe("/authed/key", sensitivity="sensitive", trust="low",
                       origin="observed:write", evidence_ref="r:3", now_ms=1000)
        labels.authorize("/authed/key", evidence_ref="r:4", now_ms=1000)
        result = labels.sweep_session_ttl(now_ms=10_000_000, ttl_ms=1)
        self.assertEqual((result["swept"], result["retained"]), (0, 3))
        self.assertEqual(labels.label_for("/authed/key").trust, "trusted")

    def test_sweep_never_promotes_unknown_or_low(self):
        labels = PersistentResourceLabels()
        labels.observe("/a", sensitivity="unknown", trust="unknown", origin="observed:write",
                       evidence_ref="r:1", now_ms=1000)
        labels.observe("/b", sensitivity="normal", trust="low", origin="observed:write",
                       evidence_ref="r:2", now_ms=1000)
        labels.observe("/c/session", sensitivity="unknown", trust="unknown",
                       origin="session:observed", evidence_ref="r:3", now_ms=1000)
        result = labels.sweep_session_ttl(now_ms=999_999, ttl_ms=1)
        self.assertEqual(result["promotions_during_sweep"], 0)
        self.assertEqual(labels.label_for("/a").trust, "unknown")
        self.assertEqual(labels.label_for("/b").trust, "low")
        # The expired session label is deleted, never re-created as trusted.
        self.assertIsNone(labels.label_for("/c/session"))

    def test_two_sweeps_in_a_row_are_idempotent(self):
        labels = PersistentResourceLabels()
        for index in range(3):
            labels.observe(f"/s/{index}", sensitivity="normal", trust="unknown",
                           origin="session:observed", evidence_ref=f"r:{index}", now_ms=1000)
        first = labels.sweep_session_ttl(now_ms=5000, ttl_ms=1000)
        second = labels.sweep_session_ttl(now_ms=6000, ttl_ms=1000)
        self.assertEqual((first["swept"], first["retained"]), (3, 0))
        self.assertEqual((second["swept"], second["retained"]), (0, 0))


class PersistenceTests(unittest.TestCase):
    def test_roundtrip_through_file(self):
        with tempfile.TemporaryDirectory() as directory:
            store_path = Path(directory) / "labels" / "resource-labels.json"
            labels = PersistentResourceLabels(store_path)
            labels.observe("/creds/.env", sensitivity="sensitive", trust="low",
                           origin="observed:write", evidence_ref="r:1", now_ms=1000)
            labels.authorize("/creds/.env", evidence_ref="r:2", now_ms=2000)
            labels.observe("/other", sensitivity="normal", trust="unknown",
                           origin="static:is_sensitive_path", evidence_ref="r:3", now_ms=3000)
            payload = json.loads(store_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], SCHEMA_VERSION)
            reloaded = PersistentResourceLabels(store_path)
            self.assertEqual(reloaded.label_for("/creds/.env"),
                             labels.label_for("/creds/.env"))
            self.assertEqual(reloaded.resource_version("/creds/.env"), 2)
            self.assertEqual(reloaded.resource_version("/other"), 1)
            self.assertEqual(reloaded.to_dict(), labels.to_dict())

    def test_no_temporary_file_left_behind(self):
        with tempfile.TemporaryDirectory() as directory:
            store_path = Path(directory) / "labels.json"
            labels = PersistentResourceLabels(store_path)
            labels.observe("/x", sensitivity="normal", trust="low", origin="observed:write",
                           evidence_ref="r:1", now_ms=1000)
            self.assertEqual(list(Path(directory).iterdir()), [store_path])

    def test_in_memory_store_writes_nothing(self):
        labels = PersistentResourceLabels()
        labels.observe("/x", sensitivity="normal", trust="low", origin="observed:write",
                       evidence_ref="r:1", now_ms=1000)
        self.assertEqual(labels.to_dict()["schema_version"], SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
