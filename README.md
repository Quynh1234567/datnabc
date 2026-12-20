# Bộ tăng tốc phần cứng phát hiện hành vi bất thường bằng One-Class SVM trên FPGA

Mã nguồn đồ án tốt nghiệp "Thiết kế bộ tăng tốc phần cứng phát hiện hành vi bất thường trong giám sát an ninh sử dụng thuật toán One-Class SVM trên FPGA", Khoa Kỹ thuật Điện tử 1, Học viện Công nghệ Bưu chính Viễn thông, 2026.

Nhóm thực hiện: Dương Thị Quỳnh (B22DCDT258), Nguyễn An Ninh (B22DCDT209). Giảng viên hướng dẫn: TS. Nguyễn Trung Hiếu.

Toàn bộ chuỗi từ hai ảnh xám đến cờ bất thường chạy trên kit Tang Nano 20K (GW2AR-LV18QN88C8/I7): luồng quang Horn-Schunck 64 vòng, 48 đặc trưng chuyển động và One-Class SVM nhân RBF. ESP32-S3 chỉ thu ảnh từ camera OV5640, lọc Gauss và gửi ảnh qua SPI. Máy tính chỉ hiển thị kết quả FPGA gửi lên qua UART.

## Kết quả chính

Số liệu lấy từ báo cáo đồ án (Chương III), bitstream cuối, mô hình 114 véc-tơ hỗ trợ.

| Thông số | Giá trị |
|---|---|
| Tần số làm việc / Fmax sau đặt-đi dây (Gowin) | 63 MHz / 73,788 MHz |
| Thời gian một cặp khung 160 × 120 (trường T, mô phỏng và đo trên bo) | 49,489 ms, nhỏ hơn chu kỳ khung 80 ms |
| Tốc độ camera | 12,5 khung/s, không bỏ cặp nào (3 803 cặp liên tiếp) |
| Tăng tốc so với ESP32-S3 240 MHz, cùng thuật toán, khớp từng bit | 18,2× (một lõi, SRAM), 12,5× (hai lõi, SRAM) |
| Lõi OC-SVM (8 PE, 114 SV × 48 chiều) | 696 chu kỳ, 11,05 µs |
| Tài nguyên | Logic 67 %, FF 46 %, BSRAM 42/46 (92 %), DSP 16,5/24 (69 %), 13 chân I/O |
| Công suất | Gowin ước lượng 0,503 W cho chip, đo cả kit khi chạy 0,741 W |
| Khớp Golden Model | 48 đặc trưng, f_q và cờ khớp từng bit trong mô phỏng toàn hệ thống và 448/448 cặp phát lại trên bo |
| AUC IITB-Corridor (điểm thô, offline) | 0,7252 (KTC 95 %: 0,682–0,766), nhóm chạy đột ngột và rượt đuổi 0,9318 |
| AUC cảnh tự quay trong lớp học | 0,6710, bắt 18/28 lần chạy ở ngưỡng mặc định |

Giới hạn của các số trên nằm ở mục 3.5.2 của báo cáo. Tóm tắt ở cuối README này.

## Kiến trúc

```text
OV5640 ──DVP──► ESP32-S3 ──SPI 8 MHz──► Tang Nano 20K (GW2AR-18, 63 MHz) ──UART 115 200──► Máy tính
 YUV422          lấy kênh Y               SDRAM 4 slot khung                                 hiển thị,
 160×120         Gauss 5×5 số nguyên      đạo hàm → 64 vòng Horn-Schunck (Q6.6)              ghi dữ liệu
 12,5 fps        5 gói/khung              48 đặc trưng [ū, v̄, |v|] × 4×4 ô → log → z-score
                 JPEG xem trước ─USB─►    OC-SVM 8 PE, nhân RBF bằng bảng exp → f_q, cờ A
                                          bộ lọc 5/7 → cảnh báo L, LED xanh/đỏ
```

Mỗi khung 19 200 byte được gửi thành 5 gói SPI. Mỗi gói mở đầu bằng 4 byte `A5, cờ RESET, số gói, số khung`. FPGA ghép khung mới với khung ngay trước rồi tính. Đạo hàm được tính lại ở mỗi vòng từ ảnh gốc trong SDRAM vì không đủ BSRAM để lưu (1,2 Mbit so với 828 Kbit của chip). Tốc độ cả chuỗi bị giới hạn bởi băng thông đọc SDRAM, khoảng 2,54 chu kỳ cho mỗi điểm ảnh mỗi vòng.

Khi cấp nguồn, FPGA tự kiểm tra SDRAM và gửi dòng `SD E=0000 W=0800 K=3F` (K là tần số MHz, hệ 16). Sau đó mỗi cặp khung có một dòng:

