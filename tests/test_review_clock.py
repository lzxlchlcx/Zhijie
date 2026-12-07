"""Guard monotonic challenge freshness: wall clocks cannot renew a response."""
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from unittest.mock import patch

import pytest

from defender.contracts.versions import read_runtime_measurement, RuntimeMeasurementError
from defender.guard.runtime_challenges import RuntimeChallenges
from deploy.runtime_observer import atomic_write, measure_local_process, read_challenge, observe_one, watch_one


@pytest.fixture
def registry(tmp_path):
    value = RuntimeChallenges(tmp_path/'challenges', ['clock', 'other'])
    value.directory.mkdir()
    value._publish()
    yield value
    value.stop()


def record(registry, **changes):
    value = {'service': 'clock', 'status': 'ok', 'measurement_started_at': 100,
             'measurement_completed_at': 100.2, 'measurement_duration_monotonic_seconds': .2,
             'instance_id': 'test', 'manifest': {'image': 'approved'},
             'challenge': read_challenge(registry.directory, 'clock')}
    value.update(changes)
    return value


def test_wall_clock_offsets_do_not_affect_guard_monotonic_freshness(tmp_path, registry):
    atomic_write(tmp_path/'clock.json', record(registry))
    for now in (-1e12, 0, 100.12, 1e12):
        diagnostic = {}
        assert read_runtime_measurement(tmp_path, 'clock', now=now,
            challenge_verifier=registry.verify, diagnostic=diagnostic)['status'] == 'ok'
        assert diagnostic['clock_domain'] == 'guard_monotonic'
        assert diagnostic['challenge_age_seconds'] < 2
        assert diagnostic['measurement_sha256'].startswith('sha256:')


def test_expired_response_cannot_renew_on_read_or_wall_clock_change(tmp_path, registry):
    value = record(registry)
    atomic_write(tmp_path/'clock.json', value)
    assert read_runtime_measurement(tmp_path, 'clock', challenge_verifier=registry.verify)
    nonce = value['challenge']['nonce']
    registry._issued['clock'][nonce] = time.monotonic() - 2.01
    # Refreshing metadata cannot refresh the locally issued nonce's age.
    value.update(measurement_started_at=time.time(), measurement_completed_at=time.time())
    atomic_write(tmp_path/'clock.json', value)
    for _ in range(2):
        with pytest.raises(RuntimeMeasurementError, match='expired'):
            read_runtime_measurement(tmp_path, 'clock', now=-1e12, challenge_verifier=registry.verify)


@pytest.mark.parametrize('changes,reason', [
    ({'measurement_duration_monotonic_seconds': 2.001}, 'duration'),
    ({'measurement_duration_monotonic_seconds': -1}, 'duration'),
    ({'measurement_duration_monotonic_seconds': None}, 'duration'),
    ({'measurement_duration_monotonic_seconds': float('nan')}, 'duration'),
    ({'status': 'error'}, 'unavailable'),
    ({'service': 'wrong'}, 'unavailable'),
    ({'challenge': None}, 'challenge'),
    ({'challenge': {'service': 'clock', 'issuer_id': 'forged', 'nonce': 'forged'}}, 'challenge'),
])
def test_invalid_evidence_fails_with_record_identity(tmp_path, registry, changes, reason):
    path = tmp_path/'clock.json'
    atomic_write(path, record(registry, **changes))
    with pytest.raises(RuntimeMeasurementError, match=reason) as error:
        read_runtime_measurement(tmp_path, 'clock', challenge_verifier=registry.verify)
    assert error.value.diagnostic['measurement_sha256'] == 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()


def test_missing_verifier_never_falls_back_to_wall_clock(tmp_path, registry):
    atomic_write(tmp_path/'clock.json', record(registry))
    with pytest.raises(RuntimeMeasurementError, match='requires guard monotonic'):
        read_runtime_measurement(tmp_path, 'clock', now=100.3)


def test_cross_service_and_guard_restart_reject_old_responses(tmp_path, registry):
    value = record(registry)
    value['challenge'] = read_challenge(registry.directory, 'other')
    value['challenge']['service'] = 'clock'
    atomic_write(tmp_path/'clock.json', value)
    with pytest.raises(RuntimeMeasurementError, match='challenge'):
        read_runtime_measurement(tmp_path, 'clock', challenge_verifier=registry.verify)
    atomic_write(tmp_path/'clock.json', record(registry))
    restarted = RuntimeChallenges(tmp_path/'new-issuer', ['clock'])
    with pytest.raises(RuntimeMeasurementError, match='issuer'):
        read_runtime_measurement(tmp_path, 'clock', challenge_verifier=restarted.verify)


