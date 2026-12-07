import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from defender.guard.runtime_challenges import RuntimeChallenges


def test_rotation_keeps_recent_responses_then_expires_them(tmp_path):
    registry = RuntimeChallenges(tmp_path, ['monitoring'])
    clock = [100.]
    with patch('defender.guard.runtime_challenges.time', SimpleNamespace(monotonic=lambda: clock[0])):
        registry._publish()
        path = tmp_path / 'monitoring.json'
        original = json.loads(path.read_text())
        clock[0] += .5
        registry._publish()
        assert json.loads(path.read_text()) != original
        assert registry.verify('monitoring', original)['clock_domain'] == 'guard_monotonic'
        clock[0] += 1.6
        with pytest.raises(ValueError, match='expired'):
            registry.verify('monitoring', original)
        assert registry.verify('monitoring', json.loads(path.read_text()))['challenge_age_seconds'] == pytest.approx(1.6)
        registry.stop()


def test_cross_service_forgery_and_guard_restart_do_not_revalidate(tmp_path):
    first = RuntimeChallenges(tmp_path, ['monitoring', 'customer-db']).start()
    original = json.loads((tmp_path / 'monitoring.json').read_text())
    with pytest.raises(ValueError, match='service'):
        first.verify('customer-db', original)
    with pytest.raises(ValueError, match='unknown'):
        first.verify('monitoring', {**original, 'nonce': 'invented'})
    first.stop()
    second = RuntimeChallenges(tmp_path, ['monitoring']).start()
    try:
        with pytest.raises(ValueError, match='issuer'):
            second.verify('monitoring', original)
        assert second.verify('monitoring', json.loads((tmp_path / 'monitoring.json').read_text()))
    finally:
        second.stop()