```text
HS N=… Q=… C=… T=… F=… A=… S=… Z=… D=… R=… L=… ZV=<48 giá trị z>
```

| Trường | Ý nghĩa (hệ 16) |
|---|---|
| N, Q | Số thứ tự kết quả, số thứ tự khung thứ hai |
| C, T | Số chu kỳ khối Horn-Schunck, số chu kỳ toàn chuỗi (T − C = 696) |
| F | 32 bit thấp của f_q, giá trị thực F / 2³⁰ |
| A, L | Cờ bất thường của cặp, cảnh báo sau bộ lọc 5/7 |
| S, D, R | Số lần bão hòa u, v, số cặp bị bỏ, số khung đã nhận |
| Z, ZV | Tổng 48 giá trị z, 48 giá trị z dạng Q5.10 (bitstream cuối luôn in) |

## Cấu trúc thư mục

| Đường dẫn | Nội dung |
|---|---|
| `fpga_gowin/hs_scene_fast_LED_57_neg/` | Project Gowin của bitstream cuối (P = 8, 63 MHz, bộ lọc 5/7, LED ngoài, chốt dữ liệu SDRAM ở cạnh xuống). RTL cuối nằm trong `src/` của thư mục này |
| `fpga_gowin/hs_scene_fast_LED_57_neg_P1`, `_P4`, `_P16` | Ba cấu hình dùng cho khảo sát số PE (Bảng 3-9). Chỉ khác `ocsvm_core.v` và `hs_system_top.v` |
| `fpga_gowin/hs_scene_fast_LED`, `hs_scene_fast_LED_57` | Hai phiên bản trước: chưa có bộ lọc 5/7, và có 5/7 nhưng chốt SDRAM ở cạnh lên |
| `rtl/src/` | RTL gốc bản 54 MHz: `hs/` (đạo hàm, lặp HS, trích đặc trưng), `sys/` (SPI, SDRAM, top), `ocsvm_core.v` |
| `rtl_fast/` | Bốn file sửa để đạt 63 MHz (`hs_iter.v`, `hs_deriv.v`, `hs_pll.v`, `hs_system_top.v`) và testbench toàn hệ thống `sim/tb_hs_system_fast.v` |
| `rtl/sim/` | Testbench từng khối (`tb_hs_deriv`, `tb_hs_iter`, `tb_hs_feat`, `tb_ocsvm_core`…) |
| `rtl/build_scene/` | Tham số của mô hình cuối cho mô phỏng (`sv_lanes.mem`, `alpha.mem`, `exp_lut.mem`, `ocsvm_params.vh`) |
| `src/ocsvm_fpga/` | Gói Python: đọc dữ liệu, trích đặc trưng, huấn luyện, lượng hóa, xuất tham số. `hwmodel/` là Golden Model số nguyên của ESP32 và FPGA (`preproc_q.py`, `hs_q.py`) |
| `scripts/` | Các bước của quy trình, đánh số theo thứ tự làm (xem bảng dưới) |
| `configs/` | `hw.yaml` (đặc trưng số nguyên của phần cứng, ra `outputs_hw/`), `scene.yaml` (mô hình cuối, ra `outputs_scene/`), `default.yaml` (tham số gốc), `synthetic.yaml` |
| `firmware/esp32_demo/` | Firmware chạy demo: OV5640, khóa 12,5 fps, khóa AEC/AGC/AWB, Gauss, SPI, JPEG xem trước |
| `firmware/esp32_replay/` | Firmware phát lại khung IITB-Corridor từ máy tính vào FPGA |
| `firmware/esp32_full_bench/`, `esp32_full_bench_2core/` | Bản C của cả chuỗi để đo thời gian trên ESP32-S3 (một lõi, hai lõi) |
| `tests/` | Kiểm thử đơn vị Python |

Các thư mục firmware còn lại (`esp32_app`, `esp32_features`, `esp32_preproc`, `esp32_hs_bench`, `esp32_camtest`, `esp32_camview`, `esp32_cam_timing`) thuộc các giai đoạn trước, khi đặc trưng còn tính trên ESP32 hoặc máy tính.

## Cài đặt

Python 3.9 trở lên:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
```

Công cụ phần cứng dùng trong đồ án: Gowin EDA V1.9.11 (tổng hợp, đặt-đi dây, nạp), Vivado XSim hoặc Icarus Verilog (mô phỏng), ESP-IDF 5.3 (firmware).

## Dữ liệu

Thư mục `data/` không có trong repo (bị `.gitignore`).

```text
data/
├── IITB-Corridor/
│   ├── Train/        # video bình thường
│   └── Test/         # video kiểm tra và nhãn
└── scene/            # dữ liệu tự quay bằng OV5640, ghi qua FPGA (scripts/36_record_scene.py)
    ├── normal/  abnormal/
    └── test/normal/  test/abnormal/
