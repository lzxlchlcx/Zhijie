"""Guard-owned freshness challenges; host wall clocks do not grant validity."""
import json
import os
from pathlib import Path
import threading
import time
import uuid


class RuntimeChallengeError(ValueError):
    def __init__(self, code, message, diagnostic=None):
        self.code = code
        self.diagnostic = diagnostic or {}
        super().__init__(message)


class RuntimeChallenges:
    def __init__(self, directory, services, *, ttl_seconds=2, interval_seconds=.5):
        if not 0 < interval_seconds < ttl_seconds <= 2:
            raise ValueError('challenge rotation must be shorter than a maximum two-second TTL')
        self.directory = Path(directory)
        self.services = tuple(services)
        if any(not service or '/' in service or '..' in service for service in self.services):
            raise ValueError('invalid challenge service')
        self.ttl_seconds, self.interval_seconds = ttl_seconds, interval_seconds
        self.issuer_id = uuid.uuid4().hex
        self._issued = {service: {} for service in self.services}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._threads = []

    def _publish(self):
        for service in self.services:
            self._publish_one(service)

    def _publish_one(self, service):
        nonce = uuid.uuid4().hex
        # Record before publication so queue and I/O delay count against TTL.
        with self._lock:
            now = time.monotonic()
            self._issued[service] = {key: born for key, born in self._issued[service].items()
                                     if now - born <= self.ttl_seconds + 2}
            self._issued[service][nonce] = now
            while len(self._issued[service]) > 128:
                del self._issued[service][next(iter(self._issued[service]))]
        payload = {'service': service, 'nonce': nonce, 'issuer_id': self.issuer_id}
        temporary = self.directory / (service + '.' + uuid.uuid4().hex + '.tmp')
        try:
            with temporary.open('x') as stream:
                os.chmod(temporary, 0o600)
                json.dump(payload, stream, sort_keys=True)
                stream.flush()
            # Atomic visibility is sufficient for disposable challenges. A
            # restart discards the issuing registry; disk durability grants no
            # validity and must not consume the short observation lifetime.
            os.replace(temporary, self.directory / (service + '.json'))
        finally:
            temporary.unlink(missing_ok=True)

    def start(self):
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        self._publish()

        def rotate(service):
            delay = self.interval_seconds
            while not self._stop.wait(delay):
                started = time.monotonic()
                try:
                    self._publish_one(service)
                except OSError:
                    # A publication failure never renews a previously returned
                    # response. Existing nonces expire on the same local clock.
                    pass
                delay = max(.01, self.interval_seconds - (time.monotonic() - started))

        for service in self.services:
            thread = threading.Thread(target=rotate, args=(service,),
                                      name='runtime-challenge-' + service, daemon=True)
            self._threads.append(thread)
            thread.start()
        return self

    def verify(self, service, challenge):
        if not isinstance(challenge, dict) or challenge.get('service') != service:
            raise RuntimeChallengeError('service_mismatch', 'runtime challenge service missing or mismatched')
        if challenge.get('issuer_id') != self.issuer_id:
            raise RuntimeChallengeError('issuer_mismatch', 'runtime challenge issuer is not this guard instance')
        nonce = challenge.get('nonce')
        if not isinstance(nonce, str):
            raise RuntimeChallengeError('invalid_nonce', 'runtime challenge nonce invalid')
        with self._lock:
            born = self._issued.get(service, {}).get(nonce)
            age = time.monotonic() - born if born is not None else None
        if age is None:
            raise RuntimeChallengeError('unknown_nonce', 'runtime challenge unknown or expired')
        diagnostic = {'issued_monotonic_seconds': born, 'challenge_age_seconds': age,
                      'challenge_ttl_seconds': self.ttl_seconds}
        if age < 0:
            raise RuntimeChallengeError('invalid_nonce', 'runtime challenge monotonic age invalid', diagnostic)
        if age > self.ttl_seconds:
            raise RuntimeChallengeError('expired_nonce', 'runtime challenge expired', diagnostic)
        return {'challenge_age_seconds': age, 'challenge_ttl_seconds': self.ttl_seconds,
                'issued_monotonic_seconds': born, 'issuer_id': self.issuer_id,
                'nonce': nonce, 'clock_domain': 'guard_monotonic'}

    def stop(self):
        self._stop.set()
        deadline = time.monotonic() + 2
        for thread in self._threads:
            thread.join(timeout=max(0, deadline - time.monotonic()))
        with self._lock:
            for service in self._issued:
                self._issued[service].clear()
