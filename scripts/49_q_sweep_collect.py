"""Tổng hợp AUC khi đổi định dạng u, v (Q5.5 / Q6.6 / Q7.7). Chạy sau khi train + evaluate từng thư mục:
    python scripts/49_q_sweep_collect.py"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = [("Q5.5", 11, "outputs_hw_q55"), ("Q6.6 (RTL)", 13, "outputs_hw"), ("Q7.7", 15, "outputs_hw_q77")]
L = ["| Định dạng u, v | Bit/điểm (u+v) | AUC (làm mượt) | AUC thô | EER | Số SV | Thư mục |", "|---|---|---|---|---|---|---|"]
for name, w, d in RUNS:
    ev, tr = ROOT / d / "reports" / "eval_report.json", ROOT / d / "reports" / "train_report.json"
    if not ev.exists():
        L.append(f"| {name} | {2*w} | chưa chạy | | | | `{d}` |"); continue
    e = json.loads(ev.read_text(encoding="utf-8"))
    t = json.loads(tr.read_text(encoding="utf-8")) if tr.exists() else {}
    sm, raw = e.get("test_smoothed", {}), e.get("test_raw", {})
    f = lambda x: "–" if x is None else f"{x:.4f}"
    L.append(f"| {name} | {2*w} | {f(sm.get('auc'))} | {f(raw.get('auc'))} | {f(sm.get('eer'))} | {t.get('n_support_vectors', '–')} | `{d}` |")
out = ROOT / "outputs_hw" / "q_sweep.md"
out.parent.mkdir(exist_ok=True); out.write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L)); print("→", out)