```

IITB-Corridor có 25 khung/s nên mỗi cặp ghép khung t với t + 2. Camera chạy 12,5 khung/s và ghép hai khung liền nhau. Hai khung của một cặp luôn cách nhau 80 ms ở cả hai nguồn.

## Quy trình

### 1. Trích đặc trưng và huấn luyện

```bash
# Đặc trưng tính bằng đúng chuỗi số nguyên của phần cứng
python scripts/01_extract_features.py --config configs/hw.yaml --jobs 8
python scripts/02_train.py            --config configs/hw.yaml
python scripts/03_evaluate.py         --config configs/hw.yaml

# Mô hình cuối: IITB-Corridor + dữ liệu tự quay (30 % tập học), ra outputs_scene/
python scripts/37_train_scene.py --config configs/hw.yaml
python scripts/04_export_fpga.py --config configs/hw.yaml --set project.output_dir=outputs_scene
```

Mô hình dùng `OneClassSVM(kernel="rbf")` của scikit-learn với ν = 0,02, γ = 0,042. Tập học được thay bằng các tâm MiniBatchKMeans và huấn luyện lại đến khi số véc-tơ hỗ trợ dưới 128 (mô hình cuối có 114). Đặc trưng qua hàm nén g(x) = c · sign(x) · ln(1 + |x|/c) với c = 0,5 rồi chuẩn hóa z-score.

`04_export_fpga.py` sinh `sv.mem`, `alpha.mem`, `exp_lut.mem`, `log_lut.mem`, `scaler_mean_q.mem`, `scaler_inv_q.mem`, `ocsvm_params.vh`, `hs_params.vh` và véc-tơ kiểm tra. Ngưỡng `THR_q` là hằng số trong `ocsvm_params.vh`, đổi ngưỡng phải tổng hợp lại.

### 2. Golden Model và mô phỏng RTL

```bash
python scripts/20_hs_golden.py --selftest                                # không cần dữ liệu
python scripts/15_export_rtl.py --config configs/scene.yaml --out rtl/build_scene --lanes 8
python scripts/24_hs_rtl_sim.py --config configs/hw.yaml                 # Icarus: deriv, iter1, feat
python scripts/39_vivado_fast.py                                         # Vivado XSim, toàn hệ thống 63 MHz
```

Testbench so từng bit với Golden Model. Bốn mức kiểm chứng trong báo cáo: `tb_hs_deriv` 16/16, `tb_hs_iter` 1 vòng 16/16, 64 vòng 4/4, `tb_hs_system_fast` 1/1 (case_01). Kết quả in mẫu: `rtl_fast/sim/ket_qua_mau_63MHz.txt`.

### 3. Tổng hợp và nạp FPGA

Mở `fpga_gowin/hs_scene_fast_LED_57_neg/hs_demo.gprj` trong Gowin EDA, chạy Synthesize và Place & Route, rồi nạp `impl/pnr/hs_demo.fs` bằng Gowin Programmer ở chế độ External Flash.

`scripts/38_gowin_fast.py` dựng project 63 MHz từ `rtl/src` + `rtl_fast`, nhưng bản dựng ra chưa có bộ lọc 5/7, LED ngoài và thay đổi chốt SDRAM ở cạnh xuống. Các thay đổi này chỉ có trong `fpga_gowin/hs_scene_fast_LED_57_neg/src/`. Khi huấn luyện lại mô hình, chép các tệp `.mem` và `.vh` mới vào thư mục `src/` đó rồi tổng hợp lại.

### 4. Firmware ESP32-S3

```bash
cd firmware/esp32_demo
idf.py set-target esp32s3
idf.py build flash monitor
```

Chân và tham số nằm trong `idf.py menuconfig`, mục "Demo 1 (ĐATN)". Giá trị đang dùng trong `sdkconfig`:

| Tín hiệu | ESP32-S3 | Tang Nano 20K |
|---|---|---|
| SPI SCLK | GPIO20 | chân 52 |
| SPI MOSI | GPIO21 | chân 53 |
| SPI CS | GPIO47 | chân 71 |
| UART kết quả | | chân 69 → BL616 → cổng COM |
| LED xanh / đỏ (cảnh báo 5/7) | | chân 30 / 31 |

Hai bo cùng mức 3,3 V, nối thêm dây GND chung. Console ESP32-S3 chạy 2 000 000 baud.

### 5. Chạy demo và đo trên bo

```bash
# Giao diện web tại http://127.0.0.1:8000 (thêm --mock để chạy không cần board)
python scripts/37_web_demo.py --fpga COM9 --esp COM5 --esp-baud 2000000 --open

