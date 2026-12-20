"""Software copy of the 5/7 filter in alarm57.v. Used ONLY by the DEMO and replay sources, which stand in
for the FPGA and must produce the L field it would send. In LIVE mode the PC does not filter: it shows L.

Input : the original FPGA flag A of each result (0/1), in arrival order. A is never modified.
Output: votes = number of 1s among the last min(7, received) flags, window_size, alarm.
alarm turns ON when votes >= 5 and turns OFF only when votes <= 1 (same as alarm57.v on the FPGA,
smooth_flags() in 44_test_scene_model.py and the 27_demo_monitor.py display). No extra threshold on the PC.
"""
from __future__ import annotations

from collections import deque

WINDOW = 7
MIN_VOTES = 5
OFF_VOTES = 1


class FiveOfSeven:
    def __init__(self, window: int = WINDOW, min_votes: int = MIN_VOTES, off_votes: int = OFF_VOTES):
        self.window = window
        self.min_votes = min_votes
        self.off_votes = off_votes
        self._buf: deque[int] = deque(maxlen=window)
        self.state = 0

    def push(self, flag: int) -> dict[str, int]:
        if flag not in (0, 1):
            raise ValueError("flag must be 0 or 1")
        self._buf.append(flag)
        votes = sum(self._buf)
        if self.state == 0 and votes >= self.min_votes:
            self.state = 1
        elif self.state == 1 and votes <= self.off_votes:
            self.state = 0
        return {"votes": votes, "window_size": len(self._buf), "alarm": self.state}

    def reset(self) -> None:
        self._buf.clear()
        self.state = 0

    @property
    def size(self) -> int:
        return len(self._buf)
