"""Line sources. Every source only produces raw text lines; all of them go through the same parser.

  SerialSource  LIVE: reads the FPGA COM port (115200 8N1), reconnects after errors.
  DemoSource    DEMO: synthetic HS lines (scores are simulated; C/T/S/Z are set to 0 so no
                timing or saturation value can be mistaken for a measurement).
  ReplaySource  DEMO: replays fpga_results.csv written by 27_demo_monitor.py, or a text log of raw
                UART lines. The data may be real, but it is a replay, not the live board.
"""
from __future__ import annotations

import csv
import random
import threading
import time
from pathlib import Path
from typing import Callable

from .filter57 import FiveOfSeven

LineCb = Callable[[str, float], None]
StateCb = Callable[[dict], None]

MAX_LINE = 4096


class Source:
    kind = "base"
    mode = "demo"

    def __init__(self, on_line: LineCb, on_state: StateCb):
        self.on_line = on_line
        self.on_state = on_state
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_safe, name=f"src-{self.kind}", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        self._close()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout)

    def _close(self) -> None:
        pass

    def _run_safe(self) -> None:
        try:
            self.run()
        except Exception as e:  # noqa: BLE001 – a source must never kill the server
            self.on_state({"state": "error", "last_error": f"{type(e).__name__}: {e}"})

    def run(self) -> None:  # pragma: no cover – abstract
        raise NotImplementedError

    def describe(self) -> dict:
        return {"kind": self.kind}


class SerialSource(Source):
    kind = "serial"
    mode = "live"

    def __init__(self, on_line: LineCb, on_state: StateCb, port: str, baud: int = 115200,
                 reconnect_s: float = 2.0, opener: Callable | None = None, esp_reset: bool = False,
                 max_line: int = MAX_LINE):
        super().__init__(on_line, on_state)
        self.port, self.baud, self.reconnect_s = port, baud, reconnect_s
        self._opener = opener
        self.esp_reset = esp_reset          # ESP32 board (CH343, auto-program circuit): see _open()
        self.max_line = max_line
        self._ser = None
        self._lock = threading.Lock()

    def describe(self) -> dict:
        return {"kind": self.kind, "port": self.port, "baud": self.baud, "format": "8N1",
                "esp_reset": self.esp_reset}

    def _open(self):
        """Open the port the same way 27_demo_monitor.py does.
        FPGA (BL616 bridge): keep pyserial's default DTR = on, otherwise the bridge sends nothing.
        ESP32 (CH343 with auto-program circuit): release DTR/RTS before opening so the chip is not held in
        download mode, then pulse RTS (EN) once to restart it in run mode; the camera needs ~3 s to start."""
        if self._opener is not None:
            ser = self._opener(self.port, self.baud)
        else:
            import serial  # pyserial
            ser = serial.Serial()
            ser.port, ser.baudrate, ser.timeout = self.port, self.baud, 0.05
            ser.bytesize, ser.parity, ser.stopbits = 8, "N", 1
            if self.esp_reset:
                ser.dtr = False
                ser.rts = False
            ser.open()      # (pyserial applies the DTR/RTS levels set above when the port opens)
            try:
                ser.set_buffer_size(rx_size=1 << 20)     # Windows: 1 MB receive buffer
            except Exception:  # noqa: BLE001
                pass
        if self.esp_reset:
            try:
                ser.rts = True
                time.sleep(0.15)
                ser.rts = False
            except Exception:  # noqa: BLE001 – a driver without modem-control lines: read anyway
                pass
        return ser

    def _close(self) -> None:
        with self._lock:
            ser, self._ser = self._ser, None
        if ser is not None:
            try:
                ser.close()
            except Exception:  # noqa: BLE001
                pass

    def run(self) -> None:
        attempts = 0
        while not self._stop.is_set():
            self.on_state({"state": "opening", "port": self.port})
            try:
                ser = self._open()
            except Exception as e:  # noqa: BLE001
                attempts += 1
                self.on_state({"state": "disconnected", "last_error": f"open {self.port}: {e}", "attempts": attempts})
                self._stop.wait(self.reconnect_s)
                continue
            with self._lock:
                self._ser = ser
            attempts = 0
            self.on_state({"state": "open", "opened_at": time.time(), "last_error": None})
            buf = bytearray()
            try:
                while not self._stop.is_set():
                    n = getattr(ser, "in_waiting", 0) or 1
                    chunk = ser.read(n)
                    if not chunk:
                        continue
                    buf += chunk
                    while True:
                        i = buf.find(b"\n")
                        if i < 0:
                            break
                        raw = bytes(buf[:i + 1])
                        del buf[:i + 1]
                        self.on_line(raw.decode("ascii", "replace"), time.time())
                    if len(buf) > self.max_line:     # no line end for a long time: drop the garbage
                        self.on_line(buf[:200].decode("ascii", "replace") + "…(overflow)", time.time())
                        buf.clear()
            except Exception as e:  # noqa: BLE001 – unplugged cable, port closed by another program …
                if self._stop.is_set():
                    break
                self.on_state({"state": "disconnected", "last_error": f"read {self.port}: {e}"})
            finally:
                self._close()
            if not self._stop.is_set():
                self.on_state({"state": "reconnecting"})
                self._stop.wait(self.reconnect_s)
        self.on_state({"state": "closed"})


