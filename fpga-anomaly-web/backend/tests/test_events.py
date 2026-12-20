import time

from fastapi.testclient import TestClient

from app.events import EventTracker
from app.main import create_app
from app.service import Service, Settings

from test_service import FakeOpener, FakePort, hs, wait_for, with_l


def rec(n, alarm, flag=1, fq=-0.95, votes=5, t=None):
    return {"n": n, "alarm": alarm, "flag": flag, "fq": fq, "votes": votes, "timestamp": t if t is not None else float(n),
            "mode": "live", "demo": False}


def test_event_open_update_close():
    tr = EventTracker()
    assert tr.push(rec(1, 0, flag=0)) is None
    ev = tr.push(rec(2, 1, votes=5, fq=-0.95))
    assert ev and ev["open"] and ev["id"] == 1 and ev["start_n"] == 2
    assert tr.push(rec(3, 1, votes=6, fq=-0.99)) is None           # update, no message
    assert tr.push(rec(4, 1, votes=7, fq=None)) is None
    closed = tr.push(rec(5, 0, flag=0, votes=3))
    assert closed["open"] is False and closed["closed_by"] == "alarm cleared"
    assert closed["pairs"] == 3 and closed["flagged"] == 3 and closed["max_votes"] == 7
    assert closed["min_fq"] == -0.99 and closed["fq_unknown"] == 1
    assert closed["start_ts"] == 2.0 and closed["end_ts"] == 5.0
    assert tr.list()[0]["duration_s"] == 3.0


def test_second_event_new_id_and_interrupt():
    tr = EventTracker()
    tr.push(rec(1, 1)); tr.push(rec(2, 0, flag=0))
    tr.push(rec(3, 1))
    ev = tr.interrupt(10.0)
    assert ev["id"] == 2 and ev["closed_by"] == "stream interrupted" and ev["end_ts"] == 3.0
    assert tr.current is None and len(tr.list()) == 2


def test_events_api_and_reset_on_mode_switch():
    script = [hs(i, -0.95, 1) for i in range(1, 7)] + [hs(i, 0.4, 0) for i in range(7, 14)]
    s = Settings(mode="live", port="COM5", reconnect_s=0.05, serial_opener=FakeOpener([FakePort(script)]))
    app = create_app(s, frontend_dir=None)
    with TestClient(app) as c:
        assert wait_for(lambda: len(c.get("/api/history").json()["records"]) == 13)
        evs = c.get("/api/events").json()["events"]
        assert len(evs) == 1
        e = evs[0]
        assert e["start_n"] == 5 and e["open"] is False and e["demo"] is False
        assert e["pairs"] == 7 and e["end_ts"] is not None   # votes n5..n12 = 5,6,6,5,4,3,2,1 → alarm on n5..n11
        cfg = c.get("/api/config").json()
        assert cfg["mode"] == "live" and cfg["filter"] == {"window": 7, "min_votes": 5}
        r = c.post("/api/mode", json={"mode": "demo", "clock_mhz": 63})
        assert r.status_code == 200
        assert c.get("/api/events").json()["events"] == [] or all(x["demo"] for x in c.get("/api/events").json()["events"])
        assert c.get("/api/config").json()["clock_mhz"] == 63
        assert c.post("/api/mode", json={"mode": "demo", "baud": 1234}).status_code == 400


def test_sd_line_interrupts_open_event():
    svc = Service(Settings(mode="demo"))
    for line in with_l([hs(i, -0.95, 1) for i in range(1, 7)]):
        svc.on_line(line.decode(), time.time())
    assert svc.events.current is not None
    svc.on_line("SD E=0000 W=0800 K=3F\r\n", time.time())
    assert svc.events.current is None
    assert svc.get_events()[0]["closed_by"] == "stream interrupted"
