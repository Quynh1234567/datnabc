# esp32_full_bench – toàn bộ chuỗi FPGA chạy trên ESP32-S3 (mốc so sánh tăng tốc)

FPGA làm cho mỗi cặp ảnh: **DERIV → HS_ITER (64 vòng) → FEAT (48 z) → OC-SVM (f_q, cờ)**.
Firmware này chạy đúng chuỗi đó trên ESP32-S3 (240 MHz, 1 lõi), bằng số nguyên **khớp từng bit** với FPGA,
rồi đo từng khối và cả chuỗi. Bản `esp32_hs_bench` cũ chỉ đo tới FEAT; bản này thêm OC-SVM và đo liền mạch.

```
firmware/esp32_full_bench/main/
├── hs_core.c/.h        DERIV, HS_ITER, FEAT số nguyên (bản sao của esp32_hs_bench, không sửa)
├── ocsvm_q.c/.h        OC-SVM số nguyên, khớp bit ocsvm_core.v
├── app_main.c          đo deriv / iter / feat / ocsvm / chain, SRAM và PSRAM, tự kiểm khớp bit
├── pc_check.c          chạy cùng chuỗi trên PC (script 40 tự gọi nếu có gcc), không nạp lên ESP32
├── test_vectors.h      SINH TỰ ĐỘNG – ảnh, u, v, z Golden của một ca IITB
└── ocsvm_vectors.h     SINH TỰ ĐỘNG – mô hình OC-SVM đang nạp trên FPGA (rtl/build) + f_q Golden
```

## Chạy

```powershell
python scripts/40_esp32_full_vectors.py --config configs/hw.yaml          # sinh 2 header, tự kiểm bằng Python (+ gcc nếu có)
cd firmware/esp32_full_bench
idf.py set-target esp32s3
idf.py build flash monitor
```

Lưu log: trong monitor bấm **Ctrl+T rồi Ctrl+L** trước khi reset board (monitor ghi ra file .txt trong thư mục
hiện tại), hoặc chờ dòng `DONE` rồi bôi đen toàn bộ, dán vào `logs/esp32_full.txt`.

Log cuối:

```
=== TOM TAT TOAN CHUOI (trung vi 5 lan, ESP32-S3 240 MHz, 1 loi, N = 64 vong, ca case_01, 109 SV) ===
mem      DERIV ms   HS_ITER ms    FEAT ms     OCSVM ms     Tong4 ms     CHUOI ms
sram          …            …          …            …            …            …
psram         …            …          …            …            …            …
KET LUAN: khop tung bit voi FPGA/Golden (u, v, z, f_q, co): sram=DAT psram=DAT ocsvm_test=DAT
```

- `ocsvm_test=DAT`: 50 véc-tơ `test_input.mem` (có cả bình thường và bất thường) cho đúng điểm Golden. Ca IITB
  case_01 chuyển động lớn nên mọi kernel ≈ 0; 50 véc-tơ này đảm bảo OC-SVM được kiểm cả khi kernel khác 0.
- OC-SVM rất nhanh nên mỗi lần đo lặp 100 lần rồi chia, số in ra là thời gian **một** lần.
- Sau đó: `python scripts/41_full_accel_report.py --esp32-log logs/esp32_full.txt --fpga-log …` (xem script 41).

Đổi mô hình (vd mô hình train với dữ liệu camera): chạy lại 04/15 export, rồi script 40 với `--config` và
`--build` tương ứng, build lại firmware.
