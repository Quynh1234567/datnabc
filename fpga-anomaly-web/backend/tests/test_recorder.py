"""Alarm video recorder: AVI file validity (read back with OpenCV / ffprobe when available), pre/post buffer,
merging, maximum length, size limit, settings, API."""
import base64
import io
import json
import shutil
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.recorder import MjpegAviWriter, Recorder
from app.service import Settings

from test_esp import ResetPort, block
from test_service import FakeOpener, FakePort, hs, wait_for

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


def jpeg(i, w=160, h=120):
    if Image is None:
        return b"\xff\xd8" + bytes([i % 256]) * 50 + b"\xff\xd9"
    buf = io.BytesIO()
    Image.new("RGB", (w, h), ((i * 20) % 256, 80, 120)).save(buf, "JPEG", quality=70)
    return buf.getvalue()


def frame(t, seq, data=None, w=160, h=120):
    return {"timestamp": t, "seq": seq, "w": w, "h": h, "kind": "jpeg",
            "data_b64": base64.b64encode(data or jpeg(seq, w, h)).decode()}


def rec(t, n, alarm, flag=None):
    return {"timestamp": t, "n": n, "alarm": alarm, "flag": alarm if flag is None else flag, "fq": -0.95 if alarm else 0.4,
            "votes": 5 if alarm else 0, "mode": "live"}


@pytest.fixture
def rd(tmp_path):
    history = []
    r = Recorder(tmp_path / "rec", lambda a, b: [x for x in history if a <= x["timestamp"] <= b])
    r.history = history
    return r


def drive(r, t0, n, alarm_at, dt=0.08):
    """n steps of one frame + one FPGA result; alarm on for indexes in alarm_at."""
    for i in range(n):
        t = t0 + i * dt
        r.add_frame(frame(t, i))
        x = rec(t, i, 1 if i in alarm_at else 0)
        r.history.append(x)
        r.on_record(x, {"id": 1}, "s1")


def test_avi_readable_by_opencv_and_ffprobe(tmp_path):
    p = tmp_path / "a.avi"
    w = MjpegAviWriter(p, 160, 120)
    for i in range(25):
        w.add(jpeg(i))
    w.close(12.5)
    cv2 = pytest.importorskip("cv2")
    cap = cv2.VideoCapture(str(p))
    n, shape = 0, None
    while True:
        ok, img = cap.read()
        if not ok:
            break
        n, shape = n + 1, img.shape
    assert n == 25 and shape == (120, 160, 3)
    assert abs(cap.get(cv2.CAP_PROP_FPS) - 12.5) < 0.01
    if shutil.which("ffprobe"):
        out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                              "stream=codec_name,width,height,nb_read_frames", "-of", "json", str(p)],
                             capture_output=True, text=True, check=True).stdout
        s = json.loads(out)["streams"][0]
        assert s["codec_name"] == "mjpeg" and (s["width"], s["height"]) == (160, 120) and int(s["nb_read_frames"]) == 25


def test_clip_has_pre_buffer_alarm_and_post(rd):
    rd.set_cfg(pre_s=2, post_s=1)
    # 100 steps of 80 ms: alarm on steps 50..59
    drive(rd, 1000.0, 100, set(range(50, 60)))
    clips = rd.list_clips(full=True)
    assert len(clips) == 1
    m = clips[0]
    assert m["frames"] > 0 and m["closed_by"] == "alarm ended"
    assert m["start_ts"] == pytest.approx(1000.0 + 50 * 0.08 - 2.0, abs=0.09)      # 2 s before the alarm
    assert m["end_ts"] == pytest.approx(1000.0 + 60 * 0.08 + 1.0, abs=0.09)        # 1 s after it ended
    assert m["thumb_index"] == m["frame_times"].index(min(t for t in m["frame_times"] if t >= m["alarm_ts"]))
    assert any(r["alarm"] for r in m["records"]) and m["records"][0]["t"] <= m["alarm_ts"]
    assert rd.frame(m["id"], 0)[:2] == b"\xff\xd8" and rd.frame(m["id"], m["frames"]) is None
    assert not rd.status()["recording"]


def test_alarm_inside_post_time_continues_same_clip(rd):
    rd.set_cfg(pre_s=1, post_s=2)
    drive(rd, 0.0, 120, set(range(20, 30)) | set(range(40, 45)))   # gap of 0.8 s < post 2 s
    assert len(rd.list_clips()) == 1


def test_far_apart_alarms_make_two_clips(rd):
    rd.set_cfg(pre_s=1, post_s=0.5)
    drive(rd, 0.0, 200, set(range(20, 30)) | set(range(120, 130)))
    assert len(rd.list_clips()) == 2


def test_maximum_length(rd):
    rd.set_cfg(pre_s=0, post_s=1, max_s=5)
    drive(rd, 0.0, 200, set(range(10, 200)))
    clips = rd.list_clips()
    assert clips and clips[-1]["closed_by"] == "maximum length reached"
    assert all(c["duration_s"] <= 5.0 + 0.08 + 1e-6 for c in clips)   # ends on the first frame past 5 s


