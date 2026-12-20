#!/usr/bin/env python3
"""CHỈ SỐ THEO SỰ KIỆN, BẢNG FPR–TPR VÀ AUC NHÓM CHẠY/ĐUỔI CỦA MÔ HÌNH CUỐI – chỉ đánh giá, không huấn luyện lại.

Trả lời góp ý của thầy (mục 2.2): tỉ lệ phát hiện theo sự kiện, độ trễ phát hiện, TPR tại FPR 1/3/5 %,
AUC riêng các video chạy/đuổi của IITB-Corridor.
Cờ được tính như hệ thống thật: điểm THÔ (FPGA không làm mượt) > ngưỡng, rồi qua bộ lọc 5/7.

    python scripts/47_event_metrics.py --config configs/hw.yaml
Kết quả: outputs_scene/reports/event_metrics/report.md
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score, roc_curve  # noqa: E402

from ocsvm_fpga.cli import base_parser, get_splits, resolve_path, setup  # noqa: E402
from ocsvm_fpga.data.dataset import load_test_classes  # noqa: E402
from ocsvm_fpga.evaluation.metrics import bootstrap_auc_ci  # noqa: E402
from ocsvm_fpga.evaluation.events import alarm_settings, event_metrics, runs  # noqa: E402
from ocsvm_fpga.features.pipeline import load_split  # noqa: E402
from ocsvm_fpga.models.base import AnomalyDetector  # noqa: E402

# dùng lại đúng bộ lọc 5/7 và cách đọc tập cảnh thật của 44_test_scene_model.py
_spec = importlib.util.spec_from_file_location("t44", ROOT / "scripts" / "44_test_scene_model.py")
t44 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(t44)
FPRS = (0.01, 0.03, 0.05)


def tpr_at_fpr(y, s, fpr_target):
    """TPR lớn nhất khi FPR ≤ fpr_target, kèm ngưỡng tương ứng."""
    fpr, tpr, thr = roc_curve(y, s)
    i = np.flatnonzero(fpr <= fpr_target)[-1]
    return float(tpr[i]), float(thr[i])


def filt_per_video(raw, vid):
    out = np.zeros_like(raw)
    for v in np.unique(vid):
        m = vid == v
        out[m] = t44.smooth_flags(raw[m])
    return out


def parse_t(x):
    """'1:05' / '0:01:05' / '65' / '1:05.5' → giây."""
    sec = 0.0
    for part in x.strip().split(":"):
        sec = sec * 60 + float(part)
    return sec


def load_runs(path):
    """run_times.csv: bat_dau,ket_thuc,ghi_chu (ghi chú có thể chứa dấu phẩy hoặc bỏ trống)."""
    out = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines()[1:]:
        f = [c.strip() for c in line.split(",")]
        if len(f) < 2 or not f[0]:
            continue
        a, b, note = parse_t(f[0]), parse_t(f[1]), " ".join(c for c in f[2:] if c)
        if b < a:
            raise ValueError(f"Dòng '{line}': kết thúc trước bắt đầu")
        kind = ("đánh nhau" if "danh_nhau" in note else "quơ tay" if "quo_tay" in note
                else "nhảy" if "nhay" in note else "chạy")
        out.append((a, b, kind, note))
    out.sort()
    for (a0, b0, *_), (a1, b1, *_) in zip(out, out[1:]):
        if a1 < b0:
            raise ValueError(f"Hai lần {a0:.0f}–{b0:.0f} s và {a1:.0f}–{b1:.0f} s chồng nhau – kiểm tra lại run_times.csv")
    return out


def score_runs(t, alarm, runs_, tail):
    """Mỗi lần: phát hiện nếu có cảnh báo trong [bắt đầu, kết thúc + tail]; trễ = cảnh báo đầu − bắt đầu."""
    res = []
    onset = np.r_[alarm[0] > 0, np.diff(alarm.astype(int)) > 0]          # cảnh báo vừa bật
    for a, b, kind, _ in runs_:
        w = (t >= a) & (t <= b + tail)
        m = w & (alarm > 0)
        mo = w & onset                                                    # không tính cảnh báo kéo dài từ lần trước
        res.append((kind, bool(m.any()), float(t[mo][0] - a) if mo.any() else float("nan"), bool(mo.any())))
    return res


def plot_roc(panels, path):
    """Hình ROC hai khung (a), (b) theo kiểu Hình 3-23 của báo cáo, điểm thô."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    fmt = FuncFormatter(lambda v, _: f"{v:.1f}".replace(".", ","))
    fig, axes = plt.subplots(1, len(panels), figsize=(7.84, 3.845), dpi=200)
    for ax, (tag, y, s) in zip(np.atleast_1d(axes), panels):
        fpr, tpr, _ = roc_curve(y, s)
        ax.plot(fpr, tpr, color="#1f77b4", lw=1.6, label=f"AUC = {roc_auc_score(y, s):.4f}".replace(".", ","))
        ax.plot([0, 1], [0, 1], "--", color="gray", lw=0.8)
        ax.set_xlim(0, 1); ax.set_ylim(0, 1.02); ax.set_aspect("equal")
        ax.xaxis.set_major_formatter(fmt); ax.yaxis.set_major_formatter(fmt)
        ax.tick_params(labelsize=7); ax.grid(alpha=0.3)
        ax.set_xlabel("Tỉ lệ báo động sai", fontsize=7.5); ax.set_ylabel("Tỉ lệ phát hiện", fontsize=7.5)
        ax.legend(loc="lower right", fontsize=7)
        ax.text(0.5, -0.27, tag, transform=ax.transAxes, ha="center", va="top", fontsize=11)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def plot_pr(panels, path):
    """Đường PR cùng kiểu Hình 3-23, điểm thô. Đường ngang đứt = tỉ lệ cặp bất thường (mức của bộ đoán ngẫu nhiên)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    fmt = FuncFormatter(lambda v, _: f"{v:.1f}".replace(".", ","))
    fig, axes = plt.subplots(1, len(panels), figsize=(3.92 * len(panels), 3.845), dpi=200)
    for ax, (tag, y, s) in zip(np.atleast_1d(axes), panels):
        prec, rec, _ = precision_recall_curve(y, s)
        ax.plot(rec, prec, color="#1f77b4", lw=1.6, label=f"AP = {average_precision_score(y, s):.4f}".replace(".", ","))
        ax.axhline(np.mean(y), ls="--", color="gray", lw=0.8)
        ax.set_xlim(0, 1); ax.set_ylim(0, 1.02); ax.set_aspect("equal")
        ax.xaxis.set_major_formatter(fmt); ax.yaxis.set_major_formatter(fmt)
        ax.tick_params(labelsize=7); ax.grid(alpha=0.3)
        ax.set_xlabel("Tỉ lệ phát hiện (recall)", fontsize=7.5); ax.set_ylabel("Độ chính xác cảnh báo (precision)", fontsize=7.5)
        ax.legend(loc="upper right", fontsize=7)
        ax.text(0.5, -0.27, tag, transform=ax.transAxes, ha="center", va="top", fontsize=11)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def outside_onsets(t, alarm, runs_, grace=1.0):
    """Số lần cảnh báo BẬT (lên 1) ngoài mọi lần ghi tay, cho phép trễ grace giây sau lúc kết thúc (mốc ghi tay ±1 s)."""
    on = np.flatnonzero(np.r_[alarm[0] > 0, np.diff(alarm.astype(int)) > 0])
    inside = lambda x: any(a <= x <= b + grace for a, b, *_ in runs_)
    return [float(t[i]) for i in on if not inside(t[i])]


def plot_timeline(t, raw, alarm, runs_, path):
    """Dòng thời gian video bất thường của tập cảnh thật: dải màu = lần chạy ghi tay, đỏ = cảnh báo sau lọc 5/7."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    tm = t / 60.0
    half = np.ceil(tm.max() / 2)
    fig, axes = plt.subplots(2, 1, figsize=(7.84, 3.6), dpi=200, sharey=True)
    col = {"chạy": "#9ecae1", "đánh nhau": "#fdd0a2", "quơ tay": "#d9d9d9"}
    for ax, (lo, hi) in zip(axes, [(0, half), (half, 2 * half)]):
        for a, b, kind, _ in runs_:
            ax.axvspan(a / 60, b / 60, color=col.get(kind, "#d9d9d9"), lw=0)
        ax.vlines(tm[raw > 0], 0.62, 0.95, color="#555555", lw=0.4)
        ax.fill_between(tm, 0, 0.5 * (alarm > 0), step="post", color="#d62728", lw=0)
        ax.set_xlim(lo, hi); ax.set_ylim(0, 1); ax.set_yticks([0.25, 0.78], ["Cảnh báo 5/7", "Cờ FPGA"], fontsize=7)
        ax.tick_params(axis="x", labelsize=7)
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}".replace(".", ",")))
    axes[-1].set_xlabel("Thời gian trong video bất thường (phút)", fontsize=7.5)
    from matplotlib.patches import Patch
    axes[0].legend(handles=[Patch(color=col["chạy"], label="Lần chạy (ghi tay)"), Patch(color=col["đánh nhau"], label="Đánh nhau"),
                            Patch(color=col["quơ tay"], label="Quơ tay"), Patch(color="#d62728", label="Cảnh báo sau lọc 5/7")],
                   fontsize=6, ncol=4, loc="lower center", bbox_to_anchor=(0.5, 1.02), frameon=False)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def pc(x):
    return "–" if x is None or np.isnan(x) else f"{x:.1%}".replace(".", ",")


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--model", default="outputs_scene/models/detector.joblib")
    ap.add_argument("--scene-dir", default="data/scene")
    ap.add_argument("--hold", type=float, default=0.3)
    ap.add_argument("--calib-pct", type=float, default=2.0)
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--runs", default=None, help="run_times.csv: mốc từng lần bất thường trong file test/abnormal")
    ap.add_argument("--tail", type=float, default=1.0, help="giây cho phép cảnh báo đến sau mốc kết thúc")
    ap.add_argument("--block-s", type=float, default=10.0, help="độ dài đoạn (giây) khi chấm tập cảnh thật")
    args = ap.parse_args()
    cfg, src_out, log, rng = setup(args, "47_event_metrics")
    det = AnomalyDetector.load(ROOT / args.model)
    out = (ROOT / args.model).parents[1] / "reports" / "event_metrics"
    out.mkdir(parents=True, exist_ok=True)
    L = ["# Chỉ số theo sự kiện, FPR–TPR và AUC nhóm chạy/đuổi", "",
         f"Mô hình `{args.model}` ({det.model.n_sv} SV), ngưỡng mặc định {det.threshold:.4f}. "
         "Cờ = điểm thô > ngưỡng (như FPGA), cảnh báo = cờ qua bộ lọc 5/7.", ""]

    # ------------------------------------------------------------------ IITB-Corridor
    splits = get_splits(cfg, src_out, rng)
    te = load_split(splits["test"], cfg, src_out)
    y, vid, fidx = te["y"], te["video_id"], te["frame_idx"]
    s = det.score(te["X"], vid, smooth=False)
    stems = [it.path.stem for it in splits["test"]]
    classes = load_test_classes(resolve_path(cfg.data.get("test_class_file")))
    cls = np.array([classes.get(stems[v], "?") for v in vid])
    speed = np.array(["running" in c.lower() or c.lower().startswith("chas") for c in cls])   # SuddenRunning, Chasing
    groups = {"Toàn bộ test": np.ones(len(y), bool),
              "Chạy/đuổi + video Normal": speed | (cls == "Normal"),
              "Chạy/đuổi/đạp xe + video Normal": speed | (cls == "Cycling") | (cls == "Normal")}
    for c in sorted(set(cls) - {"Normal", "?"}):
        groups[c + " + video Normal"] = (cls == c) | (cls == "Normal")
    L += ["## IITB-Corridor: AUC và TPR theo FPR (điểm thô)", "",
          "| Nhóm | Video | AUC | KTC 95 % | " + " | ".join(f"TPR @ FPR {int(f * 100)} %" for f in FPRS) + " |",
          "|---|---|---|---|" + "---|" * len(FPRS)]
    for name, m in groups.items():
        if len(np.unique(y[m])) < 2:
            continue
        row = [tpr_at_fpr(y[m], s[m], f)[0] for f in FPRS]
        ci = bootstrap_auc_ci(y[m], s[m], vid[m], n_boot=args.boot) if name.startswith(("Toàn", "Chạy")) else None
        L.append(f"| {name} | {len(np.unique(vid[m]))} | {roc_auc_score(y[m], s[m]):.4f} | "
                 + (f"{ci[0]:.3f}–{ci[1]:.3f} | " if ci else "– | ")
                 + " | ".join(pc(r) for r in row) + " |")
    log.info("\n".join(L[-len(groups) - 2:]))

    fps = alarm_settings(cfg)["video_fps"]
    cls_by_vid = {int(v): classes.get(stems[v], "?") for v in np.unique(vid)}
    L += ["", "## IITB-Corridor: theo sự kiện (một sự kiện = một đoạn nhãn bất thường liên tục)", "",
          "| Ngưỡng | Cảnh báo | Phát hiện sự kiện | Trễ trung vị (s) | Báo giả / giờ |", "|---|---|---|---|---|"]
    fp_def = float(np.mean(s[y == 0] > det.threshold))
    L.insert(len(L) - 2, f"Ở ngưỡng mặc định, {pc(fp_def)} cặp bình thường của IITB có cờ thô. "
             "Ngưỡng này hiệu chỉnh trên tập kiểm định có làm mượt, nên trên IITB thô quá thấp: chỉ dùng các dòng theo FPR để so sánh.\n")
    thr_list = [("mặc định", det.threshold)] + [(f"FPR {int(f * 100)} %", tpr_at_fpr(y, s, f)[1]) for f in FPRS]
    per_class = {}
    for tname, thr in thr_list:
        raw = (s > thr).astype(np.uint8)
        for aname, al in (("cờ thô", raw), ("lọc 5/7", filt_per_video(raw, vid))):
            ev = event_metrics(y, al, vid, fidx, fps, cls_by_vid)
            L.append(f"| {tname} ({thr:.4f}) | {aname} | {ev['detected']}/{ev['events']} ({pc(ev['event_recall'])}) | "
                     f"{ev['delay_median_s']:.2f} | {ev['false_alarms_per_hour']:.1f} |")
            if aname == "lọc 5/7" and tname in ("mặc định", "FPR 5 %"):
                per_class[tname] = ev.get("per_class") or {}
    if per_class.get("FPR 5 %"):
        L += ["", "Theo loại hành vi (lọc 5/7):", "",
              "| Loại | Sự kiện | Phát hiện @ FPR 5 % | Trễ trung vị (s) | Phát hiện @ ngưỡng mặc định |", "|---|---|---|---|---|"]
        for c, r in sorted(per_class["FPR 5 %"].items(), key=lambda kv: -kv[1]["recall"]):
            d = per_class.get("mặc định", {}).get(c, {})
            L.append(f"| {c} | {r['events']} | {pc(r['recall'])} | {r['delay_median_s']:.2f} | {pc(d.get('recall', float('nan')))} |")

    # ------------------------------------------------------------------ tập cảnh thật
    sd = ROOT / args.scene_dir
    tn, ta = t44.load_dir(sd / "test" / "normal"), t44.load_dir(sd / "test" / "abnormal")
    if tn and ta:
        cal = []
        for p in t44.load_dir(sd / "normal"):
            k = int(round(len(p["X"]) * (1 - args.hold)))
            cal.append(p["X"][k:][p["keep"][k:]])
        s_cal = det.score(np.concatenate(cal), np.zeros(sum(map(len, cal)), int), smooth=False) if cal else None
        thr_cal = float(np.percentile(s_cal, 100 - args.calib_pct)) if s_cal is not None else float("nan")

        def score_file(p):
            v = np.full(len(p["X"]), -np.inf)        # cặp bão hòa: không cờ, như 44
            if p["keep"].any():
                v[p["keep"]] = det.score(p["X"][p["keep"]], np.zeros(p["keep"].sum(), int), smooth=False)
            return v
        S = {("n", p["name"]): (score_file(p), p) for p in tn} | {("a", p["name"]): (score_file(p), p) for p in ta}
        yy = np.concatenate([np.full(p["keep"].sum(), g == "a") for (g, _), (v, p) in S.items()]).astype(int)
        ss = np.concatenate([v[p["keep"]] for (v, p) in S.values()])
        hours_n = sum(len(p["X"]) for (g, _), (_, p) in S.items() if g == "n") / 12.5 / 3600
        L += ["", "## Tập kiểm tra cảnh thật", "",
              f"AUC {roc_auc_score(yy, ss):.4f}. Cảnh bình thường dài {hours_n * 60:.1f} phút "
              f"({len(tn)} file), cảnh bất thường {sum(len(p['X']) for p in ta) / 12.5 / 60:.1f} phút ({len(ta)} file). Tập này gán nhãn cả file, không có ranh giới từng lần chạy, "
              f"nên chấm theo đoạn {args.block_s:g} s: một đoạn của file bất thường tính là phát hiện "
              "nếu có ít nhất một cảnh báo trong đoạn.", "",
              "| Ngưỡng | TPR thô | FPR thô | Đoạn bất thường có cảnh báo (lọc 5/7) | Lần cảnh báo giả / giờ (lọc 5/7) |",
              "|---|---|---|---|---|"]
        thr_s = [("mặc định", det.threshold), ("hiệu chỉnh", thr_cal)] + \
                [(f"FPR {int(f * 100)} %", tpr_at_fpr(yy, ss, f)[1]) for f in FPRS]
        for tname, thr in thr_s:
            hit = tot = fa = 0
            for (g, _), (v, p) in S.items():
                al = t44.smooth_flags((v > thr).astype(np.uint8))
                if g == "a":
                    blk = (p["t"] // args.block_s).astype(int)
                    for b in np.unique(blk):
                        tot += 1
                        hit += int(al[blk == b].any())
                else:
                    fa += len(runs(al))
            tpr, fpr = float(np.mean(ss[yy == 1] > thr)), float(np.mean(ss[yy == 0] > thr))
            L.append(f"| {tname} ({thr:.4f}) | {pc(tpr)} | {pc(fpr)} | {hit}/{tot} ({pc(hit / tot)}) | {fa / hours_n:.1f} |")
        if args.runs:
            if len(ta) != 1:
                sys.exit("--runs chỉ dùng khi test/abnormal có đúng 1 file")
            rr = load_runs(ROOT / args.runs if not Path(args.runs).is_absolute() else args.runs)
            v, p = next(x for (g, _), x in S.items() if g == "a")
            kinds = sorted({k for _, _, k, _ in rr}, key=lambda k: k != "chạy")
            L += ["", f"## Tập cảnh thật theo từng lần bất thường ({len(rr)} lần ghi tay trong `{args.runs}`)", "",
                  f"Phát hiện nếu có cảnh báo (lọc 5/7) từ lúc bắt đầu đến {args.tail:g} s sau lúc kết thúc. "
                  "Mốc ghi tay chính xác khoảng 1 s nên độ trễ chỉ đúng tới mức đó.", "",
                  "| Ngưỡng | " + " | ".join(f"{k}: phát hiện | {k}: cảnh báo bật mới | {k}: trễ trung vị, lần bật mới (s)" for k in kinds)
                  + " | cảnh báo bật ngoài các lần ghi tay (cả video bất thường) |",
                  "|---|" + "---|---|---|" * len(kinds) + "---|"]
            for tname, thr in thr_s:
                sc_ = score_runs(p["t"], t44.smooth_flags((v > thr).astype(np.uint8)), rr, args.tail)
                cells = []
                for k in kinds:
                    hk = [d for kk, ok, d, _ in sc_ if kk == k and ok and not np.isnan(d)]   # trễ chỉ tính lần bật mới
                    nk = sum(kk == k for kk, *_ in sc_)
                    nn = sum(kk == k and nw for kk, _, _, nw in sc_)
                    nd = sum(kk == k and ok for kk, ok, _, _ in sc_)
                    cells += [f"{nd}/{nk}", f"{nn}/{nk}", f"{np.median(hk):.1f}" if hk else "–"]
                al_a = t44.smooth_flags((v > thr).astype(np.uint8))
                L.append(f"| {tname} ({thr:.4f}) | " + " | ".join(cells) + f" | {len(outside_onsets(p['t'], al_a, rr))} |")
            out_t = outside_onsets(p["t"], t44.smooth_flags((v > det.threshold).astype(np.uint8)), rr)
            L += ["", f"Ngưỡng mặc định: {len(out_t)} lần cảnh báo bật ngoài các lần ghi tay, tại (phút:giây trong video bất thường): "
                  + ", ".join(f"{int(x // 60)}:{x % 60:04.1f}" for x in out_t)]
            raw = (v > det.threshold).astype(np.uint8)
            try:   # Windows khóa file nếu ảnh đang mở: bỏ qua hình, vẫn ghi report.md
                plot_timeline(p["t"], raw, t44.smooth_flags(raw), rr, out / "timeline_default.png")
                log.info(f"Đã vẽ {out / 'timeline_default.png'} (ngưỡng mặc định)")
            except OSError as e:
                log.warning(f"Không ghi được timeline_default.png ({e}) – đóng ảnh đang mở rồi chạy lại nếu cần hình")
        plot_roc([("(a)", y, s), ("(b)", yy, ss)], out / "roc_raw.png")
        m = groups["Chạy/đuổi + video Normal"]
        pr = [("(a)", y, s), ("(b)", y[m], s[m]), ("(c)", yy, ss)]
        plot_pr(pr, out / "pr_raw.png")
        L += ["", "## Đường PR (điểm thô, pr_raw.png)", "", "| Khung | Tập | AP | Tỉ lệ bất thường (mức ngẫu nhiên) |", "|---|---|---|---|"]
        for (tag, yk, sk), name in zip(pr, ["IITB toàn bộ", "IITB chạy/đuổi + Normal", "Cảnh thật"]):
            L.append(f"| {tag} | {name} | {average_precision_score(yk, sk):.4f} | {np.mean(yk):.4f} |")
        log.info(f"Đã vẽ {out / 'pr_raw.png'}")
        log.info(f"Đã vẽ {out / 'roc_raw.png'} (Hình 3-23, điểm thô)")
    else:
        log.warning(f"Không thấy {sd / 'test'} – bỏ qua phần cảnh thật")

    L += ["", "- TPR @ FPR x %: tỉ lệ cặp bất thường có cờ khi chọn ngưỡng để cặp bình thường có cờ không quá x %.",
          "- Phát hiện sự kiện: sự kiện có ít nhất một cảnh báo nằm trong đoạn nhãn. Trễ: từ đầu đoạn nhãn đến cảnh báo đầu tiên.",
          "- Báo giả / giờ: số lần cảnh báo bật lên hoàn toàn ngoài đoạn bất thường, chia cho số giờ bình thường.",
          "- Cảnh báo bật ngoài các lần ghi tay: trong video bất thường, lần cảnh báo bật lên không nằm trong [bắt đầu, kết thúc + 1 s] của lần nào."]
    (out / "report.md").write_text("\n".join(L), encoding="utf-8")
    log.info(f"Đã ghi {out / 'report.md'}")


def _self_check():
    assert parse_t("1:05") == 65 and parse_t("0:01:05.5") == 65.5 and parse_t("13") == 13
    t = np.arange(0, 20, 0.5); al = ((t >= 3) & (t < 4)).astype(int)
    r = score_runs(t, al, [(2, 3.5, "chạy", ""), (10, 12, "chạy", "")], 1.0)
    assert r[0][:2] == ("chạy", True) and r[0][2] == 1.0 and r[0][3] and r[1][1] is False
    r = score_runs(t, ((t >= 1) & (t < 4)).astype(int), [(2, 3.5, "chạy", "")], 1.0)
    assert r[0][1] and not r[0][3]                                        # cảnh báo kéo dài từ trước: không phải bật mới
    y = np.array([0, 0, 0, 0, 1, 1]); s = np.array([0.1, 0.2, 0.3, 0.9, 0.8, 0.95])
    assert tpr_at_fpr(y, s, 0.0)[0] == 0.5 and tpr_at_fpr(y, s, 0.25)[0] == 1.0
    assert list(filt_per_video(np.array([1, 1, 1, 1, 1, 0, 0], np.uint8), np.zeros(7, int))) == [0, 0, 0, 0, 1, 1, 1]


if __name__ == "__main__":
    _self_check()
    main()
