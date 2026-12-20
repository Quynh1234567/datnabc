"""ESP32 preview port: block parser (PJ / PC / PV), interleaved log lines, damaged JPEG, serial reset, service."""
import base64
import time

from fastapi.testclient import TestClient

from app.esp_preview import EspParser
from app.main import create_app
from app.service import Settings
from app.sources import SerialSource

from test_service import FakeOpener, FakePort, hs, wait_for

JPEG = b"\xff\xd8\xff\xe0" + bytes(range(200)) + b"\xff\xd9"      # only the start / end markers matter here


def block(tag, seq, w, h, payload, age=None, width=76):
    b = base64.b64encode(payload).decode()
    head = f"{tag} {seq} {w} {h}" + (f" {age}" if age is not None else "")
    return [head] + [b[i:i + width] for i in range(0, len(b), width)] + ["END"]


def feed_all(p, lines):
    out = []
    for ln in lines:
        out += p.feed(ln + "\r\n", 1.0)
    return out


def test_jpeg_block_with_age():
    p = EspParser()
    ev = feed_all(p, block("PJ", 110, 160, 120, JPEG, age=105))
    assert [e[0] for e in ev] == ["frame"]
    fr = ev[0][1]
    assert fr["kind"] == "jpeg" and fr["seq"] == 110 and (fr["w"], fr["h"]) == (160, 120)
    assert fr["age_ms"] == 105 and base64.b64decode(fr["data_b64"]) == JPEG
    assert p.counters["frames_ok"] == 1


def test_log_line_inside_block_does_not_break_image():
    p = EspParser()
    lines = block("PJ", 7, 160, 120, JPEG)
    lines.insert(2, "F seq=7 ts=123 dt=80 g=1500 s=2100 fl=0 d=ok")
    lines.insert(3, "#INFO gui=105 toi=0 loi_spi=0 sua_vts=0")
    ev = feed_all(p, lines)
    assert [e[0] for e in ev] == ["flog", "text", "frame"]
    assert ev[0][1]["seq"] == 7 and ev[0][1]["spi_us"] == 2100
    assert base64.b64decode(ev[2][1]["data_b64"]) == JPEG


def test_truncated_jpeg_dropped():
    p = EspParser()
    ev = feed_all(p, block("PJ", 1, 160, 120, JPEG[:-2]))       # end marker lost on the UART
    assert ev == [] and p.counters["frames_bad"] == 1 and p.counters["frames_ok"] == 0


def test_yuv420_and_gray_size_checks():
    p = EspParser()
    w, h = 160, 120
    ok = feed_all(p, block("PC", 2, w, h, bytes(w * h * 3 // 2)))
    assert ok and ok[0][1]["kind"] == "yuv420" and ok[0][1]["bytes"] == w * h * 3 // 2
    short = feed_all(p, block("PC", 3, w, h, bytes(w * h)))
    assert short == []
    g = feed_all(p, block("PV", 4, 80, 60, bytes(80 * 60 + 5)))
    assert g[0][1]["kind"] == "gray" and g[0][1]["bytes"] == 80 * 60


def test_bad_base64_and_new_header_without_end():
    p = EspParser()
    feed_all(p, ["PJ 1 160 120", "!!!notbase64!!!"])               # not base64 → treated as text, block stays open
    ev = feed_all(p, block("PJ", 2, 160, 120, JPEG))               # new header replaces the unfinished block
    assert [e[0] for e in ev] == ["frame"] and ev[0][1]["seq"] == 2
    assert p.counters["frames_bad"] == 1


def test_header_must_be_numeric():
    p = EspParser()
    assert feed_all(p, ["PJ x 160 120"])[0][0] == "text"


class ResetPort(FakePort):
    def __init__(self, script):
        super().__init__(script)
        self.rts_log = []

    def __setattr__(self, k, v):
        if k == "rts":
            self.__dict__.setdefault("rts_log", []).append(v)
        object.__setattr__(self, k, v)


def test_esp_source_pulses_rts_to_restart_chip():
    port = ResetPort([])
    src = SerialSource(lambda *a: None, lambda s: None, "COM5", 2000000, opener=lambda p, b: port, esp_reset=True)
    ser = src._open()
    assert ser is port and port.rts_log == [True, False]


def test_live_with_esp_port():
    fpga = FakePort([hs(i, 0.3, 0) for i in range(1, 4)])
    esp_lines = block("PJ", 9, 160, 120, JPEG, age=100) + ["F seq=9 ts=1 dt=80 g=1 s=2 fl=0 d=ok"]
    esp = ResetPort([(ln + "\r\n").encode() for ln in esp_lines])
    s = Settings(mode="live", port="COM9", esp_port="COM5", reconnect_s=0.05,
                 serial_opener=FakeOpener([fpga]), esp_opener=FakeOpener([esp]))
    app = create_app(s, frontend_dir=None, status_interval=0.05)
    with TestClient(app) as c:
        assert wait_for(lambda: c.get("/api/frame").json()["frame"] is not None)
        fr = c.get("/api/frame").json()["frame"]
        assert fr["seq"] == 9 and fr["kind"] == "jpeg"
        st = c.get("/api/status").json()["esp"]
        assert st["configured"] and st["port"] == "COM5" and st["baud"] == 2000000
        assert st["receiving_frames"] is True and st["counters"]["frames_ok"] == 1
        assert st["last_flog"]["seq"] == 9 and "data_b64" not in (st["last_frame"] or {})
        assert esp.rts_log[:2] == [True, False]
        # same port for both → refused; switching to demo stops the ESP port
        assert c.post("/api/mode", json={"mode": "live", "port": "COM5", "esp_port": "COM5"}).status_code == 400
        assert c.post("/api/mode", json={"mode": "live", "esp_baud": 123}).status_code == 400
        assert c.post("/api/mode", json={"mode": "demo"}).status_code == 200
        assert wait_for(lambda: c.get("/api/status").json()["esp"]["configured"] is False)
        assert c.get("/api/frame").json()["frame"] is None
        assert esp.closed


def test_websocket_sends_frames():
    fpga = FakePort([hs(1, 0.3, 0)])
    esp = ResetPort([(ln + "\r\n").encode() for ln in block("PJ", 3, 160, 120, JPEG)])
    s = Settings(mode="live", port="COM9", esp_port="COM5", reconnect_s=0.05,
                 serial_opener=FakeOpener([fpga]), esp_opener=FakeOpener([esp]))
    app = create_app(s, frontend_dir=None, status_interval=0.05)
    with TestClient(app) as c, c.websocket_connect("/ws") as w:
        w.receive_json()
        t0 = time.time()
        got = None
        while time.time() - t0 < 5 and got is None:
            m = w.receive_json()
            if m["type"] == "frame":
                got = m["data"]
        assert got and got["seq"] == 3 and base64.b64decode(got["data_b64"]) == JPEG
