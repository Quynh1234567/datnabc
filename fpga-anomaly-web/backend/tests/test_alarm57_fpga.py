"""The 5/7 alarm comes from the FPGA (field L, alarm57.v). The PC shows it and does not filter."""
import pytest

from app.uart_parser import ParseError, parse_line
from tests.test_parser import P

BASE = "HS N=0001 Q=02 C=002F903E T=002F91B8 F=8B8BD9A2 A=1 S=00000000 Z=380D D=00 R=0002"


def test_l_field_parsed():
    assert parse_line(BASE + " L=1", P)["fpga_alarm"] == 1
    assert parse_line(BASE + " L=0 ZV=" + "0001" * 48, P)["fpga_alarm"] == 0


@pytest.mark.parametrize("tail", ["", " L=2", " L=1 X", " ZV=" + "0" * 192 + " L=1", " L=", " ZV=" + "0" * 192])
def test_missing_or_bad_l_rejected(tail):
    with pytest.raises(ParseError):
        parse_line(BASE + tail, P)


def test_live_alarm_is_l_as_sent():
    """The FPGA's L is shown even where a 5/7 rule on A would give another value: the PC does not recompute."""
    from fastapi.testclient import TestClient
    from app.main import create_app
    from tests.test_service import FakeOpener, FakePort, hs, live_settings, wait_for
    a = [1, 0, 1, 0, 1, 1, 1, 1, 0, 0]
    L = [0, 0, 1, 1, 0, 0, 1, 0, 1, 0]                     # arbitrary, not derived from A
    script = [hs(n, -0.95 if x else 0.4, x).replace(b"\r\n", f" L={l}\r\n".encode())
              for n, (x, l) in enumerate(zip(a, L), 1)] + [hs(11, 0.4, 0)]   # last line: no L → rejected
    app = create_app(live_settings(FakeOpener([FakePort(script, add_l=False)])), frontend_dir=None)
    with TestClient(app) as c:
        assert wait_for(lambda: c.get("/api/status").json()["counters"]["lines_bad"] == 1)
        recs = c.get("/api/history").json()["records"]
        assert [r["alarm"] for r in recs] == L
        assert [r["flag"] for r in recs] == a