def test_disabled_and_not_live(rd):
    rd.set_cfg(enabled=False)
    drive(rd, 0.0, 60, set(range(10, 20)))
    assert rd.list_clips() == []
    rd.set_cfg(enabled=True)
    for i in range(30):                                  # demo records never start a clip
        rd.add_frame(frame(100 + i * 0.08, i))
        x = dict(rec(100 + i * 0.08, i, 1), mode="demo")
        rd.on_record(x, {"id": 9}, "s")
    assert rd.list_clips() == []


def test_settings_validation_and_persist(rd, tmp_path):
    with pytest.raises(ValueError):
        rd.set_cfg(pre_s=100)
    rd.set_cfg(post_s=7, max_total_mb=50)
    again = Recorder(tmp_path / "rec", lambda a, b: [])
    assert again.cfg["post_s"] == 7 and again.cfg["max_total_mb"] == 50


def test_size_limit_removes_oldest(rd):
    rd.set_cfg(pre_s=0, post_s=0.2, max_total_mb=20)
    big = b"\xff\xd8" + bytes(1_000_000) + b"\xff\xd9"
    for k in range(3):                                   # three clips of ~12 MB each
        base = k * 100.0
        for i in range(12):
            t = base + i * 0.08
            rd.add_frame(frame(t, i, big))
            x = rec(t, i, 1 if i < 10 else 0)
            rd.history.append(x)
            rd.on_record(x, {"id": k}, "s")
    clips = rd.list_clips()
    assert sum(c["bytes"] for c in clips) <= 20e6 and len(clips) < 3


def test_non_jpeg_preview_counted(rd):
    rd.add_frame({"timestamp": 1, "seq": 1, "w": 4, "h": 4, "kind": "gray", "data_b64": ""})
    assert rd.counters["skipped_not_jpeg"] == 1


class Paced(ResetPort):
    """Delivers one script item every 10 ms so FPGA results and camera frames interleave like on the board."""
    def read(self, n):
        time.sleep(0.01)
        return super().read(n)


def test_alarm_before_first_frame_starts_with_first_frame(rd):
    rd.set_cfg(pre_s=1, post_s=0.3)
    x = rec(0.0, 1, 1); rd.history.append(x); rd.on_record(x, {"id": 1}, "s")       # alarm, no frame yet
    assert rd.status()["recording"] is False
    drive(rd, 0.08, 30, set(range(0, 10)))
    assert len(rd.list_clips()) == 1


def test_poll_closes_clip_when_data_stops(rd):
    rd.set_cfg(pre_s=1, post_s=1)
    drive(rd, 0.0, 30, set(range(20, 30)))                 # still in alarm when the data stops
    assert rd.status()["recording"]
    rd.poll(0.0 + 29 * 0.08 + 6)                           # no frame for 6 s → camera stopped
    m = rd.list_clips()[0]
    assert m["closed_by"] == "camera stopped" and not rd.status()["recording"]


def test_api_end_to_end(tmp_path):
    lines = []
    for i in range(1, 60):
        lines += ["\r\n".join(block("PJ", i, 160, 120, jpeg(i), age=50))]
    esp = Paced([(ln + "\r\n").encode() for ln in lines])
    fpga = Paced([hs(i, -0.95, 1) if 10 <= i < 25 else hs(i, 0.4, 0) for i in range(1, 80)])
    s = Settings(mode="live", port="COM9", esp_port="COM5", reconnect_s=0.05, rec_dir=str(tmp_path / "r"),
                 serial_opener=FakeOpener([fpga]), esp_opener=FakeOpener([esp]))
    app = create_app(s, frontend_dir=None, status_interval=0.05)
    with TestClient(app) as c:
        assert c.post("/api/record-settings", json={"pre_s": 1, "post_s": 0.1}).status_code == 200
        assert c.post("/api/record-settings", json={"pre_s": 99}).status_code == 400
        assert wait_for(lambda: len(c.get("/api/recordings").json()["clips"]) >= 1, timeout=8)
        lst = c.get("/api/recordings").json()
        cid = lst["clips"][0]["id"]
        assert lst["usage_bytes"] > 0 and "frame_times" not in lst["clips"][0]
        meta = c.get(f"/api/recordings/{cid}").json()
        assert meta["frames"] == len(meta["frame_times"]) > 0
        fr = c.get(f"/api/recordings/{cid}/frame/0")
        assert fr.status_code == 200 and fr.headers["content-type"] == "image/jpeg" and fr.content[:2] == b"\xff\xd8"
        avi = c.get(f"/api/recordings/{cid}/clip.avi")
        assert avi.status_code == 200 and avi.content[:4] == b"RIFF" and avi.content[8:12] == b"AVI "
        assert c.get("/api/recordings/../etc").status_code == 404
        assert c.delete(f"/api/recordings/{cid}").status_code == 200
        assert all(x["id"] != cid for x in c.get("/api/recordings").json()["clips"])
