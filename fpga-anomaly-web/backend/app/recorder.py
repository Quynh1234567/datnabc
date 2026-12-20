"""Automatic video recording of alarm events (camera preview from the ESP32-S3).

How it works
  * The last `pre_s` seconds of preview frames are always kept in memory.
  * When the FPGA 5/7 alarm (field L) turns on, a clip starts with those buffered frames, then keeps every new frame.
  * When the alarm ends the clip goes on for `post_s` seconds; an alarm inside that time continues the same clip.
  * A clip is cut at `max_s` seconds. Oldest clips are deleted when the folder exceeds `max_total_mb`.
  * Clips are Motion-JPEG AVI files (the JPEG frames from the ESP32 are stored as they are, no re-encoding),
    playable in Windows Media Player / VLC, plus meta.json with the time of every frame and the FPGA results
    (f_q, flag A, 5/7 alarm) received during the clip.
Only JPEG previews (PJ blocks, current firmware) can be stored without an image library; other preview kinds
are counted as skipped.
"""
from __future__ import annotations

import base64
import json
import shutil
import struct
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

DEFAULTS = {"enabled": True, "pre_s": 5.0, "post_s": 5.0, "max_s": 120.0, "max_total_mb": 500.0}


class MjpegAviWriter:
    """Minimal AVI (RIFF) writer for one Motion-JPEG video stream with an idx1 index."""

    def __init__(self, path: Path, width: int, height: int, fps: float = 12.5):
        self.path, self.w, self.h, self.fps = path, width, height, fps
        self.f = open(path, "wb+")
        self.index: list[tuple[int, int]] = []        # (offset from 'movi' fourcc, size)
        self.offsets: list[int] = []                   # absolute file offset of each JPEG (for serving frames)
        self.max_size = 0
        self._write_headers()

    def _write_headers(self) -> None:
        f = self.f
        f.write(b"RIFF\0\0\0\0AVI ")
        f.write(b"LIST" + struct.pack("<I", 4 + 8 + 56 + 8 + 4 + 8 + 56 + 8 + 40) + b"hdrl")
        self._avih_pos = f.tell()
        f.write(b"avih" + struct.pack("<I", 56) + bytes(56))
        f.write(b"LIST" + struct.pack("<I", 4 + 8 + 56 + 8 + 40) + b"strl")
        self._strh_pos = f.tell()
        f.write(b"strh" + struct.pack("<I", 56) + bytes(56))
        f.write(b"strf" + struct.pack("<I", 40) +
                struct.pack("<IiiHH4sIiiII", 40, self.w, self.h, 1, 24, b"MJPG", self.w * self.h * 3, 0, 0, 0, 0))
        self._movi_pos = f.tell()
        f.write(b"LIST\0\0\0\0movi")
        self._patch_headers()

    def _patch_headers(self) -> None:
        f, n = self.f, len(self.index)
        fps = self.fps if self.fps > 0 else 12.5
        usec = int(round(1e6 / fps))
        here = f.tell()
        f.seek(self._avih_pos + 8)
        f.write(struct.pack("<IIIIIIIIII4I", usec, int(self.max_size * fps), 0, 0x10, n, 0, 1, self.max_size,
                            self.w, self.h, 0, 0, 0, 0))
        f.seek(self._strh_pos + 8)
        f.write(b"vids" + b"MJPG" + struct.pack("<IHHIIIIIIIIhhhh", 0, 0, 0, 0, 1000, int(round(fps * 1000)), 0, n,
                                                    self.max_size, 0xFFFFFFFF, 0, 0, 0, self.w, self.h))
        f.seek(here)

    def add(self, jpeg: bytes) -> None:
        f = self.f
        pos = f.tell()
        f.write(b"00dc" + struct.pack("<I", len(jpeg)))
        self.offsets.append(pos + 8)
        f.write(jpeg)
        if len(jpeg) & 1:
            f.write(b"\0")
        self.index.append((pos - (self._movi_pos + 8), len(jpeg)))
        self.max_size = max(self.max_size, len(jpeg))

    def close(self, fps: float | None = None) -> int:
        f = self.f
        if fps:
            self.fps = fps
        movi_end = f.tell()
        f.write(b"idx1" + struct.pack("<I", 16 * len(self.index)))
        for off, size in self.index:
            f.write(b"00dc" + struct.pack("<III", 0x10, off, size))
        end = f.tell()
        f.seek(4)
        f.write(struct.pack("<I", end - 8))
        f.seek(self._movi_pos + 4)
        f.write(struct.pack("<I", movi_end - (self._movi_pos + 8)))
        f.seek(end)
        self._patch_headers()
        f.close()
        return end


