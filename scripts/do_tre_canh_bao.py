"""Độ trễ từ lúc sự kiện bất thường bắt đầu (theo nhãn) đến lúc cảnh báo 5/7 bật, đọc pairs.csv của 34_fpga_replay."""
import sys
from pathlib import Path
import pandas as pd

FPS = 25.0                                    # video IITB-Corridor
runs = sorted(Path("outputs_scene/replay").glob("*/pairs.csv"))
f = Path(sys.argv[1]) if len(sys.argv) > 1 else runs[-1]
d = pd.read_csv(f)
d = d[d.true_label >= 0].reset_index(drop=True)
print("File:", f, "|", len(d), "cặp")
for v, g in d.groupby("video"):
    g = g.reset_index(drop=True)
    starts = [i for i in range(len(g)) if g.true_label[i] == 1 and (i == 0 or g.true_label[i - 1] == 0)]
    for s in starts:
        e = s
        while e + 1 < len(g) and g.true_label[e + 1] == 1:
            e += 1
        hit = next((k for k in range(s, e + 1) if g.alarm[k] == 1), None)
        f0, f1 = g.frame2[s], g.frame2[e]
        if hit is None:
            print(f"{v}: sự kiện khung {f0}-{f1}: KHÔNG bật cảnh báo")
        else:
            print(f"{v}: sự kiện khung {f0}-{f1}: cảnh báo sau {(g.frame2[hit] - f0) / FPS:.2f} s "
                  f"({hit - s} cặp), cờ đầu tiên sau {(g.frame2[next(k for k in range(s, e + 1) if g.A_fpga[k] == 1)] - f0) / FPS:.2f} s")  