def add_fpga_l(line: str, sim: FiveOfSeven) -> str:
    """DEMO/replay only: these sources stand in for the FPGA, so they add the L field alarm57.v would send.
    A line that already has L (a log from the new bitstream) is passed through unchanged."""
    if not line.startswith("HS ") or " L=" in line:
        return line
    a = line.find(" A=")
    l = sim.push(int(line[a + 3], 16))["alarm"] if a >= 0 and line[a + 3] in "01" else 0
    body, nl = (line[:-2], "\r\n") if line.endswith("\r\n") else (line, "")
    zv = body.find(" ZV=")
    return (body + f" L={l}" if zv < 0 else body[:zv] + f" L={l}" + body[zv:]) + nl


class DemoSource(Source):
    """Synthetic scores at 12.5 pairs/s. A is set with the FPGA rule (F < THR_Q) so the filter has
    something to work on; nothing here is a measurement."""
    kind = "synthetic"

    def __init__(self, on_line: LineCb, on_state: StateCb, thr_q: int, scale: int = 1 << 30,
                 rate_hz: float = 12.5, seed: int | None = None):
        super().__init__(on_line, on_state)
        self.thr_q, self.scale, self.period = thr_q, scale, 1.0 / rate_hz
        self.rng = random.Random(seed)

    def describe(self) -> dict:
        return {"kind": self.kind, "rate_hz": round(1 / self.period, 3)}

    def lines(self):
        """Infinite generator of demo HS lines (also used by the tests)."""
        rng, sim = self.rng, FiveOfSeven()
        mode, left, base, noise, n, seq = "normal", 120 + rng.random() * 120, 0.9, 0.0, 0, 0
        while True:
            left -= 1
            if left <= 0:
                mode, left = ("anomaly", 40 + rng.random() * 40) if mode == "normal" else ("normal", 220 + rng.random() * 200)
            target = -1.6 if mode == "anomaly" else 0.75
            base += (target - base) * (0.18 if mode == "anomaly" else 0.08)
            noise = noise * 0.7 + (rng.random() - 0.5) * 0.45
            spike = -(1.0 + rng.random() * 0.6) if mode == "normal" and rng.random() < 0.012 else 0.0
            f = base + noise + spike
            f = max(-1.0, min(1.9, f))              # stay inside the range a 32-bit F can carry
            fq = int(round(f * self.scale))
            a = 1 if fq < self.thr_q else 0
            n += 1
            seq = (seq + 2) & 0xFF
            yield (f"HS N={n & 0xFFFF:04X} Q={seq:02X} C=00000000 T=00000000 F={fq & 0xFFFFFFFF:08X} "
                   f"A={a} S=00000000 Z=0000 D=00 R={(n + 1) & 0xFFFF:04X} L={sim.push(a)['alarm']}\r\n")

    def run(self) -> None:
        self.on_state({"state": "open", "opened_at": time.time(), "last_error": None})
        nxt = time.monotonic()
        for line in self.lines():
            if self._stop.is_set():
                break
            self.on_line(line, time.time())
            nxt += self.period
            self._stop.wait(max(0.0, nxt - time.monotonic()))
        self.on_state({"state": "closed"})


class ReplaySource(Source):
    """Replay a 27_demo_monitor.py CSV (pc_time,N,seq,C,T,f_q,A,S,Z,D,R,…) or a raw UART text log."""
    kind = "replay"

    def __init__(self, on_line: LineCb, on_state: StateCb, path: str | Path, rate_hz: float | None = None,
                 loop: bool = True):
        super().__init__(on_line, on_state)
        self.path, self.rate_hz, self.loop = Path(path), rate_hz, loop

    def describe(self) -> dict:
        return {"kind": self.kind, "file": self.path.name, "rate_hz": self.rate_hz, "loop": self.loop}

    def load(self) -> list[tuple[float | None, str]]:
        if self.path.suffix.lower() == ".csv":
            out = []
            with self.path.open(newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    f_q = int(row["f_q"])
                    out.append((float(row["pc_time"]) if row.get("pc_time") else None,
                                f"HS N={int(row['N']):04X} Q={int(row['seq']):02X} C={int(row['C']):08X} "
                                f"T={int(row['T']):08X} F={f_q & 0xFFFFFFFF:08X} A={int(row['A']):X} "
                                f"S={int(row['S']):08X} Z={int(row['Z']):04X} D={int(row['D']):02X} R={int(row['R']):04X}"
                                + (f" L={int(row['L']):X}" if row.get("L") not in (None, "") else "")))
            return out
        return [(None, ln) for ln in self.path.read_text(encoding="ascii", errors="replace").splitlines() if ln.strip()]

    def run(self) -> None:
        rows = self.load()
        if not rows:
            self.on_state({"state": "error", "last_error": f"{self.path.name}: no lines"})
            return
        self.on_state({"state": "open", "opened_at": time.time(), "last_error": None})
        default_dt = 1.0 / (self.rate_hz or 12.5)
        while not self._stop.is_set():
            prev_t, sim = None, FiveOfSeven()
            for t, line in rows:
                if self._stop.is_set():
                    break
                self.on_line(add_fpga_l(line, sim), time.time())
                dt = default_dt
                if self.rate_hz is None and t is not None and prev_t is not None:
                    dt = min(max(t - prev_t, 0.0), 2.0)
                prev_t = t
                self._stop.wait(dt)
            if not self.loop:
                break
        self.on_state({"state": "closed"})

