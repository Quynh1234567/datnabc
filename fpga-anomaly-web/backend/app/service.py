"""Glue between a line source, the parser, the history buffer and WebSocket clients.
The 5/7 alarm is decided on the FPGA (field L); the PC only shows it.

Source threads call on_line()/on_state(); results are handed to the asyncio loop through
loop.call_soon_threadsafe so every WebSocket client receives them in order.
"""
from __future__ import annotations

import asyncio
import os
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .events import EventTracker
from . import VERSION
from .esp_preview import EspParser
from .filter57 import MIN_VOTES, WINDOW
from .recorder import Recorder
from .model_params import ModelParams
from .sources import DemoSource, ReplaySource, SerialSource, Source
from .uart_parser import ParseError, SdLine, parse_line

LIVE_STALE_S = 3.0          # LIVE is "receiving" only if a record arrived within this time
ESP_BAUDS = (115200, 921600, 1500000, 2000000)
FPGA_BAUDS = (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)


@dataclass
class Settings:
    mode: str = "demo"                     # "demo" | "live"
    port: str | None = None                # COM port of the FPGA (LIVE)
    baud: int = 115200
    replay: str | None = None              # CSV/log for DEMO replay; None = synthetic demo
    replay_rate: float | None = None
    demo_rate: float = 12.5
    reconnect_s: float = 2.0
    history: int = 20000
    clock_mhz: float | None = None         # only used until an SD line gives K
    params: ModelParams = field(default_factory=ModelParams)
    keep_zv: bool = False                  # send the 48 z values to clients (large)
    serial_opener: Any = None              # tests only: replaces serial.Serial
    esp_port: str | None = None            # COM port of the ESP32-S3 (camera preview), LIVE only, optional
    esp_baud: int = 2000000                # current esp32_demo firmware (launcher setting); older firmware: 921600
    esp_opener: Any = None                 # tests only
    rec_dir: str = field(default_factory=lambda: os.environ.get(
        "FPGA_WEB_REC_DIR", str(Path(__file__).resolve().parents[1] / "recordings")))   # alarm video clips