@pytest.mark.parametrize('raw', ['{broken', '[]', 'null', '"string"'])
def test_malformed_and_nonobject_are_closed(tmp_path, registry, raw):
    (tmp_path/'clock.json').write_text(raw)
    with pytest.raises(RuntimeMeasurementError):
        read_runtime_measurement(tmp_path, 'clock', challenge_verifier=registry.verify)


def test_real_host_observer_measures_after_reading_guard_challenge(tmp_path, registry):
    actual = measure_local_process('clock', os.getpid(), [Path(__file__).resolve()],
                                   challenge_directory=registry.directory)
    assert actual['measurement_duration_monotonic_seconds'] >= 0
    atomic_write(tmp_path/'clock.json', actual)
    assert read_runtime_measurement(tmp_path, 'clock', challenge_verifier=registry.verify) == actual
    expected = read_challenge(registry.directory, 'clock')
    def fresh(service, container, paths):
        registry._publish()
        return record(registry)
    with patch('deploy.runtime_observer.measure', side_effect=fresh):
        result = observe_one('clock', 'fake', tmp_path, challenges=registry.directory)
    assert result['challenge'] == expected, 'nonce must be captured before actual measurement starts'
    with patch('deploy.runtime_observer.measure') as measure:
        observe_one('clock', 'fake', tmp_path, challenges=tmp_path/'missing')
        measure.assert_not_called()


def test_slow_observer_expires_without_blocking_healthy_service_refresh(tmp_path):
    registry = RuntimeChallenges(tmp_path/'challenges', ['slow', 'fast'], ttl_seconds=.75, interval_seconds=.05).start()
    stop, entered, release = threading.Event(), threading.Event(), threading.Event()
    def fresh(service, container, paths):
        started, mono = time.time(), time.monotonic()
        if service == 'slow':
            entered.set()
            assert release.wait(3)
        return {'service': service, 'status': 'ok', 'measurement_started_at': started,
                'measurement_completed_at': time.time(), 'measurement_duration_monotonic_seconds': time.monotonic()-mono}
    threads = [threading.Thread(target=watch_one, args=(name, name, tmp_path),
               kwargs={'challenges': registry.directory, 'interval': .02, 'stop': stop}) for name in ('slow', 'fast')]
    try:
        with patch('deploy.runtime_observer.measure', side_effect=fresh):
            for thread in threads:
                thread.start()
            assert entered.wait(1)
            deadline = time.monotonic()+1
            while not (tmp_path/'fast.json').exists():
                assert time.monotonic() < deadline
                time.sleep(.01)
            nonces = set()
            for _ in range(10):
                current = read_runtime_measurement(tmp_path, 'fast', challenge_verifier=registry.verify)
                nonces.add(current['challenge']['nonce'])
                time.sleep(.1)
            stop.set()
            release.set()
            for thread in threads:
                thread.join(timeout=2)
                assert not thread.is_alive()
            assert len(nonces) >= 3
            with pytest.raises(RuntimeMeasurementError, match='expired|unknown'):
                read_runtime_measurement(tmp_path, 'slow', challenge_verifier=registry.verify)
            assert read_runtime_measurement(tmp_path, 'fast', challenge_verifier=registry.verify)
    finally:
        stop.set()
        release.set()
        for thread in threads:
            if thread.ident:
                thread.join(timeout=3)
        registry.stop()


@pytest.mark.parametrize('code', ['expired_nonce', 'unknown_nonce', 'issuer_mismatch', 'service_mismatch', 'invalid_nonce'])
def test_structured_challenge_error_is_preserved_without_string_inference(tmp_path, registry, code):
    class ClassifiedChallengeError(ValueError):
        def __init__(self):
            super().__init__('same human-readable error for every classification')
            self.code = code
            self.diagnostic = {'challenge_age_seconds':2.3, 'issued_monotonic_seconds':100,
                               'challenge_ttl_seconds':2}
    def verifier(service, challenge):
        raise ClassifiedChallengeError()
    atomic_write(tmp_path/'clock.json', record(registry))
    diagnostic = {}
    with pytest.raises(RuntimeMeasurementError) as error:
        read_runtime_measurement(tmp_path, 'clock', challenge_verifier=verifier, diagnostic=diagnostic)
    assert error.value.diagnostic['challenge_error_code'] == code
    assert diagnostic['challenge_age_seconds'] == 2.3
    assert diagnostic['measurement_sha256'] == 'sha256:'+hashlib.sha256((tmp_path/'clock.json').read_bytes()).hexdigest()
    # Reusing the output dictionary cannot turn a new malformed file into an
    # expired-nonce retry. The caller decides waiting solely from the new code.
    (tmp_path/'clock.json').write_text('{malformed')
    with pytest.raises(RuntimeMeasurementError):
        read_runtime_measurement(tmp_path, 'clock', challenge_verifier=verifier, diagnostic=diagnostic)
    assert 'challenge_error_code' not in diagnostic
