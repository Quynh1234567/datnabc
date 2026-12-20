"""Bảng 3-14: so sánh trước / sau khi khóa phơi sáng từ hai lần chạy 27_demo_monitor.py.

    python scripts/50_exposure_ab.py outputs_hw/demo_runs/<lần trước khóa> outputs_hw/demo_runs/<lần sau khóa>

Mỗi đối số là thư mục lần chạy (chứa fpga_results.csv) hoặc chính file CSV.
Cờ = cờ A do FPGA gửi. Cảnh báo = cờ qua bộ lọc 5/7 của màn hình demo (smooth_flags, 44_test_scene_model.py)."""
import importlib.util
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("t44", ROOT / "scripts" / "44_test_scene_model.py")
t44 = importlib.util.module_from_spec(_s); _s.loader.exec_module(t44)


def load(p):
    p = Path(p)
    p = p / "fpga_results.csv" if p.is_dir() else p
    d = np.genfromtxt(p, delimiter=",", names=True, dtype=None, encoding="utf-8")
    # dòng trong 1 s đầu có thể là dòng cũ còn trong bộ đệm cổng COM từ trước lúc mở script
    d = d[d["pc_time"] >= d["pc_time"][0] + 1.0]
    assert d.size > 10, f"{p}: quá ít kết quả ({d.size})"
    rate = (d.size - 1) / (d["pc_time"][-1] - d["pc_time"][0])
    if abs(rate - 12.5) > 0.6:
        print(f"  CẢNH BÁO {p.parent.name}: {rate:.2f} kết quả/s, khác 12,5 → lần đo này không đạt, đừng điền bảng")
    return p, d


def stats(d):
    a = d["A"].astype(int)
    alarm = t44.smooth_flags(a)
    onsets = int(np.sum(np.r_[alarm[0] > 0, np.diff(alarm.astype(int)) > 0]))
    return dict(n=d.size, dropped=int(np.count_nonzero(d["D"])),
                std=float(np.std(d["f_q"].astype(float) / 2**30, ddof=1)), flag=float(a.mean()),
                onsets=onsets, minutes=float(d["pc_time"][-1] - d["pc_time"][0]) / 60,
                tc=sorted(set((d["T"] - d["C"]).astype(int).tolist())))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    rows = []
    for name, arg in (("Trước khi khóa", sys.argv[1]), ("Sau khi khóa", sys.argv[2])):
        p, d = load(arg)
        s = stats(d)
        rows.append((name, s))
        print(f"{name}: {p}")
        print(f"  thời gian {s['minutes']:.2f} phút · T − C = {s['tc']} · số dòng có D ≠ 0: {s['dropped']}")
    f = lambda x: f"{x:.4f}".replace(".", ",")
    print("\n| Chỉ số | Trước khi khóa phơi sáng | Sau khi khóa phơi sáng |\n|---|---|---|")
    print(f"| Số cặp khung đo | {rows[0][1]['n']} | {rows[1][1]['n']} |")
    print(f"| Độ lệch chuẩn của f_q / 2³⁰ | {f(rows[0][1]['std'])} | {f(rows[1][1]['std'])} |")
    print(f"| Tỉ lệ cặp có cờ FPGA | {rows[0][1]['flag']*100:.1f} % | {rows[1][1]['flag']*100:.1f} % |".replace(".", ","))
    print(f"| Số lần cảnh báo sau bộ lọc 5/7 | {rows[0][1]['onsets']} | {rows[1][1]['onsets']} |")