#!/usr/bin/env python3
"""KHẢO SÁT PHÂN VỊ ĐẶT NGƯỠNG CỦA MÔ HÌNH CUỐI (114 véc-tơ hỗ trợ) – chỉ đánh giá, không huấn luyện lại.

Giữ nguyên mô hình và tập đặt ngưỡng, chỉ đổi phân vị, rồi chấm trên tập kiểm tra tự quay như hệ thống thật:
cờ = điểm thô > ngưỡng, cảnh báo = cờ qua bộ lọc 5/7. Cách đếm lần chạy dùng lại của 47_event_metrics.py.

  Bảng A: ngưỡng từ Val IITB + phần huấn luyện tự quay, điểm làm mượt 3 cặp (đúng cách đặt ngưỡng đang dùng)
  Bảng B: ngưỡng từ phần hiệu chỉnh tự quay (30 % cuối), điểm thô (đúng cách của ngưỡng 0,0735)

    python scripts/52_khao_sat_phan_vi.py --config configs/hw.yaml
Kết quả: outputs_scene/reports/khao_sat_phan_vi/report.md (không ghi đè file nào khác)
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402

from ocsvm_fpga.cli import base_parser, get_splits, setup  # noqa: E402
from ocsvm_fpga.evaluation.events import runs  # noqa: E402
from ocsvm_fpga.features.pipeline import load_split  # noqa: E402
from ocsvm_fpga.models.base import AnomalyDetector  # noqa: E402

_spec = importlib.util.spec_from_file_location("e47", ROOT / "scripts" / "47_event_metrics.py")
e47 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(e47)
t44 = e47.t44


def so(x, n):
    return f"{x:.{n}f}".replace(".", ",")


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--model", default="outputs_scene/models/detector.joblib")
    ap.add_argument("--scene-dir", default="data/scene")
    ap.add_argument("--runs", default="data/scene/test/abnormal/run_times.csv")
    ap.add_argument("--hold", type=float, default=0.3)
    ap.add_argument("--pcts", type=float, nargs="+", default=[95, 97, 98, 98.5, 99, 99.5])
    args = ap.parse_args()
    cfg, src_out, log, rng = setup(args, "52_khao_sat_phan_vi")
    det = AnomalyDetector.load(ROOT / args.model)
    sd = ROOT / args.scene_dir

    # ---- tập đặt ngưỡng
    va = load_split(get_splits(cfg, src_out, rng)["val"], cfg, src_out)
    hoc, hc = [], []
    for p in t44.load_dir(sd / "normal"):
        x = p["X"][p["keep"]]                                          # như 37_train_scene.py: bỏ cặp bão hòa rồi cắt
        hoc.append(x[:int(round(len(x) * (1 - args.hold)))])
        k = int(round(len(p["X"]) * (1 - args.hold)))                  # như 44/47: cắt rồi bỏ cặp bão hòa
        hc.append(p["X"][k:][p["keep"][k:]])
    n_iitb, n_hoc = len(va["X"]), sum(map(len, hoc))
    if n_iitb == 0 or n_hoc == 0:
        sys.exit("Thiếu đặc trưng Val IITB (outputs_hw/features) hoặc data/scene/normal")
    x_a = np.concatenate([va["X"], *hoc])
    v_a = np.concatenate([va["video_id"], *[np.full(len(x), 10**6 + i) for i, x in enumerate(hoc)]])
    s_a = det.score(x_a, v_a)
    x_b = np.concatenate(hc)
    s_b = det.score(x_b, np.zeros(len(x_b), int), smooth=False)

    # ---- tập kiểm tra tự quay
    def diem(p):
        v = np.full(len(p["X"]), -np.inf)                              # cặp bão hòa: không cờ
        v[p["keep"]] = det.score(p["X"][p["keep"]], np.zeros(p["keep"].sum(), int), smooth=False)
        return v
    tn, ta = t44.load_dir(sd / "test" / "normal"), t44.load_dir(sd / "test" / "abnormal")
    if not tn or len(ta) != 1:
        sys.exit("Cần data/scene/test/normal và đúng 1 file trong data/scene/test/abnormal")
    binh_thuong, pa = [(diem(p), p["keep"]) for p in tn], ta[0]
    s_bt, lan = diem(pa), e47.load_runs(ROOT / args.runs)
    phut = sum(len(p["X"]) for p in tn) / 12.5 / 60

    def cham(thr):
        al = t44.smooth_flags((s_bt > thr).astype(np.uint8))
        r = [q for q in e47.score_runs(pa["t"], al, lan, 0.0) if q[0] == "chạy"]
        tre = [q[2] for q in r if q[3]]
        gia = sum(len(runs(t44.smooth_flags((v > thr).astype(np.uint8)))) for v, _ in binh_thuong)
        fpr = float(np.mean(np.concatenate([v[k] for v, k in binh_thuong]) > thr))
        return (f"{sum(q[3] for q in r)}/{len(r)}", so(np.median(tre), 1) if tre else "–",
                len(e47.outside_onsets(pa["t"], al, lan)), gia, so(100 * fpr, 2))

    dau = ["| Phân vị | Ngưỡng | Bắt được | Trễ trung vị (s) | Báo ngoài lần chạy | "
           f"Số lần báo giả ({phut:.0f} phút) | Cặp bình thường vượt ngưỡng (%) |", "|---|---|---|---|---|---|---|"]

    def bang(s):
        out = list(dau)
        for q in args.pcts:
            thr = float(np.percentile(s, q))
            b, t, n, g, f = cham(thr)
            out.append(f"| {so(q, 1) if q % 1 else int(q)} % | {so(thr, 4)} | {b} | {t} | {n} | {g} | {f} |")
        return out

    thr98 = float(np.percentile(s_a, 98))
    khop = "KHỚP" if abs(thr98 - det.threshold) < 1e-6 else "KHÔNG KHỚP – kiểm tra lại dữ liệu"
    L = ["# Khảo sát phân vị đặt ngưỡng – mô hình cuối", "",
         f"Mô hình `{args.model}`: {det.model.n_sv} véc-tơ hỗ trợ, ngưỡng đang dùng {so(det.threshold, 4)}. "
         "Chỉ đổi phân vị, không huấn luyện lại.", "",
         f"Kiểm tra: phân vị 98 % tính lại = {so(thr98, 4)} → {khop} với ngưỡng trong mô hình.", "",
         f"## A. Ngưỡng từ {len(s_a)} cặp: Val IITB {n_iitb} + huấn luyện tự quay {n_hoc} (tập đang dùng)", "", *bang(s_a), "",
         f"## B. Ngưỡng từ {len(s_b)} cặp hiệu chỉnh tự quay (không dùng khi học)", "", *bang(s_b), "",
         "- Bắt được, trễ, báo ngoài lần chạy: chấm trên 1 video bất thường tự quay (cảnh báo sau lọc 5/7).",
         "- Số lần báo giả: 2 video bình thường tự quay, sau lọc 5/7. Cột cuối tính trên điểm thô, trước lọc 5/7.",
         "- Phân vị 98 % được đặt từ trước. Khảo sát này chỉ để kiểm tra lại, không dùng để chọn ngưỡng."]
    out = (ROOT / args.model).parents[1] / "reports" / "khao_sat_phan_vi"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    log.info("\n" + "\n".join(L))
    log.info(f"Đã lưu {out / 'report.md'}")


if __name__ == "__main__":
    main()
