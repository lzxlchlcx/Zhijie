"""Audit pipeline (G3 M04/M08): bounded queueing with visible loss accounting.

BoundedAuditQueue fronts the guard's synchronous AuditLog: bulk records go
through a depth-bounded worker with disk spill and restart recovery, while
denial-critical records keep the direct fsync-before-response path.
"""
from defender.audit.queue import SINK_KINDS, BoundedAuditQueue

__all__ = ["BoundedAuditQueue", "SINK_KINDS"]
