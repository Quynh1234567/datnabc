#!/usr/bin/env python3
"""GHI DỮ LIỆU CẢNH THẬT CÓ HÌNH CAMERA TRỰC TIẾP – căn chỉnh khung hình trước, rồi bấm ghi.

Giống script ghi dữ liệu cũ (cùng định dạng .npz → nút Train lại / script train cảnh thật dùng được ngay), thêm:
  • cửa sổ hiện ảnh camera từ ESP32 (cổng ESP32, như màn hình demo), có lưới 4×4 đúng 16 ô đặc trưng
  • chế độ XEM TRƯỚC: chưa lưu gì – chỉnh góc camera, độ cao, ánh sáng; bấm SPACE để bắt đầu ghi
  • khi ghi: chấm đỏ REC, thời gian còn lại, số cặp, tỉ lệ cờ của mô hình hiện tại, cảnh báo bão hòa
  • lưu kèm video .mp4 những gì đã ghi (để xem lại / đưa vào báo cáo)

    python scripts/42_record_scene_view.py --fpga COM9 --esp COM5 --label normal --minutes 10
    python scripts/42_record_scene_view.py --fpga COM9 --esp COM5 --label abnormal --minutes 2 --test

Phím (cửa sổ camera đang được chọn):
    SPACE  bắt đầu / tạm dừng ghi        g  bật/tắt lưới 4×4        q  kết thúc và LƯU
    ESC    thoát KHÔNG lưu (bỏ lượt này)

Cần: bitstream có DUMP_Z = 1 (hs_system_z hoặc hs_system_fast dựng với --dump-z), ESP32 chạy firmware demo.
--fpga: cổng Tang Nano 20K (115 200 baud). --esp: cổng ESP32-S3 (baud như màn hình demo, mặc định 2 000 000).
Kết quả: data/scene/[test/]<label>/<tên>.npz, .csv, .json, .mp4
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import queue
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


# ---- hàm dùng chung (chép từ 36_record_scene.py và 27_demo_monitor.py để script tự chạy độc lập) ----
RE_HS = re.compile(r"HS N=([0-9A-F]{4}) Q=([0-9A-F]{2}) C=([0-9A-F]{8}) T=([0-9A-F]{8}) F=([0-9A-F]{8}) "
                   r"A=([0-9A-F]) S=([0-9A-F]{8}) Z=([0-9A-F]{4}) D=([0-9A-F]{2}) R=([0-9A-F]{4})")
RE_ZV = re.compile(r"ZV=([0-9A-F]{192})")
RE_SD = re.compile(r"SD E=([0-9A-F]{4}) W=([0-9A-F]{4}) K=([0-9A-F]{2})")
RE_FRAC = re.compile(r"(\d+)\s*bit\s*l")
RE_F = re.compile(r"F seq=(\d+) ts=(-?\d+) dt=(-?\d+) g=(\d+) s=(\d+) fl=(\d+) d=(\S+)")


def read_mem(path: Path) -> tuple[np.ndarray, list[str]]:
    vals, comments = [], []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("//"):
            comments.append(s)
            continue
        vals.append(int(s.split()[0], 16))
    return np.array(vals, np.int64), comments


def load_scaler(mem_dir: Path):
    pm, pi = mem_dir / "scaler_mean_q.mem", mem_dir / "scaler_inv_q.mem"
    if not (pm.exists() and pi.exists()):
        return None
    mean, _ = read_mem(pm)
    inv, com = read_mem(pi)
    mean = np.where(mean & 0x8000, mean - 0x10000, mean)          # Q5.10 có dấu 16 bit
    frac = None
    for c in com:
        m = RE_FRAC.search(c)
        if m:
            frac = int(m.group(1))
    if frac is None:                                               # thử đọc hs_params.vh cạnh đó
        for vh in (mem_dir.parent / "hs_params.vh", mem_dir / "hs_params.vh"):
            if vh.exists():
                m = re.search(r"INV_FRAC\s*=\s*(\d+)", vh.read_text(encoding="utf-8", errors="replace"))
                if m:
                    frac = int(m.group(1))
    if frac is None:
        sys.exit(f"Không đọc được số bit lẻ của 1/σ trong {pi} – thêm --inv-frac")
    if len(mean) != 48 or len(inv) != 48:
        sys.exit(f"scaler phải có 48 giá trị (đọc được {len(mean)}, {len(inv)})")
    return mean, inv, frac


def find_mem_dir(arg: str | None) -> Path:
    # bản chốt v1.0 = mô hình mới outputs_scene (bitstream hs_scene_fast); không có thì lùi về mô hình cũ
    cands = [Path(arg)] if arg else [ROOT / "outputs_scene" / "fpga" / "hs" / "mem",
                                     ROOT / "fpga_gowin" / "hs_scene_fast" / "src",
                                     ROOT / "outputs_hw" / "fpga" / "hs" / "mem",
                                     ROOT / "fpga_gowin" / "hs_system_fast" / "src",
                                     ROOT / "fpga_gowin" / "hs_system_z" / "src",
                                     ROOT / "fpga_gowin" / "hs_system" / "src"]
    for c in cands:
        c = c if c.is_absolute() else (ROOT / c)
        if (c / "scaler_mean_q.mem").exists():
            return c
    sys.exit("Không tìm thấy scaler_mean_q.mem / scaler_inv_q.mem. Chỉ đường dẫn bằng --mem-dir "
             "(thư mục mem của ĐÚNG bitstream đang nạp, vd outputs_hw/fpga/hs/mem).")



def yuv420_to_bgr(data: bytes, w: int, h: int, swap_uv: bool = False) -> np.ndarray:
    """Y w×h, rồi U (w/2)×(h/2), rồi V → ảnh BGR w×h (YCbCr BT.601 toàn dải như JPEG của OV5640)."""
    n, q = w * h, (w // 2) * (h // 2)
    y = np.frombuffer(data[:n], np.uint8).reshape(h, w).astype(np.float32)
    u = np.frombuffer(data[n:n + q], np.uint8).reshape(h // 2, w // 2).astype(np.float32) - 128.0
    v = np.frombuffer(data[n + q:n + 2 * q], np.uint8).reshape(h // 2, w // 2).astype(np.float32) - 128.0
    if swap_uv:
        u, v = v, u
    u = np.repeat(np.repeat(u, 2, 0), 2, 1)
    v = np.repeat(np.repeat(v, 2, 0), 2, 1)
    r = y + 1.402 * v
    g = y - 0.344136 * u - 0.714136 * v
    b = y + 1.772 * u
    return np.clip(np.dstack([b, g, r]) + 0.5, 0, 255).astype(np.uint8)


RE_B64 = re.compile(r"^[A-Za-z0-9+/=]+$")


def s32(v: int) -> int:
    return v - (1 << 32) if v >= 1 << 31 else v


def reader(port: str, baud: int, tag: str, q: queue.Queue, stop: threading.Event):
    import serial
    try:
        ser = serial.Serial()
        ser.port, ser.baudrate, ser.timeout = port, baud, 0.05
        if tag == "esp":
            # ESP32 (CH343, mạch tự nạp): thả DTR/RTS khi mở để không kẹt chế độ nạp, rồi nhấp EN để
            # khởi động lại vào chế độ chạy. FPGA (BL616) thì GIỮ DTR mặc định – thiếu DTR nó không gửi dữ liệu.
            ser.dtr = False
            ser.rts = False
        ser.open()
        try:
            ser.set_buffer_size(rx_size=1 << 20)             # Windows: bộ đệm nhận 1 MB
        except Exception:  # noqa: BLE001
            pass
        if tag == "esp":
            ser.rts = True
            time.sleep(0.15)
            ser.rts = False
            q.put(("info", tag, "đã reset ESP32 vào chế độ chạy – chờ camera khởi động ~3 s"))
    except Exception as e:  # noqa: BLE001
        q.put(("err", tag, str(e)))
        return
    pv = None

    def lines():
        """Đọc CẢ KHỐI byte đang chờ (không đọc từng byte như readline) rồi tách dòng: ở 50–150 KB/s,
        readline() của pyserial tốn nhiều CPU, dữ liệu dồn trong bộ đệm COM và ảnh trễ dần."""
        buf = b""
        while not stop.is_set():
            try:
                chunk = ser.read(max(1, ser.in_waiting))
            except Exception as e:  # noqa: BLE001
                q.put(("err", tag, str(e)))
                return
            if not chunk:
                continue
            buf += chunk
            *ls, buf = buf.split(b"\n")
            yield from ls

    for rawb in lines():
        raw = rawb.decode("ascii", "replace").strip()
        if not raw:
            continue
        t = time.time()
        if pv is not None:                                   # đang nhận ảnh xem trước
            if raw == "END":
                try:
                    data = base64.b64decode("".join(pv["b64"]))
                    w, h = pv["w"], pv["h"]
                    if pv.get("jpg"):                        # ảnh màu nén JPEG (firmware mới, trễ thấp)
                        import cv2
                        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                        if img is not None:
                            q.put(("pv", tag, (pv["seq"], img, w, h, False, t,
                                               {"age": pv.get("age"), "tx": (t - pv["t_hdr"]) * 1000})))
                    elif pv["color"]:
                        if len(data) >= w * h * 3 // 2:
                            q.put(("pv", tag, (pv["seq"], data[:w * h * 3 // 2], w, h, True, t)))
                    elif len(data) >= w * h:
                        img = np.frombuffer(data[:w * h], np.uint8).reshape(h, w)
                        q.put(("pv", tag, (pv["seq"], img, w, h, False, t)))
                except Exception:  # noqa: BLE001
                    pass
                pv = None
                continue
            if RE_B64.match(raw):                            # chỉ nhận dòng base64
                pv["b64"].append(raw)
                continue
            # dòng log (F seq=…) chen giữa khối ảnh: xử lý bình thường, không làm hỏng ảnh
        if raw.startswith(("PV ", "PC ", "PJ ")):
            p = raw.split()
            if len(p) in (4, 5):
                pv = {"seq": int(p[1]), "w": int(p[2]), "h": int(p[3]), "b64": [], "color": p[0] == "PC",
                      "jpg": p[0] == "PJ", "t_hdr": t, "age": int(p[4]) if len(p) == 5 else None}
            continue
        m = RE_HS.search(raw)
        if m:
            n, qs, c, tt, f, a, s, z, d, r = m.groups()
            q.put(("hs", tag, {"t": t, "N": int(n, 16), "seq": int(qs, 16), "C": int(c, 16), "T": int(tt, 16),
                               "F": s32(int(f, 16)), "A": int(a, 16), "S": int(s, 16), "Z": int(z, 16),
                               "D": int(d, 16), "R": int(r, 16)}))
            continue
        m = RE_SD.search(raw)
        if m:
            q.put(("sd", tag, {"E": int(m.group(1), 16), "W": int(m.group(2), 16), "K": int(m.group(3), 16)}))
            continue
        m = RE_F.search(raw)
        if m:
            q.put(("f", tag, {"t": t, "seq": int(m.group(1)), "g": int(m.group(4)), "s": int(m.group(5)),
                              "fl": int(m.group(6)), "d": m.group(7)}))
            continue
        q.put(("txt", tag, raw))
    ser.close()



def fpga_reader(port: str, baud: int, q: queue.Queue, stop: threading.Event):
    import serial
    try:
        ser = serial.Serial(port, baud, timeout=0.05)
    except Exception as e:  # noqa: BLE001
        q.put(("err", "fpga", str(e)))
        return
    buf = b""
    while not stop.is_set():
        try:
            buf += ser.read(max(1, ser.in_waiting))
        except Exception as e:  # noqa: BLE001
            q.put(("err", "fpga", str(e)))
            break
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            s = line.decode("ascii", errors="replace").strip()
            m = RE_SD.search(s)
            if m:
                q.put(("sd", "fpga", (int(m.group(1), 16), int(m.group(3), 16))))
                continue
            h = RE_HS.search(s)
            if not h:
                continue
            mz = RE_ZV.search(s)
            f = int(h.group(5), 16)
            f = f - (1 << 32) if f & 0x80000000 else f
            d = {"t": time.time(), "seq": int(h.group(2), 16), "f": f, "flag": int(h.group(6), 16),
                 "drop": int(h.group(9), 16), "C": int(h.group(3), 16), "z": None}
            if mz:
                hx = mz.group(1)
                z = np.array([int(hx[4 * j:4 * j + 4], 16) for j in range(48)], np.int64)
                d["z"] = np.where(z & 0x8000, z - 0x10000, z)
            q.put(("hs", "fpga", d))
    ser.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fpga", required=True, help="cổng COM của Tang Nano 20K")
    ap.add_argument("--esp", default=None, help="cổng COM của ESP32-S3 (để có hình camera)")
    ap.add_argument("--fpga-baud", type=int, default=115200)
    ap.add_argument("--esp-baud", type=int, default=2000000)
    ap.add_argument("--label", choices=["normal", "abnormal"], required=True)
    ap.add_argument("--minutes", type=float, default=5.0, help="thời gian GHI (không tính lúc xem trước / tạm dừng)")
    ap.add_argument("--name", default=None)
    ap.add_argument("--test", action="store_true", help="ghi vào data/scene/test/<label>/ – chỉ để đánh giá")
    ap.add_argument("--mem-dir", default=None, help="thư mục scaler_*_q.mem của bitstream đang nạp")
    ap.add_argument("--out", default="data/scene")
    ap.add_argument("--no-video", action="store_true", help="không lưu .mp4")
    ap.add_argument("--swap-uv", action="store_true", help="đổi U/V nếu màu da bị xanh/tím")
    a = ap.parse_args()
    try:
        import cv2
        import serial  # noqa: F401
    except ImportError:
        sys.exit("Cần: pip install pyserial opencv-python")

    mem_dir = find_mem_dir(a.mem_dir)
    mean_q, inv_q, inv_frac = load_scaler(mem_dir)
    sub = Path(a.out) / ("test" if a.test else "") / a.label
    out_dir = sub if sub.is_absolute() else ROOT / sub
    out_dir.mkdir(parents=True, exist_ok=True)
    name = a.name or datetime.now().strftime("%Y%m%d_%H%M%S")
    npz_path = out_dir / f"{name}.npz"
    if npz_path.exists():
        sys.exit(f"Đã có {npz_path} – đổi --name")

    q: queue.Queue = queue.Queue()
    stop = threading.Event()
    ths = [threading.Thread(target=fpga_reader, args=(a.fpga, a.fpga_baud, q, stop), daemon=True)]
    if a.esp:
        ths.append(threading.Thread(target=reader, args=(a.esp, a.esp_baud, "esp", q, stop), daemon=True))
    else:
        print("! Không có --esp: không có hình camera (vẫn ghi được đặc trưng).")
    for t in ths:
        t.start()

    print(f"Scaler: {mem_dir} · lưu vào {out_dir / name}.*")
    print("XEM TRƯỚC: chỉnh camera cho khung hình giống lúc demo. SPACE = bắt đầu ghi, q = kết thúc & lưu, ESC = bỏ.")
    hint = ("CHI DI LAI BINH THUONG" if a.label == "normal" else "DIEN HANH VI BAT THUONG (chay, duoi, nga...)")

    recording, rec_time, t_last = False, 0.0, time.time()
    zs, gs, sats, fq, flag, seq, ts, drops = [], [], [], [], [], [], [], []
    preview, pv_seq, mhz, sd_e, n_noz, last = None, -1, None, None, 0, None
    grid, vw, saved, quit_nosave = True, None, False, False
    W, H = 980, 540
    try:
        while True:
            now = time.time()
            if recording:
                rec_time += now - t_last
            t_last = now
            if rec_time >= a.minutes * 60:
                print("Đủ thời gian ghi.")
                break
            evs = []
            try:
                evs.append(q.get(timeout=0.03))
                while len(evs) < 1000:
                    evs.append(q.get_nowait())
            except queue.Empty:
                pass
            for kind, tag, d in evs:
                if kind == "err":
                    print(f"[{tag}] LỖI cổng: {d}")
                elif kind == "info":
                    print(f"[{tag}] {d}")
                elif kind == "sd":
                    sd_e, mhz = d
                    print(f"[fpga] SDRAM {'OK' if sd_e == 0 else f'LỖI ({sd_e} từ sai)'} · {mhz} MHz")
                elif kind == "hs":
                    last = d
                    if d["z"] is None:
                        n_noz += 1
                        if n_noz == 20:
                            print("! FPGA không in ZV= (48 z): nạp bitstream có DUMP_Z = 1 (hs_system_z / hs_system_fast --dump-z)")
                        continue
                    if not recording:
                        continue
                    z = d["z"]
                    sat = bool(np.any((z >= 32767) | (z <= -32768)))
                    g = np.clip(np.rint(mean_q + z * float(1 << inv_frac) / inv_q), -32768, 32767).astype(np.int64)
                    zs.append(z); gs.append(g); sats.append(sat); fq.append(d["f"]); flag.append(d["flag"])
                    seq.append(d["seq"]); ts.append(rec_time); drops.append(d["drop"])
                elif kind == "pv":
                    pv_seq, img, w, h, is_color = d[:5]
                    preview = yuv420_to_bgr(img, w, h, a.swap_uv) if is_color else img
                    if preview is not None and preview.ndim == 2:
                        preview = cv2.cvtColor(preview, cv2.COLOR_GRAY2BGR)
                    if recording and vw is not None and preview is not None:
                        vw.write(cv2.resize(preview, (640, 480), interpolation=cv2.INTER_LINEAR))

            # ---------------------------------------------------------------- vẽ
            cv = np.full((H, W, 3), 245, np.uint8)
            if preview is not None:
                big = cv2.resize(preview, (640, 480), interpolation=cv2.INTER_LANCZOS4)
                if grid:                                          # 4×4 ô = đúng 16 ô đặc trưng (40×30 điểm ảnh gốc)
                    for i in range(1, 4):
                        cv2.line(big, (i * 160, 0), (i * 160, 479), (0, 255, 255), 1)
                        cv2.line(big, (0, i * 120), (639, i * 120), (0, 255, 255), 1)
                cv[30:510, 20:660] = big
            else:
                cv2.putText(cv, "chua co anh camera" + ("" if a.esp else " (them --esp COMx)"), (150, 270),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (90, 90, 90), 2)
            col = (0, 0, 220) if recording else (150, 150, 150)
            cv2.rectangle(cv, (16, 26), (664, 514), col, 4)
            if recording:
                cv2.circle(cv, (40, 52), 10, (0, 0, 255), -1)
                cv2.putText(cv, "REC", (58, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            x0, y = 685, 50
            rows = [("DANG GHI" if recording else "XEM TRUOC (SPACE de ghi)", (0, 0, 200) if recording else (60, 60, 60), 0.62, 2),
                    (f"nhan: {a.label}{'  (test)' if a.test else ''}", (30, 30, 30), 0.55, 1),
                    (hint, (30, 30, 30), 0.45, 1),
                    (f"da ghi: {rec_time:5.0f} s / {a.minutes * 60:.0f} s", (30, 30, 30), 0.55, 1),
                    (f"so cap: {len(zs)}  ({len(zs) / max(rec_time, 1e-6):.1f} cap/s)", (30, 30, 30), 0.55, 1)]
            if zs:
                fr, sr = float(np.mean(flag)), float(np.mean(sats))
                rows += [(f"mo hinh cu gan co: {fr:.0%}", (30, 30, 30), 0.55, 1),
                         (f"bao hoa: {sr:.1%}" + ("  -> dat cam XA hon" if sr > 0.05 else ""),
                          (0, 0, 200) if sr > 0.05 else (30, 30, 30), 0.55, 1)]
            if last is not None:
                rows += [(f"f_q hien tai: {last['f']}", (30, 30, 30), 0.5, 1),
                         (f"co FPGA: {'BAT THUONG' if last['flag'] else 'binh thuong'}",
                          (0, 0, 200) if last["flag"] else (40, 140, 40), 0.55, 1)]
            if mhz:
                rows.append((f"FPGA {mhz} MHz, SDRAM {'OK' if sd_e == 0 else 'LOI'}", (30, 30, 30), 0.5, 1))
            rows += [("", (0, 0, 0), 0.4, 1), ("SPACE ghi/dung  g luoi  q luu  ESC bo", (100, 100, 100), 0.45, 1),
                     ("Can chinh: camera cao, co dinh, nhin cheo", (100, 100, 100), 0.45, 1),
                     ("xuong loi di; nguoi chiem ~1-2 o luoi.", (100, 100, 100), 0.45, 1)]
            for s, c, sc, th in rows:
                cv2.putText(cv, s, (x0, y), cv2.FONT_HERSHEY_SIMPLEX, sc, c, th)
                y += 30
            cv2.imshow("Ghi du lieu canh that - DATN", cv)
            k = cv2.waitKey(1) & 0xFF
            if k == ord(" "):
                recording = not recording
                if recording and vw is None and not a.no_video:
                    vw = cv2.VideoWriter(str(out_dir / f"{name}.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 12.5, (640, 480))
                print("▶ GHI" if recording else "⏸ TẠM DỪNG")
            elif k == ord("g"):
                grid = not grid
            elif k == ord("q"):
                break
            elif k == 27:
                quit_nosave = True
                break
    except KeyboardInterrupt:
        print("\nDừng.")
    finally:
        stop.set()
        if vw is not None:
            vw.release()
        cv2.destroyAllWindows()

    if quit_nosave or not zs:
        (out_dir / f"{name}.mp4").unlink(missing_ok=True)
        sys.exit("Không lưu (ESC)." if quit_nosave else
                 "Không có cặp nào được ghi (chưa bấm SPACE? FPGA có in ZV=?).")
    with open(out_dir / f"{name}.csv", "w", newline="", encoding="utf-8") as fc:
        w = csv.writer(fc)
        w.writerow(["t_s", "seq", "f_q", "flag", "sat"] + [f"g{i}" for i in range(48)])
        for i in range(len(zs)):
            w.writerow([f"{ts[i]:.3f}", seq[i], fq[i], flag[i], int(sats[i])] + gs[i].tolist())
    np.savez_compressed(npz_path, Xq=np.array(gs, np.int16), zq=np.array(zs, np.int16), sat=np.array(sats),
                        f_q=np.array(fq, np.int64), flag=np.array(flag, np.uint8), seq=np.array(seq, np.int32),
                        t=np.array(ts, np.float64), label=a.label, test=a.test)
    meta = {"label": a.label, "test": a.test, "pairs": len(zs), "seconds": rec_time,
            "pairs_per_s": len(zs) / max(rec_time, 1e-6), "flag_rate_current_model": float(np.mean(flag)),
            "saturated_pairs": int(np.sum(sats)), "mem_dir": str(mem_dir), "inv_frac": inv_frac,
            "fpga_port": a.fpga, "esp_port": a.esp, "clock_mhz": mhz, "video": None if a.no_video else f"{name}.mp4",
            "recorded": datetime.now().isoformat(timespec="seconds")}
    npz_path.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    saved = True
    print(f"\nĐã lưu {len(zs)} cặp ({rec_time:.0f} s) → {npz_path}" + ("" if a.no_video else " (+ .mp4)"))
    print(f"  Mô hình đang nạp gắn cờ {meta['flag_rate_current_model']:.1%} "
          f"({'tỉ lệ báo giả' if a.label == 'normal' else 'tỉ lệ phát hiện'})")
    if meta["saturated_pairs"] / len(zs) > 0.05:
        print("  ! Hơn 5 % cặp bão hòa – người quá gần camera; đặt camera xa / cao hơn rồi ghi lại.")
    print("Tiếp theo: ghi thêm lượt khác, hoặc bấm ▶ Train lại ở tab 7 của launcher")
    return saved


if __name__ == "__main__":
    main()
