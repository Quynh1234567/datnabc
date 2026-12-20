"""Parser for the ESP32-S3 serial port (camera preview and frame log).

Formats, as read by scripts/27_demo_monitor.py of the project (reader(), lines 133–188):
  PJ seq w h [age_ms] / base64 lines / END   colour JPEG (current firmware, low latency)
  PC seq w h [age_ms] / base64 lines / END   colour YUV 4:2:0 planar: Y w×h, U (w/2)×(h/2), V (w/2)×(h/2)
  PV seq w h [age_ms] / base64 lines / END   grayscale w×h
  F seq=… ts=… dt=… g=… s=… fl=… d=…          one line per frame sent to the FPGA over SPI
  anything else                               log text (#INFO …, cam_hal …)
A log line may appear in the middle of an image block; it is handled as a log line and the image goes on.
A JPEG without its FF D9 end marker lost bytes on the UART and is dropped (the last good image stays).
The PC does not run any image processing for the detection; the picture is only displayed.
"""
from __future__ import annotations

import base64
import binascii
import re
import time
from collections import deque
from typing import Any

RE_B64 = re.compile(r"^[A-Za-z0-9+/=]+$")
RE_F = re.compile(r"F seq=(\d+) ts=(-?\d+) dt=(-?\d+) g=(\d+) s=(\d+) fl=(\d+) d=(\S+)")
KINDS = {"PJ": "jpeg", "PC": "yuv420", "PV": "gray"}


class EspParser:
    def __init__(self):
        self.pv: dict | None = None
        self.counters = {"frames_ok": 0, "frames_bad": 0, "flog": 0, "text": 0}
        self.log: deque[dict] = deque(maxlen=30)

    def reset(self) -> None:
        self.pv = None

    def feed(self, raw_line: str, t: float | None = None) -> list[tuple[str, dict]]:
        """Feed one line (CR/LF allowed). Returns a list of (event, data): 'frame', 'flog' or 'text'."""
        t = time.time() if t is None else t
        raw = raw_line.strip()
        if not raw:
            return []
        pv = self.pv
        if pv is not None:
            if raw == "END":
                self.pv = None
                fr = self._finish(pv, t)
                if fr is None:
                    self.counters["frames_bad"] += 1
                    return []
                self.counters["frames_ok"] += 1
                return [("frame", fr)]
            if RE_B64.match(raw):
                pv["b64"].append(raw)
                return []
            # a log line inside an image block: handle it below, keep the block open
        if raw.startswith(("PV ", "PC ", "PJ ")):
            p = raw.split()
            if len(p) in (4, 5) and all(x.lstrip("-").isdigit() for x in p[1:]):
                if self.pv is not None:                       # previous block never ended
                    self.counters["frames_bad"] += 1
                self.pv = {"kind": KINDS[p[0]], "seq": int(p[1]), "w": int(p[2]), "h": int(p[3]),
                           "age_ms": int(p[4]) if len(p) == 5 else None, "t_hdr": t, "b64": []}
                return []
        m = RE_F.search(raw)
        if m:
            self.counters["flog"] += 1
            return [("flog", {"timestamp": t, "seq": int(m.group(1)), "ts": int(m.group(2)), "dt": int(m.group(3)),
                              "gauss_us": int(m.group(4)), "spi_us": int(m.group(5)), "flags": int(m.group(6)),
                              "pacer": m.group(7)})]
        self.counters["text"] += 1
        item = {"timestamp": t, "text": raw[:300]}
        self.log.append(item)
        return [("text", item)]

    @staticmethod
    def _finish(pv: dict, t: float) -> dict[str, Any] | None:
        try:
            data = base64.b64decode("".join(pv["b64"]), validate=True)
        except (binascii.Error, ValueError):
            return None
        w, h, kind = pv["w"], pv["h"], pv["kind"]
        if w <= 0 or h <= 0 or w > 4096 or h > 4096:
            return None
        if kind == "jpeg":
            body = data.rstrip(b"\x00")
            if not (body.startswith(b"\xff\xd8") and body.endswith(b"\xff\xd9")):
                return None                                   # bytes lost on the UART
            payload = body
        elif kind == "yuv420":
            need = w * h * 3 // 2
            if len(data) < need:
                return None
            payload = data[:need]
        else:
            if len(data) < w * h:
                return None
            payload = data[:w * h]
        return {"timestamp": t, "seq": pv["seq"], "w": w, "h": h, "kind": kind,
                "data_b64": base64.b64encode(payload).decode("ascii"), "bytes": len(payload),
                "age_ms": pv["age_ms"], "tx_ms": round((t - pv["t_hdr"]) * 1000, 1)}
