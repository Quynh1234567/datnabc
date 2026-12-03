#!/usr/bin/env python3
"""CẬP NHẬT LAUNCHER (DEMO1_LAUNCHER.bat) CHO BẢN CHỐT v1.0: 63 MHz, mô hình mới 114 SV (outputs_scene).

Sửa tại chỗ, có lưu bản cũ (*.truoc_v1.bak) – chỉ đổi giá trị mặc định, không đổi giao diện:
  1. Màn hình demo (script có 'mhz = 54.0'): tần số mặc định 63 MHz khi lỡ dòng "SD … K=…"
     → không còn hiện nhầm 54 MHz / 57,7 ms.
  2. Màn hình demo: mốc ESP32 899,9 ms (chỉ HS) → 901,4 ms (toàn chuỗi HS + FEAT + OC-SVM, đo 14/11, 114 SV).
  3. Tab "7. Ghi dữ liệu": gọi 42_record_scene_view.py (có hình camera), như 43_patch_launcher.py.
     42_record_scene_view.py mới tự dùng scaler của mô hình mới (outputs_scene) nếu có.

    python scripts/45_cap_nhat_launcher.py            # cập nhật
    python scripts/45_cap_nhat_launcher.py --undo     # trả lại các file cũ
"""
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BAK = ".truoc_v1.bak"


def backup(p: Path):
    b = p.with_name(p.name + BAK)
    if not b.exists():
        shutil.copy(p, b)


def main():
    if "--undo" in sys.argv:
        n = 0
        for b in HERE.glob("*" + BAK):
            shutil.copy(b, HERE / b.name[:-len(BAK)])
            n += 1
        print(f"Đã trả lại {n} file từ bản *{BAK}")
        return
    done = []
    for p in sorted(HERE.glob("*.py")):
        if p.name in (Path(__file__).name, "42_record_scene_view.py"):
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        t2 = t
        t2 = re.sub(r"^(\s*)mhz = 54\.0\b", r"\1mhz = 63.0                                   # (v1.0) bản chốt chạy 63 MHz",
                    t2, flags=re.M)
        t2 = re.sub(r'("--cpu-ms", type=float, default=)899\.9', r"\g<1>901.4", t2)
        t2 = t2.replace("mặc định 899,9 ms: C số nguyên, SRAM, đo 31/10",
                        "mặc định 901,4 ms: toàn chuỗi HS + FEAT + OC-SVM, C số nguyên, SRAM, đo 14/11")
        if t2 != t:
            backup(p)
            p.write_text(t2, encoding="utf-8")
            done.append(p.name)
    print("Màn hình demo: " + (", ".join(done) + " → 63 MHz mặc định, mốc ESP32 901,4 ms" if done
                               else "không thấy 'mhz = 54.0' (có thể đã sửa rồi)"))

    la = HERE / "demo1_launcher.py"
    if not la.exists():
        sys.exit(f"Không thấy {la}")
    if not (HERE / "42_record_scene_view.py").exists():
        sys.exit("Chép 42_record_scene_view.py vào scripts/ trước")
    t = la.read_text(encoding="utf-8")
    if "42_record_scene_view.py" in t:
        print("Tab 7: đã dùng 42_record_scene_view.py")
        return
    a = t.find("    def record(self")
    if a < 0:
        sys.exit("Không tìm thấy hàm record() trong demo1_launcher.py – gửi file này để sửa tay")
    b = t.find("\n    def ", a + 10)
    b = len(t) if b < 0 else b
    new = ('    def record(self, label, test):\n'
           '        # (v1.0) ghi dữ liệu có hình camera: cần cả cổng FPGA và cổng ESP32\n'
           '        if not self._need(("fpga_port", "esp_port")):\n'
           '            return\n'
           '        args = [str(ROOT / "scripts" / "42_record_scene_view.py"), "--fpga", self.port("fpga_port"),\n'
           '                "--esp", self.port("esp_port"), "--esp-baud", self.vars["esp_baud"].get() or "2000000",\n'
           '                "--label", label, "--minutes", self.vars["rec_minutes"].get() or "10"] + (["--test"] if test else [])\n'
           '        self.run([PY] + args, f"Ghi dữ liệu có hình ({label}{\', Test\' if test else \'\'}) – SPACE ghi, q lưu, ESC bỏ")\n')
    backup(la)
    la.write_text(t[:a] + new + t[b:], encoding="utf-8")
    print("Tab 7: nút ghi dữ liệu → 42_record_scene_view.py (có hình, scaler mô hình mới)")


if __name__ == "__main__":
    main()
