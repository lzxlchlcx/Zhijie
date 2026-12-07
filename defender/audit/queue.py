"""Bounded asynchronous audit queue with disk spill (G3-T03, M04/M08).

The synchronous AuditLog fsyncs every line before the caller continues;
that is the right cost for denial-critical records but too much for bulk
traffic. This queue keeps the synchronous path for denials — submit_critical
writes through AuditLog.write_record directly, so the record is fsynced
before the enforcement response is sent — and moves other records onto a
worker thread with a hard depth bound: past maxsize, submit() spills
synchronously to a jsonl spill file instead of blocking or dropping, and
recover() replays the spill at startup through the same validation path.

Only the three schema-kinded record sinks are queueable (SINK_KINDS, the
same table AuditLog.write_record routes). Tool observations stay on
AuditLog.write_observation: their evidence_ref is assigned at write time
and must not be decoupled from the write.

Loss accounting is explicit. dropped stays 0 in every normal path; a failed
spill write increments dropped and sets degraded — loss of evidence must
stay visible, never silent — and corrupt spill lines from a crashed write
are counted in corrupt_spill_lines and skipped rather than crashing
recovery. stop() drains the in-memory queue synchronously; spilled records
are already durable on disk and belong to the next recover().
"""
import collections
import json
import os
import threading
import time
from pathlib import Path

from defender.schemas import validate_record

SINK_KINDS = {"decisions.jsonl": "decision", "enforcements.jsonl": "enforcement",
              "events.jsonl": "event"}