class Recorder:
    def __init__(self, folder: str | Path, get_records: Callable[[float, float], list[dict]],
                 on_change: Callable[[dict], None] | None = None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.get_records = get_records
        self.on_change = on_change or (lambda info: None)
        self.lock = threading.RLock()
        self.cfg = dict(DEFAULTS)
        self._load_cfg()
        self.buf: deque[tuple[float, int, bytes, int, int]] = deque()   # (t, seq, jpeg, w, h)
        self.cur: dict[str, Any] | None = None
        self.counters = {"clips": 0, "skipped_not_jpeg": 0, "errors": 0}
        self.last_error: str | None = None
        self.session = ""
        self.pending: tuple[float, dict | None] | None = None   # alarm started before any camera frame

    # ------------------------------------------------------------------ settings
    def _cfg_path(self) -> Path:
        return self.folder / "settings.json"

    def _load_cfg(self) -> None:
        try:
            self.cfg.update({k: v for k, v in json.loads(self._cfg_path().read_text(encoding="utf-8")).items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass

    def set_cfg(self, **kw) -> dict:
        with self.lock:
            for k, v in kw.items():
                if k not in DEFAULTS or v is None:
                    continue
                if k == "enabled":
                    self.cfg[k] = bool(v)
                    continue
                v = float(v)
                lim = {"pre_s": (0, 30), "post_s": (0, 60), "max_s": (5, 600), "max_total_mb": (20, 100000)}[k]
                if not lim[0] <= v <= lim[1]:
                    raise ValueError(f"{k} must be between {lim[0]} and {lim[1]}")
                self.cfg[k] = v
            self._cfg_path().write_text(json.dumps(self.cfg, indent=2), encoding="utf-8")
            if not self.cfg["enabled"] and self.cur:
                self._close("recording disabled")
            return dict(self.cfg)

    # ------------------------------------------------------------------ input
    def add_frame(self, fr: dict) -> None:
        """A preview frame from the ESP32 parser (see esp_preview.py)."""
        if fr.get("kind") != "jpeg":
            self.counters["skipped_not_jpeg"] += 1
            return
        jpeg = base64.b64decode(fr["data_b64"])
        t = fr["timestamp"]
        with self.lock:
            self.buf.append((t, fr["seq"], jpeg, fr["w"], fr["h"]))
            while self.buf and self.buf[0][0] < t - self.cfg["pre_s"]:
                self.buf.popleft()
            if self.pending and self.cur is None and self.cfg["enabled"]:
                pt, pev = self.pending
                self.pending = None
                self._open(pt, pev)
            c = self.cur
            if c:
                if (c["w"], c["h"]) != (fr["w"], fr["h"]):
                    self._close("frame size changed")
                else:
                    self._write(t, fr["seq"], jpeg)
                    self._check_end(t)

    def on_record(self, rec: dict, event: dict | None, session: str) -> None:
        """Every FPGA result after the 5/7 filter. Starts / extends / ends clips."""
        t = rec["timestamp"]
        with self.lock:
            self.session = session
            c = self.cur
            if rec["alarm"] == 1:
                if c is None and self.cfg["enabled"] and rec.get("mode") == "live":
                    if self.buf:
                        self._open(t, event)
                    elif self.pending is None:
                        self.pending = (t, event)            # start with the first camera frame that arrives
                elif c is not None:
                    c["post_until"] = None
                    if event and event.get("id") not in c["event_ids"]:
                        c["event_ids"].append(event.get("id"))
            elif c is not None and c["post_until"] is None:
                c["post_until"] = t + self.cfg["post_s"]
            if rec["alarm"] != 1:
                self.pending = None
            self._check_end(t)

    def poll(self, now: float) -> None:
        """Called about once a second: close a clip whose end time passed although no new data arrived
        (FPGA results stopped during the post time, or the camera stopped)."""
        with self.lock:
            c = self.cur
            if not c:
                return
            if c["post_until"] is not None and now >= c["post_until"]:
                self._close("alarm ended")
            elif c["times"] and now - c["times"][-1] > max(5.0, self.cfg["post_s"] + 2.0):
                self._close("camera stopped")

    def stop(self, reason: str = "stream stopped") -> None:
        with self.lock:
            self.pending = None
            if self.cur:
                self._close(reason)
            self.buf.clear()

    # ------------------------------------------------------------------ clip life
    def _open(self, t: float, event: dict | None) -> None:
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(t))
        cid = f"{stamp}_e{(event or {}).get('id', 0)}"
        d = self.folder / cid
        n = 1
        while d.exists():
            n += 1
            d = self.folder / f"{cid}_{n}"
        d.mkdir(parents=True)
        w, h = self.buf[-1][3], self.buf[-1][4]
        try:
            wr = MjpegAviWriter(d / "clip.avi", w, h)
        except OSError as e:
            self.counters["errors"] += 1
            self.last_error = f"cannot create clip: {e}"
            return
        self.cur = {"id": d.name, "dir": d, "writer": wr, "w": w, "h": h, "alarm_ts": t, "post_until": None,
                    "event_ids": [(event or {}).get("id")], "times": [], "seqs": [], "sizes": [], "thumb": None}
        for ft, seq, jpeg, fw, fh in list(self.buf):
            if (fw, fh) == (w, h):
                self._write(ft, seq, jpeg)
        self.on_change(self.status())

    def _write(self, t: float, seq: int, jpeg: bytes) -> None:
        c = self.cur
        if c["times"] and t <= c["times"][-1]:
            return
        c["writer"].add(jpeg)
        c["times"].append(t)
        c["seqs"].append(seq)
        c["sizes"].append(len(jpeg))
        if c["thumb"] is None and t >= c["alarm_ts"]:
            c["thumb"] = len(c["times"]) - 1

    def _check_end(self, t: float) -> None:
        c = self.cur
        if not c:
            return
        if c["post_until"] is not None and t >= c["post_until"]:
            self._close("alarm ended")
        elif c["times"] and t - c["times"][0] >= self.cfg["max_s"]:
            self._close("maximum length reached")

    def _close(self, reason: str) -> None:
        c, self.cur = self.cur, None
        if not c:
            return
        times = c["times"]
        try:
            dur = (times[-1] - times[0]) if len(times) > 1 else 0.0
            fps = (len(times) - 1) / dur if dur > 0 else 12.5
            size = c["writer"].close(fps)
            if not times:
                shutil.rmtree(c["dir"], ignore_errors=True)
                return
            recs = [{"t": r["timestamp"], "n": r["n"], "fq": r.get("fq"), "flag": r["flag"], "alarm": r["alarm"],
                     "votes": r["votes"]} for r in self.get_records(times[0], times[-1])]
            meta = {"id": c["id"], "session": self.session, "event_ids": c["event_ids"], "created": time.time(),
                    "start_ts": times[0], "end_ts": times[-1], "alarm_ts": c["alarm_ts"], "duration_s": dur,
                    "frames": len(times), "fps": fps, "width": c["w"], "height": c["h"], "format": "AVI Motion-JPEG",
                    "bytes": size, "closed_by": reason, "pre_s": self.cfg["pre_s"], "post_s": self.cfg["post_s"],
                    "thumb_index": c["thumb"] if c["thumb"] is not None else 0,
                    "frame_times": times, "frame_seqs": c["seqs"], "frame_offsets": c["writer"].offsets,
                    "frame_sizes": c["sizes"], "records": recs}
            (c["dir"] / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
            self.counters["clips"] += 1
            self._prune()
        except OSError as e:
            self.counters["errors"] += 1
            self.last_error = f"cannot finish clip {c['id']}: {e}"
        self.on_change(self.status())

    def _prune(self) -> None:
        clips = sorted(self.list_clips(full=False), key=lambda m: m["created"])
        total = sum(m["bytes"] for m in clips)
        limit = self.cfg["max_total_mb"] * 1e6
        while clips and total > limit and len(clips) > 1:
            old = clips.pop(0)
            total -= old["bytes"]
            shutil.rmtree(self.folder / old["id"], ignore_errors=True)

    # ------------------------------------------------------------------ queries
    def status(self) -> dict:
        with self.lock:
            c = self.cur
            return {"settings": dict(self.cfg), "folder": str(self.folder.resolve()), "recording": c is not None,
                    "current": None if not c else {"id": c["id"], "frames": len(c["times"]),
                                                   "seconds": (c["times"][-1] - c["times"][0]) if len(c["times"]) > 1 else 0.0,
                                                   "ending": c["post_until"] is not None},
                    "buffered_frames": len(self.buf), "counters": dict(self.counters), "last_error": self.last_error}

    def list_clips(self, full: bool = False) -> list[dict]:
        out = []
        for d in self.folder.iterdir() if self.folder.exists() else []:
            mp = d / "meta.json"
            if not d.is_dir() or not mp.exists():
                continue
            try:
                m = json.loads(mp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not full:
                for k in ("frame_times", "frame_seqs", "frame_offsets", "frame_sizes", "records"):
                    m.pop(k, None)
            out.append(m)
        return sorted(out, key=lambda m: m["created"], reverse=True)

    def clip_dir(self, cid: str) -> Path | None:
        if "/" in cid or "\\" in cid or cid.startswith("."):
            return None
        d = self.folder / cid
        return d if (d / "meta.json").exists() else None

    def meta(self, cid: str) -> dict | None:
        d = self.clip_dir(cid)
        return json.loads((d / "meta.json").read_text(encoding="utf-8")) if d else None

    def frame(self, cid: str, i: int) -> bytes | None:
        m = self.meta(cid)
        if not m or not 0 <= i < m["frames"]:
            return None
        with open(self.folder / cid / "clip.avi", "rb") as f:
            f.seek(m["frame_offsets"][i])
            return f.read(m["frame_sizes"][i])

    def delete(self, cid: str) -> bool:
        with self.lock:
            if self.cur and self.cur["id"] == cid:
                return False
            d = self.clip_dir(cid)
            if not d:
                return False
            shutil.rmtree(d, ignore_errors=True)
            return True

    def usage_bytes(self) -> int:
        return sum(m["bytes"] for m in self.list_clips())
