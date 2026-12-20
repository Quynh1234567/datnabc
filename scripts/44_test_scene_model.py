#!/usr/bin/env python3
"""KIỂM TRA MÔ HÌNH MỚI TRÊN TẬP TEST CẢNH THẬT – so với mô hình hiện tại, từng file, như lúc demo.

Chỉ dùng data/scene/test/normal và data/scene/test/abnormal (ghi bằng nút "→ Test", KHÔNG bao giờ dùng để học).
Mỗi mô hình được chấm theo 3 cách:
  1. AUC trên toàn tập test (không phụ thuộc ngưỡng)
  2. Ngưỡng mặc định của mô hình: tỉ lệ cờ từng cặp (thô) và sau bộ lọc demo (vào đỏ khi ≥ 5/7, về xanh khi ≤ 1/7)
  3. Ngưỡng HIỆU CHỈNH như nút "Hiệu chỉnh + chạy" trên launcher: phân vị --calib-pct của điểm cảnh bình thường
     (lấy từ 30 % cuối các file data/scene/normal – không dùng để học, không thuộc tập test)
Kèm: bảng từng file, ROC, biểu đồ điểm theo thời gian, và (nếu có .mp4) video test có vẽ cờ của mô hình mới.

    python scripts/44_test_scene_model.py --config configs/hw.yaml
    python scripts/44_test_scene_model.py --config configs/hw.yaml --calib-pct 1 --no-video
Kết quả: outputs_scene/reports/test_scene/ (test_report.md, roc.png, timeline_*.png, video_*.mp4)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np  # noqa: E402
from sklearn.metrics import roc_auc_score, roc_curve  # noqa: E402

from ocsvm_fpga.cli import base_parser, setup  # noqa: E402
from ocsvm_fpga.evaluation.metrics import bootstrap_auc_ci  # noqa: E402
from ocsvm_fpga.models.base import AnomalyDetector  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
Q = 1024.0


def load_dir(d: Path) -> list[dict]:
    out = []
    for p in sorted(d.glob("*.npz")):
        z = np.load(p)
        keep = ~z["sat"] if "sat" in z.files else np.ones(len(z["Xq"]), bool)
        t = z["t"] if "t" in z.files else np.arange(len(keep)) / 12.5
        out.append({"name": p.stem, "path": p, "X": z["Xq"].astype(np.float64) / Q, "keep": keep, "t": t})
    return out


def smooth_flags(raw: np.ndarray, win=7, n_enter=5, n_exit=1) -> np.ndarray:
    """Đúng bộ lọc màn hình demo: vào BẤT THƯỜNG khi ≥ n_enter cờ trong win kết quả gần nhất, về khi ≤ n_exit."""
    st, out, hist = 0, np.zeros(len(raw), np.uint8), []
    for i, f in enumerate(raw):
        hist.append(int(f))
        if len(hist) > win:
            hist.pop(0)
        s = sum(hist)
        if st == 0 and s >= n_enter:
            st = 1
        elif st == 1 and s <= n_exit:
            st = 0
        out[i] = st
    return out


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--scene-dir", default="data/scene")
    ap.add_argument("--new", default="outputs_scene", help="thư mục mô hình mới")
    ap.add_argument("--hold", type=float, default=0.3, help="phần cuối mỗi file normal dùng để hiệu chỉnh ngưỡng")
    ap.add_argument("--calib-pct", type=float, default=2.0, help="như launcher: ngưỡng = phân vị (100−p) của điểm bình thường")
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--boot", type=int, default=1000, help="số lần bootstrap cho KTC 95 %% của AUC (0 = bỏ qua)")
    ap.add_argument("--block-s", type=float, default=10.0, help="độ dài khối (giây) khi bootstrap")
    args = ap.parse_args()
    cfg, src_out, log, _ = setup(args, "44_test_scene")
    sd = Path(args.scene_dir)
    sd = sd if sd.is_absolute() else ROOT / sd
    new_dir = Path(args.new) if Path(args.new).is_absolute() else ROOT / args.new
    out = new_dir / "reports" / "test_scene"
    out.mkdir(parents=True, exist_ok=True)

    tn, ta = load_dir(sd / "test" / "normal"), load_dir(sd / "test" / "abnormal")
    if not tn or not ta:
        sys.exit(f"Cần cả {sd / 'test' / 'normal'} và {sd / 'test' / 'abnormal'} (ghi bằng nút → Test)")
    cal = []
    for p in load_dir(sd / "normal"):
        k = int(round(len(p["X"]) * (1 - args.hold)))
        cal.append(p["X"][k:][p["keep"][k:]])
    cal = np.concatenate(cal) if cal else np.zeros((0, 48))

    models = {"hiện tại": AnomalyDetector.load(src_out / "models" / "detector.joblib"),
              "mới": AnomalyDetector.load(new_dir / "models" / "detector.joblib")}
    res, files = {}, {}
    for mname, det in models.items():
        sc = {}
        for grp, parts in (("normal", tn), ("abnormal", ta)):
            for i, p in enumerate(parts):
                s = np.full(len(p["X"]), np.nan)
                if p["keep"].any():
                    s[p["keep"]] = det.score(p["X"][p["keep"]], np.full(p["keep"].sum(), i), smooth=False)
                sc[(grp, p["name"])] = s
        s_cal = det.score(cal, np.zeros(len(cal), int), smooth=False) if len(cal) else np.zeros(0)
        thr_cal = float(np.percentile(s_cal, 100 - args.calib_pct)) if len(s_cal) else float("nan")
        sn = np.concatenate([v[~np.isnan(v)] for (g, _), v in sc.items() if g == "normal"])
        sa = np.concatenate([v[~np.isnan(v)] for (g, _), v in sc.items() if g == "abnormal"])
        y, s = np.r_[np.zeros(len(sn)), np.ones(len(sa))], np.r_[sn, sa]
        # Chỉ 3 file test → lấy mẫu lại theo khối block_s giây trong từng file (cùng thứ tự với sn, sa ở trên)
        t_of = {(g, p["name"]): p["t"] for g, parts in (("normal", tn), ("abnormal", ta)) for p in parts}
        blk = np.concatenate([k * 100000 + (t_of[key][~np.isnan(v)] // args.block_s).astype(np.int64)
                              for g in ("normal", "abnormal")
                              for k, (key, v) in enumerate(sc.items()) if key[0] == g])
        r = {"n_sv": int(det.model.n_sv), "auc": float(roc_auc_score(y, s)), "roc": roc_curve(y, s)[:2],
             "auc_ci95": bootstrap_auc_ci(y, s, blk, n_boot=args.boot) if args.boot else None,
             "thr_default": float(det.threshold), "thr_calib": thr_cal, "pairs_normal": len(sn), "pairs_abnormal": len(sa)}
        for tag, thr in (("default", det.threshold), ("calib", thr_cal)):
            per = {}
            for (g, n), v in sc.items():
                ok = ~np.isnan(v)
                raw = (np.nan_to_num(v, nan=-np.inf) > thr).astype(np.uint8)
                sm = smooth_flags(raw)
                per[(g, n)] = {"pairs": int(ok.sum()), "raw": float(raw[ok].mean()) if ok.any() else float("nan"),
                               "smooth": float(sm.mean()), "any": int(sm.max()) if len(sm) else 0}
            for g in ("normal", "abnormal"):
                v = [x for (gg, _), x in per.items() if gg == g]
                w = np.array([x["pairs"] for x in v], float)
                r[f"{tag}_{g}_raw"] = float(np.average([x["raw"] for x in v], weights=w))
                r[f"{tag}_{g}_smooth"] = float(np.average([x["smooth"] for x in v], weights=w))
                r[f"{tag}_{g}_files_alarm"] = sum(x["any"] for x in v)
            r[f"{tag}_files"] = per
        res[mname], files[mname] = r, sc

    # ------------------------------------------------------------ báo cáo
    def pc(x):
        return "–" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.1%}"

    nt, na = len(tn), len(ta)
    L = ["# Kiểm tra mô hình trên tập TEST cảnh thật", "",
         f"Tập test (không dùng để học): bình thường {nt} file, {res['mới']['pairs_normal']} cặp · "
         f"bất thường {na} file, {res['mới']['pairs_abnormal']} cặp (đã bỏ cặp bão hòa).",
         f"Ngưỡng hiệu chỉnh: phân vị {100 - args.calib_pct:g} % điểm của {len(cal)} cặp bình thường "
         f"(30 % cuối các file data/scene/normal), giống nút Hiệu chỉnh trên launcher.", "",
         "## Tổng hợp", "",
         "| Mô hình | SV | AUC test | KTC 95 % | Ngưỡng | Báo giả thô | Báo giả sau lọc 5/7 | Phát hiện thô | Phát hiện sau lọc 5/7 | File bất thường có báo động |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for m, r in res.items():
        for tag, lab in (("default", "mặc định"), ("calib", "hiệu chỉnh")):
            ci = "–" if not r["auc_ci95"] else f"{r['auc_ci95'][0]:.4f}–{r['auc_ci95'][1]:.4f}"
            L.append(f"| {m} | {r['n_sv']} | {r['auc']:.4f} | {ci} | {lab} | {pc(r[f'{tag}_normal_raw'])} | "
                     f"{pc(r[f'{tag}_normal_smooth'])} | {pc(r[f'{tag}_abnormal_raw'])} | {pc(r[f'{tag}_abnormal_smooth'])} | "
                     f"{r[f'{tag}_abnormal_files_alarm']}/{na} |")
    L += ["", f"- *KTC 95 %*: bootstrap {args.boot} lần, lấy mẫu lại theo khối {args.block_s:g} s trong từng file.",
          "- *Báo giả* = % cặp ảnh của file bình thường bị gắn cờ; *phát hiện* = % cặp của file bất thường được gắn cờ.",
          "- *Sau lọc 5/7*: như màn hình demo (đỏ khi ≥ 5 trong 7 kết quả gần nhất có cờ, về xanh khi ≤ 1).",
          "- *File bất thường có báo động*: số file bất thường mà màn hình demo có chuyển đỏ ít nhất một lần.",
          "", "## Từng file (mô hình mới, ngưỡng hiệu chỉnh)", "",
          "| Nhóm | File | Cặp | Cờ thô | Sau lọc 5/7 | Mô hình hiện tại (sau lọc) |", "|---|---|---|---|---|---|"]
    for key, x in res["mới"]["calib_files"].items():
        o = res["hiện tại"]["calib_files"][key]
        L.append(f"| {'bình thường' if key[0] == 'normal' else 'bất thường'} | {key[1]} | {x['pairs']} | {pc(x['raw'])} | "
                 f"{pc(x['smooth'])} | {pc(o['smooth'])} |")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from ocsvm_fpga.evaluation.metrics import _vn_axes
        fig, ax = plt.subplots(figsize=(5, 4.5))
        fpr, tpr = res["mới"]["roc"]                 # chỉ mô hình cuối (114 SV), cùng kiểu Hình (a)
        ax.plot(fpr, tpr, lw=2, c="#1f77b4", label=f"AUC = {res['mới']['auc']:.3f}".replace(".", ","))
        _vn_axes(ax)
        ax.legend(loc="lower right")
        fig.tight_layout()
        fig.savefig(out / "roc.png", dpi=200)
        plt.close(fig)
        L += ["", "![ROC](roc.png)"]
        for grp, parts in (("normal", tn), ("abnormal", ta)):
            for p in parts:
                fig, ax = plt.subplots(figsize=(9, 2.6))
                for m, c in (("hiện tại", "#9aa5b1"), ("mới", "#2a6fdb")):
                    s = files[m][(grp, p["name"])]
                    ax.plot(p["t"], s - res[m]["thr_calib"], color=c, lw=1, label=f"{m}: điểm − ngưỡng")
                ax.axhline(0, color="#d33", lw=1)
                ax.set_title(f"{'BÌNH THƯỜNG' if grp == 'normal' else 'BẤT THƯỜNG'} · {p['name']} (trên vạch đỏ = có cờ)")
                ax.set_xlabel("giây")
                ax.legend(frameon=False, fontsize=8)
                fig.tight_layout()
                fig.savefig(out / f"timeline_{grp}_{p['name']}.png", dpi=150)
                plt.close(fig)
        L += ["", "Biểu đồ điểm theo thời gian từng file: `timeline_<nhóm>_<file>.png`."]
    except Exception as e:  # noqa: BLE001
        log.warning(f"Bỏ qua biểu đồ: {e}")

    # ------------------------------------------------------------ video test có vẽ cờ của mô hình mới
    if not args.no_video:
        try:
            import cv2
            made = 0
            thr = res["mới"]["thr_calib"]
            for grp, parts in (("normal", tn), ("abnormal", ta)):
                for p in parts:
                    mp4 = p["path"].with_suffix(".mp4")
                    if not mp4.exists():
                        continue
                    s = files["mới"][(grp, p["name"])]
                    sm = smooth_flags((np.nan_to_num(s, nan=-np.inf) > thr).astype(np.uint8))
                    cap = cv2.VideoCapture(str(mp4))
                    fps = cap.get(cv2.CAP_PROP_FPS) or 12.5
                    vw, k = None, 0
                    while True:
                        ok, fr = cap.read()
                        if not ok:
                            break
                        tk = k / fps
                        i = int(np.clip(np.searchsorted(p["t"], tk), 0, len(s) - 1))   # cặp gần nhất theo thời gian
                        bad = bool(sm[i])
                        col = (0, 0, 230) if bad else (40, 170, 40)
                        cv2.rectangle(fr, (2, 2), (fr.shape[1] - 3, fr.shape[0] - 3), col, 8)
                        cv2.putText(fr, ("BAT THUONG" if bad else "binh thuong") + f"  (mo hinh moi)", (16, 36),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, col, 2)
                        cv2.putText(fr, f"nhan that: {'BAT THUONG' if grp == 'abnormal' else 'binh thuong'}   t={tk:5.1f}s",
                                    (16, fr.shape[0] - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                        if vw is None:
                            vw = cv2.VideoWriter(str(out / f"video_{grp}_{p['name']}.mp4"),
                                                 cv2.VideoWriter_fourcc(*"mp4v"), fps, (fr.shape[1], fr.shape[0]))
                        vw.write(fr)
                        k += 1
                    cap.release()
                    if vw is not None:
                        vw.release()
                        made += 1
            if made:
                L += ["", f"Video test có vẽ cờ mô hình mới (ngưỡng hiệu chỉnh, lọc 5/7): {made} file `video_*.mp4` "
                      "(căn theo thời gian, lệch tối đa ~1 khung)."]
        except Exception as e:  # noqa: BLE001
            log.warning(f"Bỏ qua video: {e}")

    (out / "test_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    js = {m: {k: v for k, v in r.items() if k not in ("roc", "default_files", "calib_files")} for m, r in res.items()}
    (out / "test_report.json").write_text(json.dumps(js, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n".join(L))
    print(f"\n→ {out / 'test_report.md'}")


if __name__ == "__main__":
    main()