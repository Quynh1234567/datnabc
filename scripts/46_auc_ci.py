#!/usr/bin/env python3
"""KTC 95 % CHO AUC IITB-CORRIDOR CỦA MÔ HÌNH CUỐI (Bảng 3-15) – chỉ đánh giá, không huấn luyện lại.

Cùng dữ liệu với 37_train_scene.py: đặc trưng số nguyên trong cache outputs_hw, mô hình outputs_scene.
Bootstrap lấy mẫu lại theo VIDEO (khung trong một video tương quan, không lấy lẻ khung).

    python scripts/46_auc_ci.py --config configs/hw.yaml
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
from sklearn.metrics import roc_auc_score  # noqa: E402

from ocsvm_fpga.cli import base_parser, get_splits, setup  # noqa: E402
from ocsvm_fpga.evaluation.metrics import bootstrap_auc_ci  # noqa: E402
from ocsvm_fpga.features.pipeline import load_split  # noqa: E402
from ocsvm_fpga.models.base import AnomalyDetector  # noqa: E402


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--model", default="outputs_scene/models/detector.joblib")
    ap.add_argument("--boot", type=int, default=1000)
    args = ap.parse_args()
    cfg, src_out, log, rng = setup(args, "46_auc_ci")
    te = load_split(get_splits(cfg, src_out, rng)["test"], cfg, src_out)
    if te.get("y") is None or not len(te["X"]):
        sys.exit("Không đọc được đặc trưng test IITB – chạy với --config configs/hw.yaml như 37_train_scene.py")
    det = AnomalyDetector.load(ROOT / args.model)
    y, vid = te["y"], te["video_id"]
    log.info(f"Mô hình {args.model}: {det.model.n_sv} SV · test {len(y)} cặp, {len(np.unique(vid))} video")
    for tag, s in (("thô", det.score(te["X"], vid, smooth=False)), ("làm mượt", det.score(te["X"], vid))):
        lo, hi = bootstrap_auc_ci(y, s, vid, n_boot=args.boot)
        log.info(f"AUC IITB {tag}: {roc_auc_score(y, s):.4f}  KTC 95 % {lo:.4f}–{hi:.4f}  ({args.boot} lần)")


if __name__ == "__main__":
    main()