# Phát lại khung IITB-Corridor qua ESP32-S3 (firmware esp32_replay) vào FPGA, so từng cặp với Golden Model
python scripts/34d_fpga_replay.py --esp COM5 --fpga COM9 --videos 000286 --per-video 0 --require-z --show

# Ghi dữ liệu cảnh thật qua FPGA để huấn luyện lại
python scripts/36_record_scene.py --fpga COM9 --label normal --minutes 5
```

Trên Windows có thể nhấp đúp `DEMO1_LAUNCHER.bat` để mở launcher có nút cho các bước trên. Cấu hình launcher lưu ở `demo1_launcher.json`.

### 6. Đánh giá

| Script | Kết quả |
|---|---|
| `scripts/46_auc_ci.py` | Khoảng tin cậy AUC bootstrap theo video |
| `scripts/47_event_metrics.py` | Phát hiện theo lần chạy, độ trễ, TPR ở FPR 1/3/5 %, AUC theo loại hành vi |
| `scripts/44_test_scene_model.py` | So mô hình trên tập kiểm tra cảnh thật |
| `scripts/41_full_accel_report.py` | Bảng tăng tốc ESP32-S3 so với FPGA từ log `esp32_full_bench` và log mô phỏng |
| `scripts/48_pe_sweep.py` | Khảo sát số PE bằng iverilog và Yosys |
| `scripts/22_hs_iter_sweep.py` | Ảnh hưởng của số vòng Horn-Schunck |

Kiểm thử đơn vị: `python -m unittest discover tests -v`.

## Hạn chế

- Tỉ lệ phát hiện trên cảnh thật còn thấp: 11,4 % số cặp ở ngưỡng mặc định, 17,9 % ở ngưỡng hiệu chỉnh. Tập kiểm tra cảnh thật chỉ có 3 video quay trong một lớp học.
- Đặc trưng đo vận tốc theo điểm ảnh. Người đi sát camera cho đặc trưng gần giống người chạy ở xa. Các bất thường có vận tốc gần người đi bộ (BagExchange, AUC 0,5646) phân biệt kém.
- Cận dưới KTC 95 % của AUC IITB-Corridor (0,682) thấp hơn mục tiêu 0,70.
- `THR_q` và tham số bộ lọc 5/7 là hằng số trong bitstream. UART chỉ gửi 32 bit thấp của f_q, nên máy tính hiển thị đúng khi |f_q| < 2.
- BSRAM đã dùng 92 %, chưa tăng được độ phân giải hay số véc-tơ hỗ trợ vượt 128. Bộ điều khiển SDRAM không đọc theo cụm.
- Hệ số tăng tốc so với bản C chưa dùng SIMD của ESP32-S3.

## Ghi chú về mã nguồn

- `scripts/37_web_demo.py` dùng `http.server` của thư viện chuẩn. Giao diện web FastAPI 5 trang mô tả ở mục 3.3.2 của báo cáo chưa có trong repo.
- Một số chú thích cũ chưa cập nhật theo bản cuối: `hs_demo.sdc` và `hs_pll.v` ghi 54 MHz (tần số thật do `CLK_HZ = 63000000` trong `hs_demo_top.v` quyết định), `hs_demo.cst`, `Kconfig.projbuild` và docstring `26_gowin_system.py` ghi SCLK là GPIO14 (giá trị dùng thật là GPIO20 trong `sdkconfig`). Launcher mặc định `clk = 54`, `esp_baud = 921600`.
- `tests/test_grid_flow.py::test_signature_backward_compatible` đang lỗi: hash cache của đặc trưng hiệp biến (nhánh thí nghiệm cũ) đã đổi. Các kiểm thử còn lại (20/21) chạy qua.
- Thư mục gốc còn các tệp làm việc (`*.patch`, `vivado*.log`, `vivado*.jou`, `firmware/esp32_demo - Copy/`, `fpga_gowin/New folder/`) không cần cho việc dựng lại.

## Tài liệu tham khảo

- B. Schölkopf et al., "Estimating the Support of a High-Dimensional Distribution", Neural Computation, 2001.
- B. K. P. Horn, B. G. Schunck, "Determining Optical Flow", Artificial Intelligence, 1981.
- R. Rodrigues et al., "Multi-timescale Trajectory Prediction for Abnormal Human Activity Detection", WACV 2020 (bộ dữ liệu IITB-Corridor).
- Danh mục đầy đủ: báo cáo đồ án, mục Tài liệu tham khảo.
