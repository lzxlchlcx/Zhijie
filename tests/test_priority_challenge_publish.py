"""Slow publication of one service must not age other service challenges."""
import json
from pathlib import Path
import threading
import time
from unittest.mock import patch

from defender.guard.runtime_challenges import RuntimeChallenges


def test_slow_challenge_publication_does_not_expire_other_services(tmp_path):
    import defender.guard.runtime_challenges as module
    replace = module.os.replace
    armed, entered, release = threading.Event(), threading.Event(), threading.Event()

    def publish(source, destination):
        if Path(destination).name == 'slow.json' and armed.is_set():
            entered.set()
            if not release.wait(3):
                raise TimeoutError('test failed to release slow publication')
        return replace(source, destination)

    registry = RuntimeChallenges(tmp_path, ['slow', 'fast'], ttl_seconds=.3, interval_seconds=.03)
    with patch.object(module.os, 'replace', side_effect=publish):
        registry.start()
        try:
            original = json.loads((tmp_path/'fast.json').read_text())
            armed.set()
            assert entered.wait(1)
            nonces = set()
            deadline = time.monotonic()+.7
            while time.monotonic() < deadline:
                current = json.loads((tmp_path/'fast.json').read_text())
                assert registry.verify('fast', current)['challenge_age_seconds'] <= .3
                nonces.add(current['nonce'])
                time.sleep(.015)
            assert len(nonces) >= 3
            try:
                registry.verify('fast', original)
            except ValueError:
                pass
            else:
                raise AssertionError('old challenge was renewed by unrelated publication')
        finally:
            release.set()
            registry.stop()


def test_failed_publication_never_renews_the_previous_record(tmp_path):
    import pytest
    from types import SimpleNamespace
    import defender.guard.runtime_challenges as module
    clock = [100.]
    registry = RuntimeChallenges(tmp_path, ['service'])
    with patch.object(module, 'time', SimpleNamespace(monotonic=lambda:clock[0])):
        registry._publish()
        previous = json.loads((tmp_path/'service.json').read_text())
        clock[0] += 2.1
        with patch.object(module.os, 'replace', side_effect=OSError('publication unavailable')):
            with pytest.raises(OSError):
                registry._publish()
        assert json.loads((tmp_path/'service.json').read_text()) == previous
        with pytest.raises(ValueError, match='expired'):
            registry.verify('service', previous)
