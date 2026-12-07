"""Durability, migration and concurrent writer regressions for the online guard."""
from concurrent.futures import ThreadPoolExecutor
import os
import sqlite3
import threading
import time

import pytest

from defender.audit.queue import BoundedAuditQueue
from defender.guard import AuditLog
from defender.policy.content import content_fingerprints
from defender.provenance.labels import ContentProvenance, PersistentResourceLabels


def test_migrate_reopen_and_export(tmp_path):
    path = tmp_path / 'resource-labels.json'
    original = PersistentResourceLabels(path)
    value = 'confidential test fixture number one'
    key = next(iter(content_fingerprints(value)))
    original.observe(key, sensitivity='sensitive', trust='low', origin='observed:old', evidence_ref='old:1', now_ms=1)
    original.authorize('approved resource', evidence_ref='old:2', now_ms=2)
    legacy_bytes = path.read_bytes()
    active = ContentProvenance(path.with_suffix('.sqlite3'))
    try:
        assert active.store.label_for(key) == original.label_for(key)
        assert active.store.label_for('approved resource') == original.label_for('approved resource')
        assert key in active.sensitive_matches(value)
        new_key = active.observe('weekly report', 'new result', sensitive=False, evidence_ref='new:1')
        assert path.read_bytes() == legacy_bytes
    finally:
        active.close()
    reopened = ContentProvenance(path)
    try:
        assert reopened.store.label_for(new_key).version == 1
        reopened.store.export_snapshot()
        snapshot = PersistentResourceLabels(path)
        assert snapshot.label_for(new_key) == reopened.store.label_for(new_key)
        assert snapshot.label_for(key) == original.label_for(key)
    finally:
        reopened.close()


def test_failed_import_retries_all_rows(tmp_path):
    path = tmp_path / 'labels.json'
    path.write_text('{"schema_version":"invalid"}')
    with pytest.raises(ValueError):
        ContentProvenance(path)
    with sqlite3.connect(path.with_suffix('.sqlite3')) as db:
        assert db.execute('PRAGMA user_version').fetchone() == (0,)
    path.unlink()
    legacy = PersistentResourceLabels(path)
    legacy.authorize('a', evidence_ref='old:1', now_ms=1)
    active = ContentProvenance(path)
    try:
        assert active.store.label_for('a') == legacy.label_for('a')
    finally:
        active.close()


def test_result_and_fingerprints_roll_back_together(tmp_path):
    path = tmp_path / 'labels.json'
    value = 'private quarterly memo'
    key = next(iter(content_fingerprints(value)))
    old = PersistentResourceLabels(path)
    old.authorize(key, evidence_ref='authorized', now_ms=1)
    live = ContentProvenance(path)
    try:
        with pytest.raises(ValueError, match='trust'):
            live.observe('memo', value, sensitive=True, evidence_ref='cannot merge')
        with sqlite3.connect(path.with_suffix('.sqlite3')) as db:
            assert db.execute('SELECT count(*) FROM labels').fetchone() == (1,)
        assert live.store.label_for(key) == old.label_for(key)
    finally:
        live.close()


def test_concurrent_connections_preserve_versions_and_visibility(tmp_path):
    path = tmp_path / 'labels.sqlite3'
    first = ContentProvenance(path)
    second = ContentProvenance(path)
    try:
        def observe(i):
            store = (first, second)[i % 2]
            return store.observe('report', 'same weekly report', sensitive=i == 0, evidence_ref=str(i))
        with ThreadPoolExecutor(max_workers=6) as workers:
            keys = list(workers.map(observe, range(32)))
        label = second.store.label_for(keys[0])
        assert len(set(keys)) == 1 and label.version == 32 and label.sensitivity == 'sensitive'
        assert first.sensitive_matches('same weekly report') == second.sensitive_matches('same weekly report')
        assert first.sensitive_matches('same weekly report')
    finally:
        first.close()
        second.close()


def test_large_fingerprint_query_is_complete(tmp_path):
    active = ContentProvenance(tmp_path / 'labels.sqlite3')
    values = [f'weekly-reference-{i:04}' for i in range(1100)]
    try:
        active.observe('batch', values, sensitive=True, evidence_ref='batch:1')
        assert active.sensitive_matches(values) == sorted(content_fingerprints(values))
    finally:
        active.close()


def test_allow_phase_waits_for_both_files_and_propagates_io_failure(tmp_path, monkeypatch):
    log = AuditLog(tmp_path)
    decision = {'schema_version': 'g0.v1', 'run_id': 'r', 'event_id': 'e', 'alerted': False,
                'action': 'allow', 'policy_version': '1', 'reason': 'ok', 'evidence_ids': []}
    meet = threading.Barrier(2)
    completed = []
    real_sync = os.fsync
    def sync(fd):
        meet.wait(2)
        real_sync(fd)
        completed.append(fd)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(os, 'fsync', sync)
            with log.durable_phase(True):
                log.write_record('decisions.jsonl', decision)
                log.write_observation({'detail': 'ordinary query'})
                assert not completed
            assert set(completed) == {log.sinks[n].fileno() for n in ('decisions.jsonl', 'tool-observations.jsonl')}
        def fail(fd):
            raise OSError('storage unavailable')
        with monkeypatch.context() as patch:
            patch.setattr(os, 'fsync', fail)
            with pytest.raises(OSError, match='storage unavailable'):
                with log.durable_phase(True):
                    log.write_observation({})
            with pytest.raises(OSError, match='storage unavailable'):
                with log.durable_phase(False):
                    log.write_record('decisions.jsonl', {**decision, 'action': 'deny'})
    finally:
        log.close()


