#!/usr/bin/env python3
"""SỬA demo1_launcher.py ĐỂ TAB "7. Ghi dữ liệu" DÙNG 42_record_scene_view.py (có hình camera trực tiếp).

Chỉ đổi hàm record() của launcher: gọi 42_record_scene_view.py thay cho script ghi cũ, truyền thêm
cổng ESP32 và baud ESP32 đang chọn trên launcher. Các tab khác giữ nguyên.
Trước khi sửa, lưu bản cũ thành scripts/demo1_launcher_truoc_42.py.bak (khôi phục: đổi tên lại).

    python scripts/43_patch_launcher.py            # sửa
    python scripts/43_patch_launcher.py --undo     # trả lại bản cũ
"""
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAUNCHER = HERE / "demo1_launcher.py"
BAK = HERE / "demo1_launcher_truoc_42.py.bak"


def main():
    if "--undo" in sys.argv:
        if not BAK.exists():
            sys.exit(f"Không có {BAK}")
        shutil.copy(BAK, LAUNCHER)
        print(f"Đã trả lại bản cũ từ {BAK.name}")
        return
    if not LAUNCHER.exists():
        sys.exit(f"Không thấy {LAUNCHER}")
    if not (HERE / "42_record_scene_view.py").exists():
        sys.exit("Chép 42_record_scene_view.py vào scripts/ trước")
    t = LAUNCHER.read_text(encoding="utf-8")
    if "42_record_scene_view.py" in t:
        print("Launcher đã dùng 42_record_scene_view.py – không cần sửa.")
        return
    a = t.find("    def record(self")
    if a < 0:
        sys.exit("Không tìm thấy hàm record() trong demo1_launcher.py – gửi file này để sửa tay")
    b = t.find("\n    def ", a + 10)
    b = len(t) if b < 0 else b
    old = t[a:b]
    m = re.search(r'"(\d+_record_scene\w*\.py)"', old)
    if not m:
        sys.exit("Hàm record() không gọi script *_record_scene*.py – gửi file demo1_launcher.py để sửa tay")
    new = ('    def record(self, label, test):\n'
           '        # (43_patch_launcher.py) ghi dữ liệu có hình camera: cần cả cổng FPGA và cổng ESP32\n'
           '        if not self._need(("fpga_port", "esp_port")):\n'
           '            return\n'
           '        args = [str(ROOT / "scripts" / "42_record_scene_view.py"), "--fpga", self.port("fpga_port"),\n'
           '                "--esp", self.port("esp_port"), "--esp-baud", self.vars["esp_baud"].get() or "2000000",\n'
           '                "--label", label, "--minutes", self.vars["rec_minutes"].get() or "10"] + (["--test"] if test else [])\n'
           '        self.run([PY] + args, f"Ghi dữ liệu có hình ({label}{\', Test\' if test else \'\'}) – SPACE ghi, q lưu, ESC bỏ")\n')
    t2 = t[:a] + new + t[b:]
    t2 = t2.replace("đọc 48 z từ cổng FPGA.", "đọc 48 z từ FPGA, hình camera từ ESP32 (SPACE bắt đầu ghi).")
    shutil.copy(LAUNCHER, BAK)
    LAUNCHER.write_text(t2, encoding="utf-8")
    print(f"Đã sửa {LAUNCHER.name}: tab 7 gọi 42_record_scene_view.py thay cho {m.group(1)} "
          f"(bản cũ lưu ở {BAK.name}). Mở lại launcher để dùng.")


if __name__ == "__main__":
    main()
