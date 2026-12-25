"""Tìm cặp ảnh CHƯA lọc Gauss của case_01. Đặt file này ở thư mục gốc của repo rồi chạy:
    python lay_anh_goc_case01.py
Chỉ đọc dữ liệu có sẵn, ghi ra đúng một file case_01_goc.npz."""
import sys
from pathlib import Path
import numpy as np

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R / "src" / "ocsvm_fpga" / "hwmodel"))
from preproc_q import crc32, gauss5_q

VIDEO_CRC = 3327790004                 # cặp ảnh case_01 đang dùng trong video (test_vectors.h, mô hình 114 SV)


def mem(hs, n):
    v = [int(s, 16) for s in (hs / "case_01" / n).read_text(encoding="utf-8", errors="ignore").splitlines()
         if s.strip() and not s.strip().startswith("//")]
    return np.array(v, np.uint8).reshape(120, 160)


bo = [R / d / "fpga" / "hs" for d in ("outputs_scene", "outputs_hw")]
bo = [h for h in bo if (h / "case_01" / "img1.mem").exists()]
if not bo:
    sys.exit("Không thấy outputs_scene hay outputs_hw. Hãy đặt script ở thư mục gốc của repo (ocsvm_anomaly_fpga).")
dung = []
for h in bo:
    ok = crc32(np.stack([mem(h, "img1.mem"), mem(h, "img2.mem")])) == VIDEO_CRC
    print(h.relative_to(R), "->", "TRÙNG ảnh case_01 trong video" if ok else "KHÁC ảnh case_01 trong video")
    dung += [h] if ok else []
hs = (dung or bo)[0]                       # không bộ nào trùng thì lấy bộ mới nhất, outputs_scene
print("Dùng bộ:", hs.relative_to(R))
a, b = mem(hs, "img1.mem"), mem(hs, "img2.mem")
idx = (hs / "index.md").read_text(encoding="utf-8") if (hs / "index.md").exists() else ""
print("index.md:", next((s for s in idx.splitlines() if s.startswith("| 01 |")), "không có dòng 01"))
# ảnh gốc 160x120 do pipeline.load_sensor_frames lưu; xem trước các video có tên trong index.md
files = sorted((f for d in ("outputs", "outputs_hw", "outputs_scene") for f in (R / d / "frames").rglob("*.npz")),
               key=lambda f: f.stem not in idx)
print(len(files), "file cache ảnh gốc")
for f in files:
    d = np.load(f)
    F = d["frames"]
    if F.shape[1:] != (120, 160):
        continue
    for i in np.where(np.abs(F.mean((1, 2)) - a.mean()) < 2)[0]:      # Gauss gần như không đổi độ sáng trung bình
        if (gauss5_q(F[i]) == a).all():
            for j in range(i + 1, min(i + 4, len(F))):
                if (gauss5_q(F[j]) == b).all():
                    np.savez_compressed(R / "case_01_goc.npz", img1=F[i], img2=F[j], video=f.stem,
                                        khung=[int(d["frame_idx"][i]), int(d["frame_idx"][j])])
                    print(f"TÌM THẤY: video {f.stem}, khung {d['frame_idx'][i]} và {d['frame_idx'][j]}.",
                          "Lọc lại khớp từng điểm với case_01. Đã ghi case_01_goc.npz")
                    sys.exit()
sys.exit("Không tìm thấy trong cache. Gửi giúp dòng index.md ở trên và video gốc tương ứng.")
