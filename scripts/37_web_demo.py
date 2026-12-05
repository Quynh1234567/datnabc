#!/usr/bin/env python3
"""GIAO DIỆN WEB CHO DEMO TRỰC TIẾP – thay cửa sổ OpenCV của 27_demo_monitor.py bằng một trang web.

Đọc đúng hai cổng như 27_demo_monitor.py (FPGA: kết quả HS/OC-SVM · ESP32: ảnh xem trước), rồi phục vụ
trang web tại http://127.0.0.1:8000 : ảnh camera trực tiếp, trạng thái BÌNH THƯỜNG / BẤT THƯỜNG, f_q theo
thời gian, thời gian xử lý trên FPGA, mức tăng tốc, nhật ký sự kiện bất thường, nút hiệu chỉnh ngưỡng.

    python scripts/37_web_demo.py --fpga COM9 --esp COM5 --esp-baud 2000000 --open
    python scripts/37_web_demo.py --fpga COM9 --esp COM5 --esp-baud 2000000 --calib-sec 30 --open
    python scripts/37_web_demo.py --mock --open          # KHÔNG cần board: dữ liệu giả để thử giao diện

Chỉ dùng thư viện chuẩn Python + numpy + opencv-python + pyserial (đã có sẵn cho 27_demo_monitor.py).
Trang web không tải gì từ Internet, chạy được khi máy không có mạng.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import queue
import random
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
F_FLOOR_DEFAULT = -1073408562                  # −ρ của mô hình hiện tại (chỉ dùng cho dữ liệu giả)


def load_monitor():
    """Dùng lại hàm đọc cổng của 27_demo_monitor.py (DTR/RTS, đọc theo khối, giải mã ảnh) – không chép lại."""
    spec = importlib.util.spec_from_file_location("demo_monitor", ROOT / "scripts" / "27_demo_monitor.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ============================================================================ trạng thái dùng chung
class State:
    def __init__(self, a):
        self.a = a
        self.lock = threading.Lock()
        self.frame_cv = threading.Condition()
        self.jpeg, self.jpeg_id = None, 0
        self.thr = a.thr
        self.calib_until, self.calib = (time.time() + a.calib_sec) if a.calib_sec else None, []
        self.flags = deque(maxlen=a.smooth)
        self.n_enter = a.enter if a.enter is not None else max(1, round(a.smooth * 5 / 7))
        self.n_exit = a.exit if a.exit is not None else max(0, round(a.smooth / 7))
        self.anom = 0
        self.last = None
        self.hist = deque(maxlen=300)          # (t, F, cờ hiển thị)
        self.res_t = deque(maxlen=64)
        self.pv_t = deque(maxlen=64)
        self.events = deque(maxlen=30)         # sự kiện bất thường: {start, end, minF}
        self.cur_event = None
        self.n_res = self.n_anom = self.esp_frames = 0
        self.mhz, self.sd = a.mhz, None
        self.errors = deque(maxlen=5)
        self.t0 = time.time()
        run = ROOT / "outputs_hw" / "web_runs" / time.strftime("%Y%m%d_%H%M%S")
        run.mkdir(parents=True, exist_ok=True)
        self.run = run
        self.csv = open(run / "fpga_results.csv", "w", encoding="utf-8")
        self.csv.write("t,N,seq,C,T,F,A,S,Z,D,R,hs_ms,lat_ms,flag_display,state\n")

    # ------------------------------------------------------------------ một kết quả FPGA
    def on_result(self, d):
        with self.lock:
            now = time.time()
            d["hs_ms"], d["lat_ms"] = d["C"] / (self.mhz * 1e3), d["T"] / (self.mhz * 1e3)
            if self.calib_until is not None:
                self.calib.append(d["F"])
                if now >= self.calib_until and len(self.calib) >= 10:
                    self.thr = float(np.percentile(self.calib, self.a.calib_pct))
                    self.calib_until, self.calib = None, []
                    (self.run / "threshold.json").write_text(json.dumps({"thr": self.thr}), encoding="utf-8")
                    print(f"HIỆU CHỈNH XONG: ngưỡng f_q = {self.thr:.0f} (lần sau dùng --thr {self.thr:.0f})", flush=True)
            if self.calib_until is not None:
                flag = 0
            elif self.thr is not None:
                flag = int(d["F"] < self.thr)
            else:
                flag = int(d["A"])
            self.flags.append(flag)
            n = sum(self.flags)
            if self.anom == 0 and n >= self.n_enter:
                self.anom = 1
                self.cur_event = {"start": now, "end": None, "minF": d["F"]}
            elif self.anom == 1 and n <= self.n_exit:
                self.anom = 0
                if self.cur_event:
                    self.cur_event["end"] = now
                    self.events.appendleft(self.cur_event)
                    self.cur_event = None
            if self.cur_event:
                self.cur_event["minF"] = min(self.cur_event["minF"], d["F"])
            self.last = d
            self.hist.append((now, d["F"], flag))
            self.res_t.append(now)
            self.n_res += 1
            self.n_anom += self.anom
            self.csv.write(f"{now:.3f},{d['N']},{d['seq']},{d['C']},{d['T']},{d['F']},{d['A']},{d['S']},{d['Z']},"
                           f"{d['D']},{d['R']},{d['hs_ms']:.3f},{d['lat_ms']:.3f},{flag},{self.anom}\n")

    def on_frame(self, img):
        import cv2
        big = cv2.resize(img, (480, 360), interpolation=cv2.INTER_LANCZOS4)
        if big.ndim == 3:
            big = cv2.addWeighted(big, 1.6, cv2.GaussianBlur(big, (0, 0), 1.2), -0.6, 0)
        ok, buf = cv2.imencode(".jpg", big, [cv2.IMWRITE_JPEG_QUALITY, 88])
        if not ok:
            return
        with self.frame_cv:
            self.jpeg, self.jpeg_id = buf.tobytes(), self.jpeg_id + 1
            self.pv_t.append(time.time())
            self.frame_cv.notify_all()

    def snapshot(self):
        with self.lock:
            now = time.time()
            rate = lambda dq: sum(1 for x in dq if now - x < 2.0) / 2.0  # noqa: E731
            last = dict(self.last) if self.last else None
            ev = ([dict(self.cur_event, end=None)] if self.cur_event else []) + list(self.events)
            return {
                "now": now, "uptime": now - self.t0, "state": self.anom,
                "calibrating": self.calib_until is not None,
                "calib_left": max(0.0, self.calib_until - now) if self.calib_until else 0,
                "thr": self.thr, "last": last,
                "pairs_per_s": rate(self.res_t), "preview_fps": rate(self.pv_t),
                "n_res": self.n_res, "n_anom": self.n_anom, "esp_frames": self.esp_frames,
                "mhz": self.mhz, "cpu_ms": self.a.cpu_ms, "sd": self.sd,
                "hist": [[round(t - now, 2), f, fl] for t, f, fl in self.hist],
                "events": [{"start": e["start"] - now, "end": (e["end"] - now) if e["end"] else None,
                            "minF": e["minF"]} for e in ev[:12]],
                "errors": list(self.errors), "smooth": [len(self.flags), self.n_enter, self.n_exit],
                "has_video": self.jpeg is not None,
            }

    def start_calib(self, sec):
        with self.lock:
            self.calib_until, self.calib, self.thr = time.time() + sec, [], None

    def set_thr(self, thr):
        with self.lock:
            self.thr, self.calib_until = thr, None


# ============================================================================ nguồn dữ liệu
def consume(st: State, q: queue.Queue, mon):
    while True:
        kind, tag, d = q.get()
        if kind == "hs":
            st.on_result(d)
        elif kind == "sd":
            with st.lock:
                st.sd, st.mhz = d, float(d["K"])
        elif kind == "f":
            with st.lock:
                st.esp_frames += 1
        elif kind == "pv":
            seq, img, w, h, is_color = d[:5]
            if is_color:                                  # YUV 4:2:0 không nén (firmware cũ)
                img = mon.yuv420_to_bgr(img, w, h, False)
            st.on_frame(img)
        elif kind == "err":
            with st.lock:
                st.errors.append(f"[{tag}] {d}")
            print(f"[{tag}] LỖI cổng: {d}", flush=True)
        elif kind == "info":
            print(f"[{tag}] {d}", flush=True)


def mock_source(st: State):
    """Dữ liệu giả: hình người di chuyển + kết quả ~12,5/s, thỉnh thoảng một đoạn 'chạy' chạm đáy."""
    import cv2
    x, vx, n, burst = 30.0, 1.6, 0, 0
    while True:
        t = time.time()
        if burst == 0 and random.random() < 0.006:
            burst = 25
        speed = 6.0 if burst else 1.6
        x += speed if vx > 0 else -speed
        if x > 140 or x < 20:
            vx = -vx
        img = np.full((120, 160, 3), (70, 78, 86), np.uint8)
        cv2.rectangle(img, (0, 80), (160, 120), (95, 105, 112), -1)
        cv2.ellipse(img, (int(x), 62), (6, 16), 0, 0, 360, (40, 90, 170), -1)
        cv2.circle(img, (int(x), 42), 5, (150, 180, 210), -1)
        st.on_frame(img)
        n += 1
        f = F_FLOOR_DEFAULT if burst else int(2.2e8 + 1.4e8 * math.sin(n / 9) + random.gauss(0, 6e7))
        st.on_result({"t": t, "N": n, "seq": n & 0xFF, "C": 3116865 + random.randint(-6, 6),
                      "T": 3117527, "F": f, "A": int(f < 0), "S": 0, "Z": random.randint(0, 65535), "D": 0, "R": n + 1})
        with st.lock:
            st.esp_frames += 1
        burst = max(0, burst - 1)
        time.sleep(0.08)


# ============================================================================ máy chủ web
def make_handler(st: State):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # noqa: D401
            pass

        def _send(self, code, body: bytes, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif self.path.startswith("/api/state"):
                self._send(200, json.dumps(st.snapshot()).encode(), "application/json")
            elif self.path.startswith("/stream.mjpg"):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                last = -1
                try:
                    while True:
                        with st.frame_cv:
                            st.frame_cv.wait_for(lambda: st.jpeg_id != last, timeout=2.0)
                            data, last = st.jpeg, st.jpeg_id
                        if data is None:
                            continue
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0) or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                body = {}
            if self.path == "/api/calibrate":
                st.start_calib(float(body.get("sec", 30)))
                self._send(200, b'{"ok":true}', "application/json")
            elif self.path == "/api/threshold":
                v = body.get("thr")
                st.set_thr(None if v in (None, "") else float(v))
                self._send(200, b'{"ok":true}', "application/json")
            else:
                self._send(404, b"not found", "text/plain")
    return H


PAGE = r"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Giám sát bất thường – FPGA Tang Nano 20K</title>
<style>
:root{--ground:#141B24;--panel:#1C2531;--line:#2C3847;--ink:#E7ECF2;--mute:#9AA8B8;
--ok:#2F9E8F;--okText:#BFF0E7;--bad:#E8590C;--badText:#FFE2D1;--thr:#F2C14E;--accent:#5B8DEF}
*{box-sizing:border-box}
body{margin:0;background:var(--ground);color:var(--ink);font-family:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;font-size:15px}
.num,h1,h2,.big{font-family:Bahnschrift,"DIN Alternate","Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
header{display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;align-items:center;padding:14px 24px;border-bottom:1px solid var(--line)}
header h1{margin:0;font-size:20px;font-weight:600;letter-spacing:.01em}
header .sub{color:var(--mute);font-size:14px}
.wrap{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:20px;padding:20px 24px;max-width:1500px;margin:0 auto}
@media (max-width:980px){.wrap{grid-template-columns:minmax(0,1fr)}}
.cam{position:relative;background:#0D131A;border-radius:10px;overflow:hidden;border:4px solid var(--ok);transition:border-color .25s}
.cam.bad{border-color:var(--bad)}
.cam img{display:block;width:100%;aspect-ratio:4/3;object-fit:contain;background:#0D131A}
.cam .empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--mute);padding:24px;text-align:center}
.cam .tag{position:absolute;left:12px;bottom:10px;font-size:13px;color:#DDE5EE;background:rgba(13,19,26,.7);padding:4px 8px;border-radius:6px}
.status{border-radius:10px;padding:22px 24px;background:var(--ok);color:var(--okText);transition:background .25s}
.status.bad{background:var(--bad);color:var(--badText)}
.status.cal{background:#3B4A5E;color:#E7ECF2}
.status .big{font-size:44px;font-weight:700;line-height:1.1;color:#fff}
.status .why{margin-top:6px;font-size:15px}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:16px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.card .v{font-size:26px;font-weight:600}
.card .k{color:var(--mute);font-size:13px;margin-top:2px}
.speed{margin-top:16px}
.bar{height:14px;background:#26313F;border-radius:7px;margin:6px 0 10px;position:relative}
.bar i{position:absolute;left:0;top:0;bottom:0;border-radius:7px}
.row{display:flex;justify-content:space-between;font-size:14px;color:var(--mute)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.panel h2{margin:0 0 10px;font-size:17px;font-weight:600}
canvas{width:100%;height:220px;display:block}
.legend{display:flex;flex-wrap:wrap;gap:16px;color:var(--mute);font-size:13px;margin-top:8px}
.legend b{display:inline-block;width:14px;height:3px;vertical-align:middle;margin-right:6px}
.controls{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:14px}
button,input{font:inherit;border-radius:8px;min-height:44px}
button{background:var(--accent);color:#fff;border:0;padding:0 16px;cursor:pointer;font-weight:600}
button.ghost{background:transparent;border:1px solid var(--line);color:var(--ink)}
button:focus-visible,input:focus-visible{outline:3px solid #9DBBFF;outline-offset:2px}
input{background:#121922;border:1px solid var(--line);color:var(--ink);padding:0 12px;width:190px}
label{color:var(--mute);font-size:14px}
ol{margin:0;padding:0;list-style:none}
ol li{display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-top:1px solid var(--line);font-size:14px}
ol li:first-child{border-top:0}
.live{color:var(--bad);font-weight:600}
.err{color:#FFB4A1;font-size:13px;margin-top:8px}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head>
<body>
<header>
  <div><h1>Phát hiện hành vi bất thường – OC-SVM trên FPGA</h1>
  <div class="sub">OV5640 → ESP32-S3 → Tang Nano 20K · kết quả cập nhật trực tiếp</div></div>
  <div class="sub num" id="clock">–</div>
</header>
<div class="wrap">
  <section>
    <div class="cam" id="cam">
      <img id="video" src="/stream.mjpg" alt="Ảnh camera trực tiếp từ ESP32-S3">
      <div class="empty" id="novideo">Chưa có ảnh camera. Kiểm tra cổng ESP32 và tốc độ baud, hoặc nhấn RST trên ESP32.</div>
      <div class="tag num" id="camtag">–</div>
    </div>
    <div class="panel" style="margin-top:20px">
      <h2>Điểm f_q theo thời gian (60 giây gần nhất)</h2>
      <canvas id="chart" role="img" aria-label="Đồ thị điểm f_q theo thời gian, có đường ngưỡng"></canvas>
      <div class="legend"><span><b style="background:#8FB3FF"></b>f_q từ FPGA</span><span><b style="background:var(--thr)"></b>ngưỡng</span><span><b style="background:var(--bad)"></b>đoạn bất thường</span></div>
    </div>
  </section>
  <section>
    <div class="status" id="status" aria-live="polite"><div class="big" id="stbig">Đang kết nối…</div><div class="why" id="stwhy">Chờ kết quả đầu tiên từ FPGA.</div></div>
    <div class="grid">
      <div class="card"><div class="v num" id="hs">–</div><div class="k">Horn–Schunck + OC-SVM mỗi cặp</div></div>
      <div class="card"><div class="v num" id="rate">–</div><div class="k">cặp ảnh mỗi giây</div></div>
      <div class="card"><div class="v num" id="fq">–</div><div class="k">f_q gần nhất</div></div>
      <div class="card"><div class="v num" id="thr">–</div><div class="k">ngưỡng</div></div>
      <div class="card"><div class="v num" id="cnt">–</div><div class="k">kết quả đã xử lý</div></div>
      <div class="card"><div class="v num" id="drop">–</div><div class="k">cặp bị bỏ · bão hòa u, v</div></div>
    </div>
    <div class="panel speed">
      <h2>Thời gian xử lý mỗi cặp ảnh</h2>
      <div class="row"><span>ESP32-S3 (CPU)</span><span class="num" id="cpu">–</span></div><div class="bar"><i style="width:100%;background:#7D8897"></i></div>
      <div class="row"><span>Ngân sách thời gian thực</span><span class="num">80 ms</span></div><div class="bar"><i id="bbudget" style="background:var(--thr)"></i></div>
      <div class="row"><span>FPGA Tang Nano 20K</span><span class="num" id="fpgams">–</span></div><div class="bar"><i id="bfpga" style="background:var(--accent)"></i></div>
      <div class="row"><span>Nhanh hơn CPU</span><span class="num" id="speedup" style="color:var(--ink);font-weight:600">–</span></div>
    </div>
    <div class="panel" style="margin-top:16px">
      <h2>Ngưỡng phát hiện</h2>
      <div class="controls">
        <button id="cal30" type="button">Hiệu chỉnh 30 giây</button>
        <label for="thrIn">Ngưỡng f_q</label><input id="thrIn" inputmode="numeric" placeholder="vd. -1070000000">
        <button class="ghost" id="setThr" type="button">Đặt ngưỡng</button>
      </div>
      <div class="sub" style="color:var(--mute);font-size:13px;margin-top:8px">Khi hiệu chỉnh, để người đi bộ bình thường trước camera; ngưỡng = phân vị thấp của f_q trong lúc đó.</div>
    </div>
    <div class="panel" style="margin-top:16px">
      <h2>Sự kiện bất thường</h2>
      <ol id="events"><li><span style="color:var(--mute)">Chưa có sự kiện nào.</span></li></ol>
      <div class="err" id="errs"></div>
    </div>
  </section>
</div>
<script>
const $=id=>document.getElementById(id);
const fmtF=v=>v==null?'–':Math.round(v).toLocaleString('vi-VN');
const f1=v=>v.toFixed(1).replace('.',',');
const ago=s=>{s=-s;return s<60?Math.round(s)+' giây trước':Math.round(s/60)+' phút trước'};
let S=null;
async function poll(){
  try{const r=await fetch('/api/state',{cache:'no-store'});S=await r.json();render();}catch(e){$('stbig').textContent='Mất kết nối';}
  setTimeout(poll,200);
}
function render(){
  const st=$('status');st.classList.remove('bad','cal');$('cam').classList.toggle('bad',S.state===1);
  if(S.calibrating){st.classList.add('cal');$('stbig').textContent='Đang hiệu chỉnh';$('stwhy').textContent='Còn '+Math.ceil(S.calib_left)+' giây. Giữ cảnh bình thường trước camera.';}
  else if(!S.last){$('stbig').textContent='Chờ FPGA';$('stwhy').textContent='Chưa nhận kết quả. Kiểm tra cổng FPGA, hoặc rút cắm USB Tang Nano.';}
  else if(S.state===1){st.classList.add('bad');$('stbig').textContent='BẤT THƯỜNG';$('stwhy').textContent='Nhiều kết quả liên tiếp có f_q dưới ngưỡng ('+S.smooth[1]+'/'+S.smooth[0]+').';}
  else{$('stbig').textContent='Bình thường';$('stwhy').textContent='Chuyển động giống dữ liệu huấn luyện.';}
  const L=S.last;
  $('hs').textContent=L?f1(L.hs_ms)+' ms':'–';
  $('rate').textContent=f1(S.pairs_per_s);
  $('fq').textContent=L?fmtF(L.F):'–';
  $('thr').textContent=S.thr==null?(S.calibrating?'đang đo':'cờ FPGA'):fmtF(S.thr);
  $('cnt').textContent=S.n_res.toLocaleString('vi-VN');
  $('drop').textContent=L?(L.D+' · '+L.S):'–';
  $('cpu').textContent=S.cpu_ms+' ms';
  $('bbudget').style.width=Math.min(100,80/S.cpu_ms*100)+'%';
  if(L){$('fpgams').textContent=f1(L.hs_ms)+' ms';$('bfpga').style.width=Math.min(100,L.hs_ms/S.cpu_ms*100)+'%';$('speedup').textContent='≈ '+f1(S.cpu_ms/L.hs_ms)+' lần';}
  $('novideo').style.display=S.has_video?'none':'flex';
  $('camtag').textContent=(S.has_video?f1(S.preview_fps)+' ảnh/s · ':'')+(S.mhz?S.mhz.toFixed(0)+' MHz':'');
  $('clock').textContent='Đã chạy '+Math.floor(S.uptime/60)+' phút '+Math.floor(S.uptime%60)+' giây';
  const ol=$('events');ol.textContent='';
  if(!S.events.length){const li=document.createElement('li');li.innerHTML='<span style="color:var(--mute)">Chưa có sự kiện nào.</span>';ol.appendChild(li);}
  for(const e of S.events){const li=document.createElement('li');const a=document.createElement('span');const b=document.createElement('span');
    if(e.end==null){a.className='live';a.textContent='Đang diễn ra';b.textContent=Math.round(-e.start)+' giây';}
    else{a.textContent=ago(e.start);b.textContent='kéo dài '+(e.end-e.start).toFixed(1)+' giây';}
    b.className='num';li.append(a,b);ol.appendChild(li);}
  $('errs').textContent=S.errors.join(' · ');
  draw();
}
function draw(){
  const c=$('chart'),dpr=window.devicePixelRatio||1,W=c.clientWidth,H=c.clientHeight;
  if(c.width!==W*dpr){c.width=W*dpr;c.height=H*dpr;}
  const g=c.getContext('2d');g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,W,H);
  const pts=S.hist.filter(p=>p[0]>=-60);if(pts.length<2)return;
  let lo=Math.min(...pts.map(p=>p[1])),hi=Math.max(...pts.map(p=>p[1]));
  if(S.thr!=null){lo=Math.min(lo,S.thr);hi=Math.max(hi,S.thr);}
  const pad=(hi-lo)*0.08||1;lo-=pad;hi+=pad;
  const X=t=>(t+60)/60*W,Y=v=>H-(v-lo)/(hi-lo)*H;
  g.fillStyle='rgba(232,89,12,0.18)';
  for(const p of pts){if(p[2])g.fillRect(X(p[0])-2,0,4,H);}
  g.strokeStyle='#2C3847';g.lineWidth=1;for(let i=1;i<4;i++){g.beginPath();g.moveTo(0,H*i/4);g.lineTo(W,H*i/4);g.stroke();}
  if(S.thr!=null){g.strokeStyle='#F2C14E';g.setLineDash([6,5]);g.beginPath();g.moveTo(0,Y(S.thr));g.lineTo(W,Y(S.thr));g.stroke();g.setLineDash([]);}
  g.strokeStyle='#8FB3FF';g.lineWidth=2;g.beginPath();pts.forEach((p,i)=>{const x=X(p[0]),y=Y(p[1]);i?g.lineTo(x,y):g.moveTo(x,y);});g.stroke();
}
async function post(url,body){await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});}
$('cal30').onclick=()=>post('/api/calibrate',{sec:30});
$('setThr').onclick=()=>post('/api/threshold',{thr:$('thrIn').value.trim()});
$('video').onerror=()=>setTimeout(()=>{$('video').src='/stream.mjpg?'+Date.now()},1500);
poll();
</script>
</body></html>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fpga", help="cổng UART của Tang Nano 20K (vd COM9)")
    ap.add_argument("--esp", help="cổng ESP32 cho ảnh xem trước (vd COM5)")
    ap.add_argument("--esp-baud", type=int, default=2000000)
    ap.add_argument("--thr", type=float, default=None, help="ngưỡng f_q (bỏ trống: cờ của FPGA)")
    ap.add_argument("--calib-sec", type=float, default=0, help="hiệu chỉnh ngưỡng trong N giây đầu")
    ap.add_argument("--calib-pct", type=float, default=2.0)
    ap.add_argument("--smooth", type=int, default=7)
    ap.add_argument("--enter", type=int, default=None)
    ap.add_argument("--exit", type=int, default=None)
    ap.add_argument("--mhz", type=float, default=63.0)
    ap.add_argument("--cpu-ms", type=float, default=900.0, help="thời gian ESP32-S3 đo được để tính mức tăng tốc")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--mock", action="store_true", help="dữ liệu giả, không cần board")
    ap.add_argument("--open", action="store_true", help="tự mở trình duyệt")
    a = ap.parse_args()
    if not a.mock and not a.fpga:
        ap.error("cần --fpga COMx (hoặc --mock để thử giao diện)")
    st = State(a)
    if a.mock:
        threading.Thread(target=mock_source, args=(st,), daemon=True).start()
    else:
        mon = load_monitor()
        q, stop = queue.Queue(), threading.Event()
        threading.Thread(target=mon.reader, args=(a.fpga, 115200, "fpga", q, stop), daemon=True).start()
        if a.esp:
            threading.Thread(target=mon.reader, args=(a.esp, a.esp_baud, "esp", q, stop), daemon=True).start()
        threading.Thread(target=consume, args=(st, q, mon), daemon=True).start()
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(st))
    srv.daemon_threads = True
    url = f"http://{a.host}:{a.port}/"
    print(f"Giao diện web: {url}  ·  số liệu ghi vào {st.run}  ·  Ctrl+C để dừng", flush=True)
    if a.open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        st.csv.close()


if __name__ == "__main__":
    main()