class Hub:
    """Fan-out to many WebSocket clients. Each client has its own bounded queue."""

    def __init__(self, maxsize: int = 500):
        self.clients: set[asyncio.Queue] = set()
        self.maxsize = maxsize

    def add(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(self.maxsize)
        self.clients.add(q)
        return q

    def remove(self, q: asyncio.Queue) -> None:
        self.clients.discard(q)

    def publish(self, msg: dict) -> None:
        for q in list(self.clients):
            if q.full():                         # slow client: drop its oldest message
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(msg)


class Service:
    def __init__(self, settings: Settings):
        self.s = settings
        self.p = settings.params
        self.flags: deque[int] = deque(maxlen=WINDOW)   # last A flags, display only ("x/7")
        self.history: deque[dict] = deque(maxlen=settings.history)
        self.events = EventTracker()
        self.latest: dict | None = None
        self.hub = Hub()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.source: Source | None = None
        self.lock = threading.RLock()
        self.mode = settings.mode
        self.uart: dict[str, Any] = {"state": "closed"}
        self.sd: dict | None = None
        self.counters = {"lines_ok": 0, "lines_bad": 0, "hs": 0, "sd": 0, "reconnects": 0}
        self.bad_lines: deque[dict] = deque(maxlen=20)
        self.last_line_at: float | None = None
        self.last_record_at: float | None = None
        self.session_started = time.time()
        self._lost = False
        # ESP32-S3 preview port (optional, LIVE only)
        self.esp_source: SerialSource | None = None
        self.esp_parser = EspParser()
        self.esp: dict[str, Any] = {"state": "off"}
        self.esp_frame: dict | None = None
        self.esp_frame_at: float | None = None
        self.esp_flog: dict | None = None
        # alarm video recorder (lock order: service.lock, then recorder.lock)
        self.recorder = Recorder(settings.rec_dir, self._records_between,
                                 on_change=lambda st: self._emit({"type": "rec", "data": st}))

    def _records_between(self, t0: float, t1: float) -> list[dict]:
        with self.lock:
            return [r for r in self.history if t0 - 0.5 <= r["timestamp"] <= t1 + 0.5]

    # ------------------------------------------------------------------ lifecycle
    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def start(self) -> None:
        self._start_source()

    def stop(self) -> None:
        with self.lock:
            self.recorder.stop("data source stopped")
        if self.source:
            self.source.stop()
            self.source = None
        if self.esp_source:
            self.esp_source.stop()
            self.esp_source = None
        with self.lock:
            self.esp = {"state": "off"}

    def _make_source(self) -> Source:
        if self.mode == "live":
            if not self.s.port:
                raise ValueError("LIVE mode needs a COM port (e.g. --port COM5)")
            return SerialSource(self.on_line, self.on_state, self.s.port, self.s.baud, self.s.reconnect_s,
                                opener=self.s.serial_opener)
        if self.s.replay:
            return ReplaySource(self.on_line, self.on_state, self.s.replay, self.s.replay_rate)
        return DemoSource(self.on_line, self.on_state, self.p.thr_q, self.p.scale, self.s.demo_rate)

    def _start_source(self) -> None:
        src = self._make_source()
        with self.lock:
            self.source = src
            self.uart = {"state": "starting", **src.describe()}
        src.start()
        if self.mode == "live" and self.s.esp_port:
            esp = SerialSource(self.on_esp_line, self.on_esp_state, self.s.esp_port, self.s.esp_baud,
                               self.s.reconnect_s, opener=self.s.esp_opener, esp_reset=True, max_line=1 << 20)
            with self.lock:
                self.esp_source = esp
                self.esp = {"state": "starting", **esp.describe()}
            esp.start()

    def set_mode(self, mode: str, port: str | None = None, replay: str | None = None,
                 baud: int | None = None, clock_mhz: float | None = None,
                 esp_port: str | None = None, esp_baud: int | None = None) -> dict:
        """Switch DEMO ↔ LIVE. History and the 5/7 window are cleared so demo and live data never mix."""
        if mode not in ("demo", "live"):
            raise ValueError("mode must be 'demo' or 'live'")
        if mode == "live" and not (port or self.s.port):
            raise ValueError("LIVE mode needs a COM port")
        if baud is not None and int(baud) not in FPGA_BAUDS:
            raise ValueError(f"unsupported baud rate: {baud}")
        if esp_baud is not None and int(esp_baud) not in ESP_BAUDS:
            raise ValueError(f"unsupported ESP32 baud rate: {esp_baud}")
        if esp_port and esp_port == (port or self.s.port):
            raise ValueError("ESP32 port must differ from the FPGA port")
        if replay is not None and not Path(replay).is_file():
            raise ValueError(f"replay file not found: {replay}")
        self.stop()
        with self.lock:
            if port:
                self.s.port = port
            if baud:
                self.s.baud = int(baud)
            if clock_mhz is not None:                # 0 clears the setting, None keeps it
                self.s.clock_mhz = clock_mhz or None
            if esp_port is not None:                 # "" disables the ESP32 port, None keeps it
                self.s.esp_port = esp_port or None
            if esp_baud:
                self.s.esp_baud = int(esp_baud)
            if mode == "demo":
                self.s.replay = replay
            self.mode = mode
            self._reset_session()
        self._start_source()
        self._emit({"type": "reset", "mode": self.mode, "status": self.status()})
        return self.status()

    def _reset_session(self) -> None:
        self.esp_parser = EspParser()
        self.esp_frame = self.esp_frame_at = self.esp_flog = None
        self.flags.clear()
        self.history.clear()
        self.events.reset()
        self.latest = None
        self.sd = None
        self.bad_lines.clear()
        self.counters = {k: 0 for k in self.counters}
        self.last_line_at = self.last_record_at = None
        self.session_started = time.time()
        self._lost = False

    # ------------------------------------------------------------------ callbacks from source threads
    def on_state(self, st: dict) -> None:
        with self.lock:
            state = st.get("state")
            if state in ("disconnected", "reconnecting"):
                self._lost = True
            elif state == "open" and self._lost:
                self.counters["reconnects"] += 1
                self._lost = False
                self.flags.clear()                   # results were lost during the gap: start a new window
                ev = self.events.interrupt(time.time())
                if ev:
                    self._emit({"type": "event", "data": dict(ev)})
            self.uart.update(st)
            self.uart["changed_at"] = time.time()
        self._emit({"type": "status", "data": self.status()})

    def on_line(self, line: str, ts: float) -> None:
        ev = None
        with self.lock:
            self.last_line_at = ts
            try:
                res = parse_line(line, self.p, ts)
            except ParseError as e:
                self.counters["lines_bad"] += 1
                self.bad_lines.append({"timestamp": ts, "error": str(e), "raw_line": line.strip("\r\n")[:300]})
                return
            self.counters["lines_ok"] += 1
            if isinstance(res, SdLine):
                self.counters["sd"] += 1
                self.sd = res.to_dict()
                self.flags.clear()                   # SD is sent after an FPGA reset: start a new window
                ev = self.events.interrupt(ts)
                if ev:
                    self._emit({"type": "event", "data": dict(ev)})
                msg = {"type": "sd", "data": self.sd}
            else:
                rec = self._finish_record(res)
                msg = {"type": "record", "data": rec}
                ev = self.events.push(rec)
                self.recorder.on_record(rec, self.events.current, str(self.session_started))
        self._emit(msg)
        if isinstance(res, dict) and ev:
            self._emit({"type": "event", "data": dict(ev)})

    def _finish_record(self, rec: dict) -> dict:
        self.flags.append(rec["flag"])
        rec["votes"] = sum(self.flags)               # shown as "x/7" only, decides nothing
        rec["window_size"] = len(self.flags)
        rec["alarm"] = rec["fpga_alarm"]             # the alarm is L from the FPGA, unchanged
        clock, src = (self.sd["clock_mhz"], "SD line") if self.sd else (self.s.clock_mhz, "setting") if self.s.clock_mhz else (None, None)
        rec["clock_mhz"] = clock
        rec["clock_mhz_source"] = src
        rec["cycles_ms"] = rec["cycles"] / (clock * 1e3) if clock else None
        rec["latency_ms"] = rec["latency_cycles"] / (clock * 1e3) if clock else None
        rec["mode"] = self.mode
        rec["demo"] = self.mode != "live"
        rec["data_source"] = self.source.kind if self.source else None
        if not self.s.keep_zv:
            rec["zv_present"] = rec.pop("zv") is not None
        else:
            rec["zv_present"] = rec["zv"] is not None
        self.counters["hs"] += 1
        self.history.append(rec)
        self.latest = rec
        self.last_record_at = rec["timestamp"]
        return rec

    def _emit(self, msg: dict) -> None:
        if self.loop is not None and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(self.hub.publish, msg)
            except RuntimeError:
                pass

    # ------------------------------------------------------------------ ESP32 preview port
    def on_esp_state(self, st: dict) -> None:
        with self.lock:
            if st.get("state") == "open":
                self.esp_parser.reset()              # the chip restarts on open: drop a half-received block
            self.esp.update(st)
            self.esp["changed_at"] = time.time()
        self._emit({"type": "status", "data": self.status()})

    def on_esp_line(self, line: str, ts: float) -> None:
        with self.lock:
            out = self.esp_parser.feed(line, ts)
            msgs = []
            for kind, d in out:
                if kind == "frame":
                    self.esp_frame, self.esp_frame_at = d, ts
                    msgs.append({"type": "frame", "data": d})
                    if self.mode == "live":
                        self.recorder.add_frame(d)
                elif kind == "flog":
                    self.esp_flog = d
        for m in msgs:
            self._emit(m)

    def esp_status(self) -> dict:
        now = time.time()
        with self.lock:
            age = None if self.esp_frame_at is None else now - self.esp_frame_at
            return {
                "configured": bool(self.s.esp_port) and self.mode == "live",
                **{k: v for k, v in self.esp.items()},
                "receiving_frames": self.esp.get("state") == "open" and age is not None and age <= LIVE_STALE_S,
                "seconds_since_frame": age,
                "counters": dict(self.esp_parser.counters),
                "last_frame": None if not self.esp_frame else {k: v for k, v in self.esp_frame.items() if k != "data_b64"},
                "last_flog": self.esp_flog,
                "log": list(self.esp_parser.log)[-5:],
            }

    def poll(self) -> None:
        with self.lock:
            self.recorder.poll(time.time())

    def set_record_cfg(self, **kw) -> dict:
        with self.lock:
            return self.recorder.set_cfg(**kw)

    def get_frame(self) -> dict | None:
        with self.lock:
            return self.esp_frame

    # ------------------------------------------------------------------ queries
    def status(self) -> dict:
        now = time.time()
        with self.lock:
            age = None if self.last_record_at is None else now - self.last_record_at
            receiving = self.uart.get("state") == "open" and age is not None and age <= LIVE_STALE_S
            return {
                "version": VERSION,
                "mode": self.mode,
                "demo": self.mode != "live",
                "data_source": dict(self.uart),
                "receiving": receiving,
                "server_time": now,
                "last_line_at": self.last_line_at,
                "last_record_at": self.last_record_at,
                "seconds_since_last_record": age,
                "counters": dict(self.counters),
                "last_bad_lines": list(self.bad_lines)[-5:],
                "sd": self.sd,
                "clients": len(self.hub.clients),
                "filter": {"window": WINDOW, "min_votes": MIN_VOTES, "current_window_size": len(self.flags)},
                "model": {"thr_q": self.p.thr_q, "thr": self.p.thr, "rho_q": self.p.rho_q,
                          "acc_frac": self.p.acc_frac, "fq_valid_below": self.p.undetected_wrap_from,
                          "fq_min": None if self.p.f_min_q is None else self.p.f_min_q / self.p.scale,
                          "source": self.p.source},
                "session_started": self.session_started,
                "esp": self.esp_status(),
                "recorder": self.recorder.status(),
            }

    def get_events(self, limit: int = 500) -> list[dict]:
        with self.lock:
            return self.events.list(limit)

    def config(self) -> dict:
        with self.lock:
            return {"mode": self.mode, "port": self.s.port, "baud": self.s.baud, "replay": self.s.replay,
                    "esp_port": self.s.esp_port, "esp_baud": self.s.esp_baud,
                    "replay_rate": self.s.replay_rate, "clock_mhz": self.s.clock_mhz,
                    "reconnect_s": self.s.reconnect_s, "history_max": self.history.maxlen,
                    "filter": {"window": WINDOW, "min_votes": MIN_VOTES}}

    def get_history(self, limit: int = 300) -> list[dict]:
        with self.lock:
            return list(self.history)[-limit:]