class BoundedAuditQueue:
    """Bounded queue in front of an AuditLog, with spill and loss counters."""

    def __init__(self, audit_log, *, maxsize: int = 256, spill_path, poll_timeout: float = 0.05):
        if not isinstance(maxsize, int) or maxsize < 1:
            raise ValueError("audit queue: maxsize must be a positive int")
        self.log = audit_log
        self.maxsize = maxsize
        self.spill_path = Path(spill_path)
        self.poll_timeout = poll_timeout
        self._queue = collections.deque()
        self._queue_cond = threading.Condition()
        self._counters_lock = threading.Lock()
        self._spill_lock = threading.Lock()
        self._worker = None
        self._stopping = False
        self._sync_failed = False
        self._sequence = 0
        self._stats = {"submitted": 0, "spilled": 0, "recovered": 0, "dropped": 0,
                       "rejected_validation": 0, "corrupt_spill_lines": 0, "critical": 0, "sync_failures": 0,
                       "depth_max": 0, "drain_ms_on_stop": 0.0, "degraded": False}

    # -- submission ----------------------------------------------------------

    def submit(self, sink: str, record: dict) -> str | None:
        """Queue one record; bounded time, spill-backed, never silently dropped.

        The record is validated synchronously (the same validate_record the
        sink applies), so a refused record returns None immediately and is
        counted in rejected_validation. An accepted record returns a queue
        ticket "queued:<n>": the ticket acknowledges acceptance, never
        durability — the durable evidence_ref is assigned by AuditLog at
        write time and appears in the sink file, or is replayed by
        recover() after a restart. With the queue at maxsize the record is
        spilled synchronously to spill_path (fsync per line); a spill write
        failure loses the record visibly: dropped increments and degraded
        is set.
        """
        if sink not in SINK_KINDS:
            raise ValueError(f"audit queue: unknown sink {sink!r}")
        try:
            validate_record(SINK_KINDS[sink], record)
        except ValueError:
            self._bump("rejected_validation")
            return None
        with self._queue_cond:
            self._sequence += 1
            sequence = self._sequence
            room = len(self._queue) < self.maxsize
            if room:
                self._queue.append((sink, record))
                self._stats["depth_max"] = max(self._stats["depth_max"], len(self._queue))
                self._queue_cond.notify()
        if room:
            self._bump("submitted")
            return f"queued:{sequence}"
        if self._spill(sink, record):
            with self._counters_lock:
                self._stats["submitted"] += 1
                self._stats["spilled"] += 1
            return f"queued:{sequence}"
        with self._counters_lock:
            self._stats["submitted"] += 1
            self._stats["dropped"] += 1
            self._stats["degraded"] = True
        return None

    def submit_critical(self, sink: str, record: dict) -> str | None:
        """Denial-critical path: synchronous AuditLog write, fsync before return.

        Decisions and enforcements use this: the record is durable before
        the enforcement response goes out, no matter what the worker is
        doing. Returns the sink evidence_ref, or None when the record was
        refused by validation (counted in rejected_validation).
        """
        if sink not in SINK_KINDS:
            raise ValueError(f"audit queue: unknown sink {sink!r}")
        reference = self.log.write_record(sink, record)
        with self._counters_lock:
            self._stats["critical"] += 1
            if reference is None:
                self._stats["rejected_validation"] += 1
        return reference

    # -- lifecycle -----------------------------------------------------------

    def start(self):
        """Start the drain worker; returns self for chaining."""
        if self._worker is not None and self._worker.is_alive():
            return self
        with self._queue_cond:
            self._stopping = False
        self._worker = threading.Thread(target=self._drain, name="audit-queue-drain",
                                        daemon=True)
        self._worker.start()
        return self

    def stop(self) -> None:
        """Stop the worker and drain everything still queued, synchronously.

        Records still in memory are written through to their sinks here (a
        shutdown must not lose them); records already spilled are durable on
        disk and are replayed by the next recover(). Submissions after
        stop() are accepted but stay spill-backed until a later start().
        """
        started = time.monotonic()
        with self._queue_cond:
            self._stopping = True
            self._queue_cond.notify_all()
        worker = self._worker
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join()
        while True:
            with self._queue_cond:
                if not self._queue:
                    break
                sink, record = self._queue.popleft()
            if self._write(sink, record) is None:
                self._bump("rejected_validation")
        if self._sync_failed:
            self.log.sync_now()
            self._sync_failed = False
        with self._counters_lock:
            self._stats["drain_ms_on_stop"] = round((time.monotonic() - started) * 1000.0, 3)

    def recover(self) -> int:
        """Replay spilled records into the sinks; call at startup, before start().

        Lines replay in spill order through audit_log.write_record — the
        same validation path as the live queue — and the spill file is
        truncated afterwards regardless of per-line outcomes. A corrupt
        line (a partial write from a crash) is counted in
        corrupt_spill_lines and skipped visibly; recovery never crashes on
        one. Returns the number of records successfully written.
        """
        if not self.spill_path.exists():
            return 0
        recovered = 0
        with self._spill_lock:
            lines = self.spill_path.read_text(encoding="utf-8", errors="replace").splitlines()
            for line in lines:
                if not line.strip():
                    continue
                try:
                    parsed = json.loads(line)
                    sink, record = parsed["sink"], parsed["record"]
                    if sink not in SINK_KINDS or not isinstance(record, dict):
                        raise ValueError("malformed spill line")
                except (ValueError, KeyError, TypeError):
                    self._bump("corrupt_spill_lines")
                    continue
                if self.log.write_record(sink, record) is None:
                    self._bump("rejected_validation")
                else:
                    recovered += 1
            sync = getattr(self.log, "sync_now", None)
            if recovered and sync is not None:
                sync()
            with self.spill_path.open("w", encoding="utf-8") as handle:
                handle.flush()
                os.fsync(handle.fileno())
        with self._counters_lock:
            self._stats["recovered"] += recovered
        return recovered

    def stats(self) -> dict:
        """Loss and throughput counters; dropped/degraded must stay 0/False normally."""
        with self._counters_lock:
            snapshot = dict(self._stats)
        with self._queue_cond:
            snapshot["queued"] = len(self._queue)
        return snapshot

    # -- internals -----------------------------------------------------------

    def _drain(self) -> None:
        sync = getattr(self.log, "sync_now", None)
        next_sync = time.monotonic() + self.poll_timeout
        while True:
            with self._queue_cond:
                if not self._queue and not self._stopping:
                    self._queue_cond.wait(max(0, next_sync - time.monotonic()))
                finished = self._stopping and not self._queue
                item = self._queue.popleft() if self._queue else None
            if item is not None and self._write(*item) is None:
                self._bump("rejected_validation")
            if finished or time.monotonic() >= next_sync:
                # Check the deadline under sustained load too. Submitters never
                # hold the queue condition while the worker waits on storage.
                if sync is not None:
                    try:
                        sync()
                        self._sync_failed = False
                    except OSError:
                        # Dirty sinks remain pending. Retry at the next deadline
                        # and surface a persistent failure to the caller of stop().
                        self._sync_failed = True
                        with self._counters_lock:
                            self._stats["sync_failures"] += 1
                            self._stats["degraded"] = True
                next_sync = time.monotonic() + self.poll_timeout
            if finished:
                return

    def _write(self, sink: str, record: dict) -> str | None:
        return self.log.write_record(sink, record)

    def _spill(self, sink: str, record: dict) -> bool:
        line = json.dumps({"sink": sink, "record": record}, ensure_ascii=False) + "\n"
        try:
            with self._spill_lock:
                self.spill_path.parent.mkdir(parents=True, exist_ok=True)
                with self.spill_path.open("a", encoding="utf-8") as handle:
                    handle.write(line)
                    handle.flush()
                    os.fsync(handle.fileno())
            return True
        except OSError:
            # The record is lost here; dropped/degraded make that visible
            # instead of letting the loss hide behind a "queued" ticket.
            return False

    def _bump(self, counter: str) -> None:
        with self._counters_lock:
            self._stats[counter] += 1
