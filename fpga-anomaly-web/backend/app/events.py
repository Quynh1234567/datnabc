"""Alarm events = consecutive results where the FPGA 5/7 alarm (field L) = 1.

An event opens on the first record with alarm = 1 and closes on the next record with alarm = 0.
Only values received from the source are stored; nothing is estimated.
"""
from __future__ import annotations

from collections import deque
from typing import Any


class EventTracker:
    def __init__(self, maxlen: int = 1000):
        self.events: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self.current: dict[str, Any] | None = None
        self._next_id = 1

    def reset(self) -> None:
        self.events.clear()
        self.current = None
        self._next_id = 1

    def interrupt(self, ts: float | None) -> dict | None:
        """Close an open event when the data stream breaks (reconnect, SD reset)."""
        if self.current is None:
            return None
        ev = self.current
        ev.update(end_ts=ev["last_ts"], open=False, closed_by="stream interrupted")
        self.current = None
        return ev

    def push(self, rec: dict[str, Any]) -> dict | None:
        """Feed one finished record. Returns the event dict if it opened, changed state or closed."""
        if rec["alarm"] == 1:
            if self.current is None:
                ev = {"id": self._next_id, "open": True, "mode": rec["mode"], "demo": rec["demo"],
                      "start_ts": rec["timestamp"], "end_ts": None, "last_ts": rec["timestamp"],
                      "start_n": rec["n"], "end_n": rec["n"], "pairs": 0, "flagged": 0,
                      "max_votes": 0, "min_fq": None, "fq_unknown": 0, "closed_by": None}
                self._next_id += 1
                self.events.append(ev)
                self.current = ev
                opened = True
            else:
                ev, opened = self.current, False
            ev["pairs"] += 1
            ev["flagged"] += rec["flag"]
            ev["last_ts"] = rec["timestamp"]
            ev["end_n"] = rec["n"]
            ev["max_votes"] = max(ev["max_votes"], rec["votes"])
            if rec.get("fq") is None:
                ev["fq_unknown"] += 1
            elif ev["min_fq"] is None or rec["fq"] < ev["min_fq"]:
                ev["min_fq"] = rec["fq"]
            return ev if opened else None
        if self.current is not None:
            ev = self.current
            ev.update(end_ts=rec["timestamp"], open=False, closed_by="alarm cleared")
            self.current = None
            return ev
        return None

    def list(self, limit: int = 500) -> list[dict]:
        return [dict(e, duration_s=((e["end_ts"] or e["last_ts"]) - e["start_ts"]))
                for e in list(self.events)[-limit:]]
