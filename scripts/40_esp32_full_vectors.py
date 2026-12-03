#!/usr/bin/env python3
"""SINH VÉC-TƠ CHO firmware/esp32_full_bench – đo TOÀN BỘ chuỗi trên ESP32-S3 để so với FPGA.

Chuỗi FPGA thực hiện: DERIV → HS_ITER (64 vòng) → FEAT (48 z) → OC-SVM (f_q, cờ).
Firmware esp32_full_bench chạy ĐÚNG chuỗi đó bằng số nguyên trên ESP32-S3, khớp từng bit, và đo từng khối
lẫn cả chuỗi. Script này sinh 2 file header:

  main/test_vectors.h    ảnh, u, v, z Golden của một ca IITB    (gọi lại 23_hs_cpu_bench.py --esp32-header)
  main/ocsvm_vectors.h   mô hình OC-SVM ĐANG NẠP TRÊN FPGA (rtl/build: ocsvm_params.vh, sv_lanes.mem,
                         alpha.mem, exp_lut.mem) + f_q, cờ Golden của ca đó + 50 véc-tơ test_input.mem
                         kèm điểm Golden (để kiểm OC-SVM ở cả mẫu bình thường lẫn bất thường)

Trước khi ghi, script tự kiểm: tính lại f_q bằng Python số nguyên từ đúng dữ liệu sẽ ghi vào header và so với
Golden; nếu có gcc thì biên dịch ocsvm_q.c + hs_core.c trên PC và chạy thử cùng véc-tơ.

    python scripts/40_esp32_full_vectors.py --config configs/hw.yaml
    python scripts/40_esp32_full_vectors.py --config configs/scene.yaml --build rtl/build_scene    # mô hình mới
    cd firmware/esp32_full_bench && idf.py set-target esp32s3 && idf.py build flash monitor
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ocsvm_fpga.config import load_config, resolve_path  # noqa: E402

FW = ROOT / "firmware" / "esp32_full_bench" / "main"


def vh(path: Path) -> dict:
    t = path.read_text(encoding="utf-8", errors="ignore")
    out = {m.group(1): int(m.group(2)) for m in re.finditer(r"localparam\s+integer\s+(\w+)\s*=\s*(-?\d+)", t)}
    for m in re.finditer(r"localparam\s+signed\s*\[[^\]]+\]\s*(\w+)\s*=\s*(-?)\d+'sd(\d+)", t):
        out[m.group(1)] = -int(m.group(3)) if m.group(2) else int(m.group(3))
    return out


def mem(path: Path, bits: int | None = None) -> list[int]:
    vals = []
    for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = ln.split("//")[0].strip()
        if not s:
            continue
        v = int(s, 16)
        if bits and v >= 1 << (bits - 1):
            v -= 1 << bits
        vals.append(v)
    return vals


def decision(x, sv, alpha, lut, p) -> int:
    acc = 0
    for i in range(p["N_SV"]):
        s = sv[i * p["DIM"]:(i + 1) * p["DIM"]]
        dist = sum((a - b) * (a - b) for a, b in zip(x, s))
        idx = (dist * p["GAMMA_Q"]) >> p["LUT_SHIFT"]
        acc += alpha[i] * (lut[idx] if idx < p["LUT_SIZE"] else 0)
    return acc - p["RHO_Q"]


def anomaly(f, p) -> int:
    return int(abs(f) > p["THR_Q"]) if p.get("DECISION_MODE", 0) == 1 else int(f < p["THR_Q"])


def c_arr(name, ctype, vals, per=12) -> str:
    rows = [", ".join(str(v) for v in vals[i:i + per]) for i in range(0, len(vals), per)]
    return f"static const {ctype} {name}[{len(vals)}] = {{\n    " + ",\n    ".join(rows) + "\n};\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="configs/hw.yaml")
    ap.add_argument("--build", default="rtl/build", help="thư mục mô hình OC-SVM đang nạp trên FPGA")
    ap.add_argument("--case-index", type=int, default=1, help="ca IITB (mặc định 1 = case_01, giống mô phỏng)")
    ap.add_argument("--n-test", type=int, default=50, help="số véc-tơ test_input.mem đưa vào (0 = bỏ)")
    ap.add_argument("--cc", default=None, help="trình biên dịch C để kiểm trên PC (mặc định gcc/clang nếu có)")
    a = ap.parse_args()

    cfg = load_config(a.config)
    out = resolve_path(cfg.project.output_dir)
    hs_dir = out / "fpga" / "hs"
    bdir = ROOT / a.build
    FW.mkdir(parents=True, exist_ok=True)

    # 1) test_vectors.h – ảnh, u, v, z Golden (dùng lại 23_hs_cpu_bench.py)
    cmd = [sys.executable, str(ROOT / "scripts" / "23_hs_cpu_bench.py"), "--config", a.config,
           "--esp32-header", str(FW / "test_vectors.h"), "--case-index", str(a.case_index)]
    print(">>> " + " ".join(cmd))
    if subprocess.run(cmd, cwd=ROOT).returncode != 0:
        sys.exit("23_hs_cpu_bench.py lỗi – xem ở trên")
    tv = (FW / "test_vectors.h").read_text(encoding="utf-8")
    case = re.search(r'#define TV_CASE "(\w+)"', tv).group(1)

    # 2) mô hình OC-SVM trên FPGA
    need = [bdir / f for f in ("ocsvm_params.vh", "sv_lanes.mem", "alpha.mem", "exp_lut.mem")] + \
        [hs_dir / case / "feat_z.mem", hs_dir / case / "expected.txt"]
    miss = [str(f) for f in need if not f.exists()]
    if miss:
        sys.exit("Thiếu:\n  " + "\n  ".join(miss) + "\n→ chạy 04_export_fpga.py rồi 15_export_rtl.py --lanes 8")
    p = vh(bdir / "ocsvm_params.vh")
    for k in ("N_SV", "DIM", "DATA_W", "GAMMA_Q", "LUT_SHIFT", "LUT_SIZE", "RHO_Q", "THR_Q"):
        if k not in p:
            sys.exit(f"Không đọc được {k} trong {bdir / 'ocsvm_params.vh'}")
    nsv, dim, dw = p["N_SV"], p["DIM"], p["DATA_W"]
    words = mem(bdir / "sv_lanes.mem")
    G = len(words) // nsv
    P = dim // G
    sv = []
    for i in range(nsv):
        for g in range(G):
            w = words[i * G + g]
            for lane in range(P):
                v = (w >> (lane * dw)) & ((1 << dw) - 1)
                sv.append(v - (1 << dw) if v >= 1 << (dw - 1) else v)
    alpha = mem(bdir / "alpha.mem", 16)
    lut = mem(bdir / "exp_lut.mem")
    if len(sv) != nsv * dim or len(alpha) != nsv or len(lut) != p["LUT_SIZE"]:
        sys.exit(f"Kích thước không khớp: sv {len(sv)}/{nsv * dim}, alpha {len(alpha)}/{nsv}, lut {len(lut)}")

    # 3) Golden của ca + 50 véc-tơ test
    z = mem(hs_dir / case / "feat_z.mem", 16)
    et = (hs_dir / case / "expected.txt").read_text()
    exp_f = int(re.search(r"f_q\s+(-?\d+)", et).group(1))
    exp_a = int(re.search(r"anomaly\s+(-?\d+)", et).group(1))
    tin, tsc = [], []
    if a.n_test and (bdir / "test_input.mem").exists() and (bdir / "test_expected_score.mem").exists():
        aw = p.get("ACC_W", 48)
        xi = mem(bdir / "test_input.mem", 16)
        sc = mem(bdir / "test_expected_score.mem", aw)
        n = min(a.n_test, len(sc), len(xi) // dim)
        tin, tsc = xi[:n * dim], sc[:n]

    # 4) tự kiểm bằng Python số nguyên
    f = decision(z, sv, alpha, lut, p)
    ok_case = f == exp_f and anomaly(f, p) == exp_a
    bad = [k for k in range(len(tsc)) if decision(tin[k * dim:(k + 1) * dim], sv, alpha, lut, p) != tsc[k]]
    nz = sum(1 for k in range(len(tsc)) if tsc[k] != -p["RHO_Q"])
    print(f"Kiểm Python: ca {case} f_q {f} (Golden {exp_f}) cờ {anomaly(f, p)} (Golden {exp_a}) → "
          f"{'KHỚP' if ok_case else 'SAI'}; {len(tsc) - len(bad)}/{len(tsc)} véc-tơ test khớp "
          f"({nz} véc-tơ có kernel ≠ 0)")
    if not ok_case or bad:
        sys.exit("Dữ liệu OC-SVM không khớp Golden – kiểm tra --build có đúng mô hình với outputs_hw/fpga/hs không")

    # 5) ghi ocsvm_vectors.h
    h = ["/* ocsvm_vectors.h - sinh tu dong boi scripts/40_esp32_full_vectors.py, KHONG sua tay.",
         f" * Mo hinh OC-SVM dang nap tren FPGA ({a.build}), ca {case}. */", "#pragma once", "#include <stdint.h>", "",
         f"#define OV_N_SV {nsv}", f"#define OV_DIM {dim}", f"#define OV_LUT_SIZE {p['LUT_SIZE']}",
         f"#define OV_LUT_SHIFT {p['LUT_SHIFT']}", f"#define OV_MODE {p.get('DECISION_MODE', 0)}",
         f"#define OV_GAMMA_Q {p['GAMMA_Q']}LL", f"#define OV_RHO_Q {p['RHO_Q']}LL", f"#define OV_THR_Q {p['THR_Q']}LL",
         f"#define OV_P_LANES {P}", f"#define OV_CASE_F {exp_f}LL", f"#define OV_CASE_A {exp_a}",
         f"#define OV_N_TEST {len(tsc)}", "",
         c_arr("OV_SV", "int16_t", sv), c_arr("OV_ALPHA", "int16_t", alpha), c_arr("OV_LUT", "uint16_t", lut)]
    if tsc:
        h += [c_arr("OV_TEST_X", "int16_t", tin), c_arr("OV_TEST_F", "int64_t", [f"{v}LL" for v in tsc], 4)]
    else:
        h += ["static const int16_t OV_TEST_X[1] = {0};", "static const int64_t OV_TEST_F[1] = {0};"]
    (FW / "ocsvm_vectors.h").write_text("\n".join(h) + "\n", encoding="utf-8")
    print(f"Đã ghi {FW / 'ocsvm_vectors.h'}: {nsv} SV × {dim}, {len(tsc)} véc-tơ test")

    # 6) kiểm C trên PC (tuỳ chọn)
    cc = a.cc or shutil.which("gcc") or shutil.which("clang")
    if not cc:
        print("Không có gcc/clang – bỏ qua kiểm C trên PC (ESP32 vẫn tự kiểm khi chạy)")
        return
    with tempfile.TemporaryDirectory() as td:
        exe = Path(td) / "pc_check.exe"
        r = subprocess.run([cc, "-O2", "-I", str(FW), str(FW / "pc_check.c"), str(FW / "hs_core.c"),
                            str(FW / "ocsvm_q.c"), "-o", str(exe)], capture_output=True, text=True)
        if r.returncode != 0:
            print("Biên dịch kiểm PC lỗi (không ảnh hưởng firmware):\n" + r.stderr[-1500:])
            return
        r = subprocess.run([str(exe)], capture_output=True, text=True)
        print(r.stdout.strip())


if __name__ == "__main__":
    main()
