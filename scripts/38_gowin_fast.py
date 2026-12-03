#!/usr/bin/env python3
"""DỰNG PROJECT GOWIN BẢN TẦN SỐ CAO (63 hoặc 64,8 MHz) – giữ nguyên project 54 MHz cũ.

Bản RTL tối ưu nằm ở rtl_fast/ (chỉ 4 file khác bản gốc, mọi file khác lấy từ rtl/src như cũ):
    rtl_fast/hs/hs_iter.v        đọc bộ đệm hàng qua thanh ghi, tách P2 và P6, đếm địa chỉ thay nhân y·160
    rtl_fast/hs/hs_deriv.v       chốt cột đọc bộ đệm vào thanh ghi; tách tầng B (|I|, bình phương → D16, tử số)
    rtl_fast/sys/hs_pll.v        hệ số rPLL theo tham số
    rtl_fast/sys/hs_system_top.v chọn hệ số rPLL theo CLK_HZ (54 / 63 / 64,8 MHz)
Kết quả số học khớp từng bit bản gốc (mô phỏng iter1, iter64, deriv, toàn hệ thống).

    python scripts/38_gowin_fast.py --config configs/hw.yaml --dump-z                 # 63 MHz → fpga_gowin/hs_system_fast
    python scripts/38_gowin_fast.py --config configs/hw.yaml --dump-z --clk 64.8       # 64,8 MHz
    python scripts/38_gowin_fast.py --config configs/scene.yaml --build rtl/build_scene --dump-z --out fpga_gowin/hs_scene_fast

Cách làm: gọi 26_gowin_system.py (bản 54 MHz) vào thư mục --out, rồi chép đè 4 file của rtl_fast/
và đổi CLK_HZ trong hs_demo_top.v. Không sửa rtl/src, không đụng các project Gowin đang có.
Giới hạn: bộ điều khiển SDRAM (third_party/sdram.v) chỉ hỗ trợ tối đa 66,7 MHz → chỉ cho 63 / 64,8 MHz.
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAST = ROOT / "rtl_fast"
FILES = {"hs_iter.v": "hs", "hs_deriv.v": "hs", "hs_pll.v": "sys", "hs_system_top.v": "sys"}
CLK = {63.0: 63_000_000, 64.8: 64_800_000}
CYCLES_64 = 3_117_133            # chu kỳ HS 64 vòng / cặp đo trong mô phỏng toàn hệ thống (bản cũ 3 116 862)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="configs/hw.yaml")
    ap.add_argument("--set", nargs="*", default=[])
    ap.add_argument("--clk", type=float, choices=sorted(CLK), default=63.0, help="MHz")
    ap.add_argument("--out", default="fpga_gowin/hs_system_fast")
    ap.add_argument("--build", default="rtl/build")
    ap.add_argument("--cases", default=None)
    ap.add_argument("--dump-z", action="store_true", help="in thêm 48 z mỗi kết quả (cần cho 36_record_scene.py)")
    a = ap.parse_args()

    for f, sub in FILES.items():
        if not (FAST / sub / f).exists():
            sys.exit(f"Thiếu {FAST / sub / f} – giải nén rtl_fast.zip vào thư mục project")
    out = Path(a.out)
    if out.resolve().name in ("hs_system", "hs_system_z"):
        sys.exit("--out phải là thư mục MỚI để giữ nguyên project 54 MHz (vd fpga_gowin/hs_system_fast)")

    cmd = [sys.executable, str(ROOT / "scripts" / "26_gowin_system.py"), "--config", a.config, "--clk", "54",
           "--out", str(out), "--build", a.build] + (["--set", *a.set] if a.set else []) + \
          (["--cases", a.cases] if a.cases else []) + (["--dump-z"] if a.dump_z else [])
    print(">>> " + " ".join(cmd))
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        sys.exit("26_gowin_system.py lỗi – xem thông báo ở trên")

    src = (ROOT / out / "src") if not out.is_absolute() else out / "src"
    for f, sub in FILES.items():
        shutil.copy(FAST / sub / f, src / f)
    top = src / "hs_demo_top.v"
    t = top.read_text(encoding="utf-8")
    t2, n = re.subn(r"\.CLK_HZ\(\d+\)", f".CLK_HZ({CLK[a.clk]})", t)
    if n != 1:
        sys.exit(f"Không tìm thấy .CLK_HZ(...) trong {top}")
    top.write_text(t2, encoding="utf-8")
    ms = CYCLES_64 / CLK[a.clk] * 1e3
    print(f"\nProject {a.clk:g} MHz → {src.parent}")
    print(f"  Đã thay {', '.join(FILES)} bằng bản rtl_fast; CLK_HZ = {CLK[a.clk]}")
    print(f"  HS 64 vòng ước tính ≈ {ms:.1f} ms / cặp (bản 54 MHz: 57,72 ms)")
    print("Tiếp theo trong Gowin: Synthesize → Place & Route → xem Timing Analysis Report:")
    print(f"  Max Frequency của clk hệ thống phải ≥ {a.clk:g} MHz và không có setup/hold vi phạm.")
    print("  Nạp board → dòng khởi động phải là 'SD E=0000 … K=" + f"{int(a.clk):02X}" + "' (K = MHz, hex).")


if __name__ == "__main__":
    main()
