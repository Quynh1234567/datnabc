"""Serial reconnect, DEMO/LIVE switching, REST and WebSocket – with a fake serial port (no hardware)."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.model_params import ModelParams
from app.service import Service, Settings
from app.filter57 import FiveOfSeven
from app.sources import DemoSource, ReplaySource, SerialSource, add_fpga_l

P = ModelParams()


def hx32(v):
    return f"{v & 0xFFFFFFFF:08X}"


def hs(n, f_real, a):
    return (f"HS N={n:04X} Q={(2 * n) & 0xFF:02X} C=002F903E T=002F91B8 F={hx32(int(f_real * 2 ** 30))} "
            f"A={a} S=00000000 Z=0000 D=00 R={n + 1:04X}\r\n").encode()


def with_l(script):
    """Act as the FPGA: add the L field alarm57.v sends (one 5/7 state for the whole script)."""
    sim = FiveOfSeven()
    return [add_fpga_l(x.decode(), sim).encode() if isinstance(x, bytes) else x for x in script]


class FakePort:
    """Plays a byte script. An Exception in the script is raised from read() (cable pulled).
    HS lines get the L field the FPGA would add (add_l=False sends them as written)."""

    def __init__(self, script, add_l=True):
        self.script = with_l(script) if add_l else list(script)
        self.closed = False
        self.in_waiting = 0

    def read(self, n):
        if self.closed:
            raise OSError("port closed")
        if not self.script:
            time.sleep(0.01)
            return b""
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.closed = True


class FakeOpener:
    """Each call returns the next item: a FakePort, or raises the Exception (port missing)."""

    def __init__(self, plan):
        self.plan = list(plan)
        self.calls = 0
        self.lock = threading.Lock()

    def __call__(self, port, baud):
        with self.lock:
            self.calls += 1
            item = self.plan.pop(0) if self.plan else OSError("no such port")
        if isinstance(item, Exception):
            raise item
        return item


def wait_for(cond, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------- serial source alone
def test_serial_reconnect_after_open_failure_and_cable_pull():
    lines, states = [], []
    port1 = FakePort([b"SD E=0000 W=0800 K=3F\r\n", hs(1, -0.95, 1)[:30], hs(1, -0.95, 1)[30:],
                      OSError("device disconnected")])
    port2 = FakePort([hs(2, 0.4, 0)])
    opener = FakeOpener([OSError("COM5 not found"), port1, port2])
    src = SerialSource(lambda l, t: lines.append(l), states.append, "COM5", reconnect_s=0.05, opener=opener)
    src.start()
    assert wait_for(lambda: len(lines) >= 3)
    src.stop()
    kinds = [s["state"] for s in states]
    assert "disconnected" in kinds and kinds.count("open") >= 2 and kinds[-1] == "closed"
    assert lines[0].startswith("SD ") and lines[1].startswith("HS N=0001")   # split chunk re-assembled
    assert lines[2].startswith("HS N=0002")
    assert port1.closed and port2.closed
    assert opener.calls >= 3


def test_replay_csv(tmp_path):
    csv_path = tmp_path / "fpga_results.csv"
    csv_path.write_text("pc_time,N,seq,C,T,f_q,A,S,Z,D,R,hs_ms,lat_ms\n"
                        f"1.0,1,2,100,200,{int(-0.95 * 2 ** 30)},1,0,0,0,2,0,0\n"
                        f"1.08,2,4,100,200,{int(0.3 * 2 ** 30)},0,0,0,0,3,0,0\n", encoding="utf-8")
    rows = ReplaySource(lambda *a: None, lambda s: None, csv_path).load()
    assert rows[0][1].startswith("HS N=0001 Q=02") and f"F={hx32(int(-0.95 * 2 ** 30))} A=1" in rows[0][1]


def test_demo_lines_parse_and_stay_in_safe_range():
    from app.uart_parser import parse_line
    gen = DemoSource(lambda *a: None, lambda s: None, P.thr_q, seed=1).lines()
    recs = [parse_line(next(gen), P) for _ in range(2000)]
    assert {r["fq_status"] for r in recs} <= {"exact", "exact_if_below"}
    assert any(r["flag"] == 1 for r in recs) and any(r["flag"] == 0 for r in recs)


# ---------------------------------------------------------------- service + API
def live_settings(opener, **kw):
    return Settings(mode="live", port="COM5", reconnect_s=0.05, serial_opener=opener, **kw)


def test_live_pipeline_filter_and_bad_lines():
    script = [b"SD E=0000 W=0800 K=3F\r\n", b"garbage\r\n"] + [hs(i, -1.0 + 0.01 * i, 1) for i in range(1, 6)] + [hs(6, 0.5, 0)]
    app = create_app(live_settings(FakeOpener([FakePort(script)])), frontend_dir=None, status_interval=0.05)
    with TestClient(app) as c:
        assert wait_for(lambda: len(c.get("/api/history").json()["records"]) == 6)
        recs = c.get("/api/history").json()["records"]
        assert [r["votes"] for r in recs] == [1, 2, 3, 4, 5, 5]   # 6 flags in the window, five of them 1
        assert [r["alarm"] for r in recs] == [0, 0, 0, 0, 1, 1]
        assert [r["window_size"] for r in recs] == [1, 2, 3, 4, 5, 6]
        assert [r["flag"] for r in recs] == [1, 1, 1, 1, 1, 0]          # original A kept
        assert all(r["demo"] is False and r["mode"] == "live" for r in recs)
        assert recs[0]["clock_mhz"] == 63 and recs[0]["cycles_ms"] == pytest.approx(3117118 / 63000)
        st = c.get("/api/status").json()
        assert st["mode"] == "live" and st["demo"] is False
        assert st["counters"]["lines_bad"] == 1 and st["last_bad_lines"][0]["raw_line"] == "garbage"
        assert st["sd"]["clock_mhz"] == 63 and st["data_source"]["state"] == "open"
        latest = c.get("/api/latest").json()["record"]
        assert latest["n"] == 6 and latest["raw_line"].startswith("HS N=0006")


def test_live_without_port_reports_error_but_serves():
    app = create_app(Settings(mode="live", port=None), frontend_dir=None)
    with TestClient(app) as c:
        st = c.get("/api/status").json()
        assert st["data_source"]["state"] == "error" and "COM port" in st["data_source"]["last_error"]


def test_live_port_missing_keeps_retrying():
    opener = FakeOpener([])
    app = create_app(live_settings(opener), frontend_dir=None)
    with TestClient(app) as c:
        assert wait_for(lambda: opener.calls >= 3)
        st = c.get("/api/status").json()
        assert st["data_source"]["state"] in ("disconnected", "opening")
        assert st["receiving"] is False


def test_switch_demo_to_live_and_back():
    port = FakePort([hs(i, 0.2, 0) for i in range(1, 4)])
    s = Settings(mode="demo", demo_rate=200, port=None, reconnect_s=0.05, serial_opener=FakeOpener([port]))
    app = create_app(s, frontend_dir=None)
    with TestClient(app) as c:
        assert wait_for(lambda: len(c.get("/api/history").json()["records"]) > 5)
        assert all(r["demo"] for r in c.get("/api/history").json()["records"])
        assert c.post("/api/mode", json={"mode": "live"}).status_code == 400          # no port yet
        r = c.post("/api/mode", json={"mode": "live", "port": "COM5"})
        assert r.status_code == 200 and r.json()["mode"] == "live" and r.json()["demo"] is False
        assert wait_for(lambda: len(c.get("/api/history").json()["records"]) == 3)
        recs = c.get("/api/history").json()["records"]
        assert all(x["demo"] is False and x["mode"] == "live" for x in recs)   # no demo record mixed in
        assert recs[0]["window_size"] == 1                                       # filter restarted
        r = c.post("/api/mode", json={"mode": "demo"})
        assert r.json()["mode"] == "demo"
        assert wait_for(lambda: len(c.get("/api/history").json()["records"]) > 2)
        assert all(x["demo"] for x in c.get("/api/history").json()["records"])
        assert c.post("/api/mode", json={"mode": "other"}).status_code == 400
        assert port.closed


def test_websocket_multiple_clients():
    app = create_app(Settings(mode="demo", demo_rate=100), frontend_dir=None, status_interval=0.05)
    with TestClient(app) as c:
        with c.websocket_connect("/ws") as w1, c.websocket_connect("/ws") as w2:
            h1, h2 = w1.receive_json(), w2.receive_json()
            assert h1["type"] == h2["type"] == "hello" and h1["status"]["demo"] is True
            got1 = got2 = 0
            for _ in range(200):
                if w1.receive_json()["type"] == "record":
                    got1 += 1
                if w2.receive_json()["type"] == "record":
                    got2 += 1
                if got1 >= 3 and got2 >= 3:
                    break
            assert got1 >= 3 and got2 >= 3
            assert c.get("/api/status").json()["clients"] == 2
        assert wait_for(lambda: c.get("/api/status").json()["clients"] == 0)


def test_service_reset_on_sd_line():
    svc = Service(Settings(mode="demo"))
    for line in with_l([hs(i + 1, -0.95, 1) for i in range(4)]):
        svc.on_line(line.decode(), time.time())
    assert len(svc.flags) == 4
    svc.on_line("SD E=0000 W=0800 K=3F\r\n", time.time())
    assert len(svc.flags) == 0


def test_reconnect_counter_and_receiving_after_cable_pull():
    port1 = FakePort([hs(1, 0.3, 0), OSError("device disconnected")])
    port2 = FakePort([hs(2, 0.3, 0), hs(3, 0.3, 0)])
    app = create_app(live_settings(FakeOpener([port1, OSError("not found"), port2])), frontend_dir=None)
    with TestClient(app) as c:
        assert wait_for(lambda: len(c.get("/api/history").json()["records"]) == 3)
        st = c.get("/api/status").json()
        assert st["counters"]["reconnects"] == 1
        assert st["receiving"] is True and st["data_source"]["state"] == "open"
        assert [r["window_size"] for r in c.get("/api/history").json()["records"]] == [1, 1, 2]   # window restarts after the gap
