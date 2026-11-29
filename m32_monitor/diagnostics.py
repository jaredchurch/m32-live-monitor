"""Structured diagnostics for the read-only M32 OSC transport."""
from collections import Counter, deque, defaultdict
import socket
import time

STALE_AFTER_SECONDS = 120
SYNC_INTERVAL_SECONDS = 30


class OscDiagnostics:
    def __init__(self, console_host):
        self.console_host = console_host
        self.expected = set()
        self.cycle_received = set()
        self.last_received = {}
        self.response_history = defaultdict(lambda: deque(maxlen=5))
        self.counters = Counter()
        self.events = deque(maxlen=100)
        self.last_cycle_at = None
        self.cycle_started_at = None
        self.last_error = None
        self.recording = True

    def event(self, kind, message, address=None, detail=None):
        if not self.recording:
            return
        self.counters[kind] += 1
        item = {"time": time.time(), "kind": kind, "message": str(message), "address": address, "detail": detail}
        self.events.appendleft(item)
        self.last_error = item

    def begin_cycle(self, addresses):
        self.expected = set(addresses)
        self.cycle_received.clear()
        self.cycle_started_at = time.time()

    def received(self, address, value=None):
        if not self.recording:
            return
        received_at = time.time()
        if address in self.expected:
            self.cycle_received.add(address)
        self.last_received[address] = received_at
        self.response_history[address].appendleft({"time": received_at, "value": value})
        self.counters["valid_responses"] += 1

    def clear(self):
        """Clear captured diagnostics while retaining the current enquiry definition."""
        self.cycle_received.clear()
        self.last_received.clear()
        self.response_history.clear()
        self.counters.clear()
        self.events.clear()
        self.last_error = None
        self.last_cycle_at = None

    def snapshot(self, online=False):
        now = time.time()
        cycle_complete = self.last_cycle_at is not None and self.cycle_started_at is not None and self.last_cycle_at >= self.cycle_started_at
        missing = sorted(self.expected - self.cycle_received) if cycle_complete else []
        stale = [{"address": a, "age_seconds": round(now - t, 1)} for a, t in sorted(self.last_received.items()) if now - t > STALE_AFTER_SECONDS]
        try:
            resolved = socket.gethostbyname(self.console_host)
        except OSError:
            resolved = None
        return {"online": online, "recording": self.recording, "console_host": self.console_host, "resolved_host": resolved,
                "expected_count": len(self.expected), "received_count": len(self.cycle_received), "cycle_complete": cycle_complete,
                "missing_count": len(missing), "missing": missing, "stale_count": len(stale), "stale": stale,
                "counters": dict(self.counters), "last_cycle_at": self.last_cycle_at,
                "cycle_started_at": self.cycle_started_at,
                "sync_interval_seconds": SYNC_INTERVAL_SECONDS,
                "next_sync_in_seconds": (max(0.0, round(SYNC_INTERVAL_SECONDS - (now - self.last_cycle_at), 1))
                                         if self.last_cycle_at is not None else None),
                "last_error": dict(self.last_error) if self.last_error else None,
                "events": [dict(x) for x in list(self.events)[:50]],
                "recent_responses": [{"address": address, "responses": [dict(item) for item in history]}
                                     for address, history in sorted(self.response_history.items())]}