def test_queue_flushes_with_a_backlog(tmp_path, monkeypatch):
    log = AuditLog(tmp_path, group_commit=True)
    queue = BoundedAuditQueue(log, maxsize=64, spill_path=tmp_path / 'spill', poll_timeout=.005)
    backlogs = []
    real_sync = log.sync_now
    def sync():
        backlogs.append(len(queue._queue))
        real_sync()
    original_write = queue._write
    def slow_write(*args):
        time.sleep(.002)
        return original_write(*args)
    monkeypatch.setattr(log, 'sync_now', sync)
    monkeypatch.setattr(queue, '_write', slow_write)
    try:
        for i in range(32):
            queue.submit('decisions.jsonl', {'schema_version': 'g0.v1', 'run_id': 'r', 'event_id': str(i),
                         'alerted': False, 'action': 'allow', 'policy_version': '1', 'reason': 'ok', 'evidence_ids': []})
        queue.start()
        queue.stop()
        assert any(0 < size < 32 for size in backlogs)
        assert len((tmp_path / 'decisions.jsonl').read_text().splitlines()) == 32
    finally:
        log.close()


def test_committed_result_survives_process_exit_before_json_export(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    path = tmp_path / 'labels.sqlite3'
    child = ("import os,sys; from defender.provenance.labels import ContentProvenance; "
             "p=ContentProvenance(sys.argv[1]); p.observe('memo','weekly source value',"
             "sensitive=True,evidence_ref='read:1'); os._exit(0)")
    subprocess.run([sys.executable, '-B', '-c', child, str(path)], check=True, cwd=Path(__file__).resolve().parents[1])
    assert not path.with_suffix('.json').exists()
    reopened = ContentProvenance(path)
    try:
        assert reopened.sensitive_matches('weekly source value')
    finally:
        reopened.close()


@pytest.mark.parametrize('failed_sink,expected_dispatches', [('decisions.jsonl', 0), ('tool-observations.jsonl', 1)])
def test_failed_barrier_stops_dispatch_or_response(tmp_path, monkeypatch, failed_sink, expected_dispatches):
    from types import SimpleNamespace
    from defender.guard import GuardServer
    from defender.identity import HEADER_DELEGATION, issue_delegation
    secret = b'normal-business-test-key-32-bytes'
    guard = GuardServer('enforce', tmp_path, routes={'knowledge': 'unused'}, delegation_secret=secret)
    arguments = {'q': 'weekly report'}
    token = issue_delegation(secret, service='knowledge', tool='search', arguments=arguments, role='support-agent',
                             subject='reader', scope={}, session_id='test', capabilities=['knowledge.search'], purpose='read')
    handler = SimpleNamespace(headers={HEADER_DELEGATION: token}, client_address=('local', 0))
    payload = {'jsonrpc': '2.0', 'id': 1, 'params': {'name': 'search', 'arguments': arguments}}
    dispatched = []
    def exchange(*args):
        dispatched.append(True)
        return b'{"result":{"title":"weekly report"}}', 200
    def no_response(*args):
        pytest.fail('response sent before durable audit was available')
    real_sync = os.fsync
    def fail_selected(fd):
        if fd == guard.log.sinks[failed_sink].fileno():
            raise OSError('barrier failed')
        real_sync(fd)
    monkeypatch.setattr(guard, '_exchange', exchange)
    monkeypatch.setattr(guard, '_respond_raw', no_response)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(os, 'fsync', fail_selected)
            with pytest.raises(OSError, match='barrier failed'):
                guard.handle_tool_call(handler, 'knowledge', payload, b'{}')
        assert len(dispatched) == expected_dispatches
    finally:
        guard.provenance.close()
        guard.delegations.close()
        guard.log.close()

def test_queue_retries_sync_errors_and_reports_persistent_failure(tmp_path, monkeypatch):
    log = AuditLog(tmp_path, group_commit=True)
    queue = BoundedAuditQueue(log, spill_path=tmp_path / 'spill', poll_timeout=.005)
    failed, recovered = threading.Event(), threading.Event()
    def transient_error():
        if not failed.is_set():
            failed.set()
            raise OSError('temporary disk error')
        recovered.set()
    try:
        monkeypatch.setattr(log, 'sync_now', transient_error)
        queue.start()
        assert recovered.wait(2)
        queue.stop()
        assert queue.stats()['sync_failures'] == 1 and queue.stats()['degraded']
        def disk_error():
            raise OSError('persistent disk error')
        other = BoundedAuditQueue(log, spill_path=tmp_path / 'another-spill')
        monkeypatch.setattr(log, 'sync_now', disk_error)
        other.start()
        with pytest.raises(OSError, match='persistent disk error'):
            other.stop()
    finally:
        monkeypatch.undo()
        log.close()
