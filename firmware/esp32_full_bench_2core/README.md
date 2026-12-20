# esp32_full_bench_2core – A1: chuỗi FPGA trên ESP32-S3, 1 lõi so với 2 lõi

Giống `esp32_full_bench` (cùng `hs_core.c`, cùng véc-tơ, cùng mô hình 114 SV), thêm bản 2 lõi:
HS_ITER chia theo hàng (lõi 0: hàng 0–59, lõi 1: hàng 60–119), hai lõi chờ nhau ở mỗi vòng.
DERIV, FEAT, OC-SVM vẫn 1 lõi (chiếm khoảng 2,5 % thời gian ở bản 1 lõi).
HS_ITER đo 3 biến thể: 1 lõi từ flash (như báo cáo), 1 lõi từ IRAM, 2 lõi từ IRAM. Dòng WAIT cho thời gian mỗi lõi chờ lõi kia.
Kết quả 2 lõi đã kiểm khớp từng bit với `hs_iter` trên PC (ca IITB + 30 cặp ảnh ngẫu nhiên, ThreadSanitizer sạch).

## Chạy (chỉ cần ESP32-S3, không cần FPGA, không cần camera)

```powershell
cd D:\datn\ocsvm_anomaly_fpga\firmware\esp32_full_bench_2core
idf.py set-target esp32s3
idf.py build flash monitor
```

Chờ dòng `DONE` (khoảng 30 s), bôi đen toàn bộ log từ `#INFO bench=a1_2core` tới `DONE`,
lưu vào `logs/esp32_a1_2core.txt` và gửi lại.

Cần thấy:
- `worker_core=1 main_core=0` (hai lõi thật)
- `KET LUAN: khop tung bit voi FPGA/Golden: sram=DAT psram=DAT`
- bảng `TOM TAT A1` có cột 1 lõi và 2 lõi. Cột 1 lõi phải gần số cũ (HS_ITER 879,3 ms, chuỗi 901,4 ms SRAM).
