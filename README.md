# Bộ tăng tốc phần cứng phát hiện hành vi bất thường bằng One-Class SVM trên FPGA

Mã nguồn đồ án tốt nghiệp "Thiết kế bộ tăng tốc phần cứng phát hiện hành vi bất thường trong giám sát an ninh sử dụng thuật toán One-Class SVM trên FPGA", Khoa Kỹ thuật Điện tử 1, Học viện Công nghệ Bưu chính Viễn thông, 2026.

Nhóm thực hiện: Dương Thị Quỳnh (B22DCDT258), Nguyễn An Ninh (B22DCDT209). Giảng viên hướng dẫn: TS. Nguyễn Trung Hiếu.

## Thư mục này dùng để làm gì

Thư mục chứa toàn bộ phần việc của đồ án, từ dữ liệu video đến mạch chạy trên bo:

1. Huấn luyện mô hình One-Class SVM bằng Python trên video chỉ có hành vi bình thường.
2. Lượng hóa mô hình sang số nguyên và xuất tham số cho phần cứng. Golden Model bằng Python là chuẩn để so từng bit.
3. Mạch Verilog tính từ hai ảnh xám ra cờ bất thường, chạy trên kit Tang Nano 20K (GW2AR-LV18QN88C8/I7).
4. Firmware ESP32-S3 thu ảnh từ camera OV5640, lọc Gauss và gửi ảnh sang FPGA qua SPI.
5. Chương trình trên máy tính hiển thị kết quả, phát lại video để kiểm chứng, đo và đánh giá.

Trong hệ thống hoàn chỉnh, toàn bộ phép tính phát hiện nằm trên FPGA. Máy tính chỉ hiển thị.

**Tìm nhanh các phần dùng trong bản cuối:**

| Cần tìm | Nằm ở |
|---|---|
| RTL và project Gowin của bitstream cuối | `fpga_gowin/hs_scene_fast_LED_57_neg/` |
| Mô hình cuối (114 véc-tơ hỗ trợ) | `outputs_scene/`, tham số cho mô phỏng ở `rtl/build_scene/` |
| Golden Model | `src/ocsvm_fpga/hwmodel/` và `src/ocsvm_fpga/quantization/golden_model.py` |
| Firmware chạy demo | `firmware/esp32_demo/` |
| Giao diện web | `fpga-anomaly-web/` (mở bằng `MO_WEB.bat`) |
| Phát lại 448 cặp trên bo | `scripts/34d_fpga_replay.py`, kết quả ở `outputs_scene/replay/20261217_110328/` |
| Mô phỏng Vivado của bản cuối | `outputs_scene/vivado_neg/` |

## Kết quả chính

Số liệu lấy từ báo cáo đồ án (Chương III), bitstream cuối, mô hình 114 véc-tơ hỗ trợ.

| Thông số | Giá trị |
|---|---|
| Tần số làm việc / Fmax sau đặt-đi dây (Gowin) | 63 MHz / 73,788 MHz |
| Thời gian một cặp khung 160 × 120 (trường T, mô phỏng và đo trên bo) | 49,489 ms, nhỏ hơn chu kỳ khung 80 ms |
| Tốc độ camera | 12,5 khung/s, 3 803 kết quả liên tiếp, không bỏ cặp nào |
| Tăng tốc so với ESP32-S3 240 MHz, cùng thuật toán, khớp từng bit | 18,2× (một lõi, SRAM), 12,5× (hai lõi, SRAM) |
| Lõi OC-SVM (8 PE, 114 SV × 48 chiều) | 696 chu kỳ, 11,05 µs |
| Tài nguyên | Logic 67 %, FF 46 %, BSRAM 42/46 (92 %), DSP 16,5/24 (69 %), 13 chân I/O |
| Công suất | Gowin ước lượng 0,503 W cho chip, đo cả kit khi chạy 0,741 W |
| Khớp Golden Model | 48 đặc trưng, f_q và cờ khớp từng bit trong mô phỏng toàn hệ thống và 448/448 cặp phát lại trên bo |
| AUC IITB-Corridor (điểm thô, offline) | 0,7252 (KTC 95 %: 0,682–0,766), nhóm chạy đột ngột và rượt đuổi 0,9318 |
| AUC cảnh tự quay trong lớp học | 0,6710, bắt 18/28 lần chạy ở ngưỡng mặc định |

448/448 nghĩa là FPGA tính giống Golden Model, không phải tỉ lệ phát hiện đúng.

## Kiến trúc

```text
OV5640 ──DVP──► ESP32-S3 ──SPI 8 MHz──► Tang Nano 20K (63 MHz) ──UART 115 200──► Máy tính
 YUV422          lấy kênh Y               SDRAM: 4 ô chứa khung                   hiển thị,
 160×120         Gauss 5×5 số nguyên      đạo hàm và 64 vòng Horn-Schunck (Q6.6)  ghi dữ liệu
 12,5 fps        5 gói/khung              48 đặc trưng: 16 ô × [u, v, |v|]
                 JPEG xem trước ─USB─►    nén log, chuẩn hóa z-score
                                          OC-SVM 8 PE, nhân RBF tra bảng: f_q, cờ A
                                          bộ lọc 5/7: cảnh báo L, LED xanh/đỏ
```

Mỗi khung 19 200 byte được gửi thành 5 gói SPI, mỗi gói mở đầu bằng 4 byte `A5, cờ, số gói, số khung`. FPGA ghép khung mới với khung ngay trước rồi tính. Đạo hàm được tính lại ở mỗi vòng từ ảnh trong SDRAM vì không đủ BSRAM để lưu (1,2 Mbit so với 828 Kbit của chip). Tốc độ cả chuỗi bị giới hạn bởi băng thông đọc SDRAM, khoảng 2,54 chu kỳ cho mỗi điểm ảnh mỗi vòng.

Khi khởi động, FPGA tự kiểm tra SDRAM và gửi một dòng `SD E=0000 W=0800 K=3F` (E là số từ sai, K là tần số MHz, hệ 16). Sau đó mỗi cặp khung có một dòng:

```text
HS N=… Q=… C=… T=… F=… A=… S=… Z=… D=… R=… L=… ZV=<48 giá trị z>
```

| Trường | Ý nghĩa (hệ 16) |
|---|---|
| N, Q | Số thứ tự kết quả, số thứ tự khung thứ hai |
| C, T | Số chu kỳ khối Horn-Schunck, số chu kỳ toàn chuỗi (T − C = 696) |
| F | 32 bit thấp của f_q, giá trị thực là F / 2³⁰ |
| A, L | Cờ bất thường của cặp, cảnh báo sau bộ lọc 5/7 |
| S, D, R | Số lần bão hòa u, v, số cặp bị bỏ, số khung đã nhận |
| Z, ZV | Tổng 48 giá trị z, 48 giá trị z dạng Q5.10 (bitstream cuối luôn in vì `DUMP_Z = 1`) |

Bộ lọc 5/7 bật cảnh báo khi có từ 5 cờ trở lên trong 7 cờ gần nhất, tắt khi còn từ 1 cờ trở xuống.

## Cây thư mục

```text
ocsvm_anomaly_fpga/
├── configs/            cấu hình YAML cho các bước Python
├── scripts/            các bước chạy, đánh số gần theo thứ tự làm
├── src/ocsvm_fpga/     gói Python dùng chung cho mọi script
├── tests/              kiểm thử đơn vị Python
├── rtl/                RTL gốc 54 MHz, testbench, tham số mô phỏng
├── rtl_fast/           4 file sửa để chạy 63 MHz và testbench toàn hệ thống
├── fpga_gowin/         các project Gowin, có bitstream cuối
├── firmware/           các project ESP-IDF cho ESP32-S3
├── fpga-anomaly-web/   giao diện web FastAPI 5 trang
├── data/               video IITB-Corridor và dữ liệu tự quay (không đưa lên git)
├── outputs*/           kết quả sinh ra khi chạy script (không đưa lên git)
└── docs/reports/       bản lưu vài báo cáo JSON và đặc tả của mô hình cũ
```

## File ở thư mục gốc

| File | Chức năng |
|---|---|
| `DEMO1_LAUNCHER.bat` | Nhấp đúp để mở `scripts/demo1_launcher.py`, cửa sổ có nút cho từng bước |
| `demo1_launcher.json` | Cài đặt đã lưu của launcher: đường dẫn Vivado, Gowin, ESP-IDF, cổng COM, baud |
| `Makefile` | Lối tắt cho pipeline Python. Dùng `default.yaml` (mô hình số thực, ra `outputs/`), không phải mô hình cuối. `make clean` xóa cả `outputs/` |
| `requirements.txt`, `pyproject.toml` | Thư viện Python cần cài và khai báo gói `ocsvm-fpga` |
| `chay_luoi_2x2.bat`, `chay_luoi_2x2_gamma.bat` | Thí nghiệm lưới 2×2 thay cho 4×4, bản thứ hai dùng γ = 0,1667. Kết quả ở `outputs_grid/` |
| `lay_anh_goc_case01.py`, `case_01_goc.npz` | Script tìm cặp ảnh chưa lọc Gauss của ca mô phỏng case_01, và file nó tạo ra |
| `ANH_MAU_DEMO.md` | Ghi chú thêm ảnh xem trước màu và cách sửa lỗi f_q đứng yên |
| `CHINH_CANH_BAO.md`, `GIAM_BAO_DONG_GIA.md` | Ghi chú chỉnh cảnh báo và giảm báo động giả ở giai đoạn trước |
| `*.patch` | Bản vá đã làm: huấn luyện trên đặc trưng số nguyên (`a4_train_hw`), khoảng tin cậy AUC (`A2_auc_ci`), quét số vòng ở 63 MHz (`A4_iter_sweep_63MHz`), tóm tắt lần chạy demo (`A6_monitor_summary`) |
| `vivado*.jou`, `vivado*.log` | Nhật ký Vivado tự sinh, xóa được |

## `configs/`

Mọi cấu hình đều gộp lên trên `default.yaml`. Script chạy không có `--config` sẽ dùng `default.yaml`, tức mô hình số thực cũ.

| File | Chức năng |
|---|---|
| `default.yaml` | Toàn bộ tham số gốc: dữ liệu, tiền xử lý, Horn-Schunck, đặc trưng, ν, γ, ngưỡng, độ rộng bit. Ra `outputs/` |
| `hw.yaml` | Đặc trưng số nguyên đúng như phần cứng (`grid_flow_hw`). Ra `outputs_hw/` |
| `scene.yaml` | Giống `hw.yaml`, chỉ đổi thư mục ra thành `outputs_scene/` (mô hình cuối) |
| `synthetic.yaml` | Chạy thử nhanh trên dữ liệu giả |

## `src/ocsvm_fpga/`

| File | Chức năng |
|---|---|
| `cli.py`, `config.py`, `utils.py` | Tham số dòng lệnh chung, đọc YAML, ghi log và JSON |
| `data/dataset.py` | Tìm video IITB-Corridor, đọc nhãn, chia tập train/val/test |
| `data/video_reader.py` | Đọc video, cắt và thu nhỏ về ảnh xám 160×120, lọc Gauss |
| `features/optical_flow.py` | Horn-Schunck số thực (và Farneback để so sánh) |
| `features/grid_flow.py` | Đặc trưng theo lưới ô [u, v, \|v\|] và hàm nén log |
| `features/covariance.py` | Đặc trưng ma trận hiệp biến, hướng thử ban đầu, bản cuối không dùng |
| `features/pipeline.py` | Ghép các bước video → đặc trưng, lưu cache, chọn đường số thực hay số nguyên |
| `models/ocsvm.py` | Huấn luyện One-Class SVM: gom cụm MiniBatchKMeans rồi giảm số cụm đến khi còn không quá 128 véc-tơ hỗ trợ |
| `models/ls_ocsvm.py` | LS-OC-SVM, chỉ để so sánh |
| `models/base.py` | Chuẩn hóa z-score, nhân RBF, gói mô hình hoàn chỉnh kèm ngưỡng |
| `models/training.py` | Điều phối huấn luyện và chọn ngưỡng theo phân vị |
| `evaluation/metrics.py`, `evaluation/events.py` | AUC, EER, F1, bootstrap, biểu đồ; cảnh báo có trễ và chỉ số theo sự kiện |
| `quantization/fixed_point.py`, `golden_model.py` | Đổi số thực sang số nguyên; Golden Model của lõi OC-SVM |
| `hwmodel/preproc_q.py` | Golden Model của Gauss 5×5 số nguyên và kiểm tra khung tối trên ESP32-S3 |
| `hwmodel/hs_q.py` | Golden Model số nguyên của phần trích đặc trưng trên FPGA: đạo hàm, 64 vòng lặp, 48 đặc trưng, log, z-score |
| `hwmodel/hs_export.py` | Xuất `hs_params.vh`, bảng log, scaler và véc-tơ kiểm thử từng tầng cho testbench |
| `export/fpga_exporter.py` | Xuất mô hình OC-SVM: `.mem`, `.coe`, `.vh`, `.h` |

`tests/` gồm `test_features.py`, `test_grid_flow.py`, `test_quantization.py`, `test_events.py`.

## `scripts/`

Số thứ tự có chỗ trùng (29, 34, 36, 37, 48) và không có số 51.

### Dữ liệu, huấn luyện, xuất mô hình

| Script | Chức năng |
|---|---|
| `00_inspect_dataset.py` | Đếm video, độ phân giải, fps, nhãn và chia tập |
| `01_extract_features.py` | Trích đặc trưng mọi video, lưu cache |
| `02_train.py` | Huấn luyện One-Class SVM và chọn ngưỡng |
| `03_evaluate.py` | Tính AUC, EER, F1, chỉ số theo sự kiện, vẽ biểu đồ |
| `04_export_fpga.py` | Lượng hóa, kiểm bằng Golden Model, xuất file cho FPGA và ESP32 |
| `05_infer_video.py` | Chạy mô hình trên một video hoặc webcam, ghi video có khung và nhãn |
| `06_verify_mem_files.py` | Tính lại f_q chỉ từ các file `.mem` và `.vh` đã xuất để kiểm độc lập |
| `07_check_c_port.py` | So thư viện C `firmware/esp32_features` với Python |
| `08_annotate_videos.py` | Công cụ gán nhãn khung bất thường |
| `run_pipeline.py` | Chạy liền các bước 00 đến 04 |
| `make_synthetic_dataset.py` | Sinh video giả để thử pipeline |
| `fix_split_paths.py` | Sửa đường dẫn video trong `splits.json` khi chuyển thư mục |

### Thí nghiệm chọn phương án

| Script | Chức năng |
|---|---|
| `09_compare_features.py` | So các loại đặc trưng: hiệp biến, lưới, Farneback |
| `10_prepare_umn.py`, `11_prepare_folder_dataset.py`, `13_prepare_unm_full.py` | Chuẩn bị bộ dữ liệu UMN và bộ dạng hai thư mục. Dữ liệu này hiện không có trong `data/` |
| `12_cross_dataset_eval.py` | Đem mô hình IITB-Corridor thử trên UMN |
| `22_hs_iter_sweep.py` | Ảnh hưởng của số vòng Horn-Schunck |
| `31_tune_false_alarm.py`, `32_tune_alarm.py` | Thử tham số huấn luyện và tham số cảnh báo để giảm báo giả |
| `35_resolution_sweep.py` | So độ chính xác theo độ phân giải, chỉ phần mềm |
| `48_pe_sweep.py`, `48_pe_plot.py` | Khảo sát số PE bằng iverilog và Yosys (`48_pe_sweep.py` cần 3 tham số đường dẫn), rồi vẽ biểu đồ |
| `49_q_sweep_collect.py` | Gom kết quả ba định dạng u, v: Q5.5, Q6.6, Q7.7 |
| `52_khao_sat_phan_vi.py` | Khảo sát phân vị đặt ngưỡng của mô hình cuối |

### Golden Model, mô phỏng, tổng hợp

| Script | Chức năng |
|---|---|
| `14_hw_spec.py` | Sinh bảng đặc tả phần cứng ước lượng từ mô hình đã xuất |
| `15_export_rtl.py` | Tạo thư mục tham số cho RTL, xếp véc-tơ hỗ trợ theo số PE. Cũng ghi đè `rtl/src/ocsvm_params.vh` |
| `20_hs_golden.py` | Tự kiểm Golden Model Horn-Schunck, đo sai số so với số thực, xuất véc-tơ |
| `21_hs_auc.py` | So AUC giữa đặc trưng số thực và số nguyên |
| `24_hs_rtl_sim.py` | Chạy testbench từng khối bằng Icarus hoặc XSim, in PASS/FAIL |
| `25_hs_board_test.py` | Thử khối tính trên bo bằng ảnh tự sinh, chưa cần SDRAM và camera |
| `26_gowin_system.py` | Dựng project Gowin 54 MHz từ `rtl/src` |
| `38_gowin_fast.py` | Dựng project 63 MHz (hoặc 64,8 MHz) bằng cách chép đè 4 file của `rtl_fast` |
| `29_vivado_project.py` | Dựng project Vivado để xem mô phỏng và tổng hợp thử trên chip Xilinx |
| `39_vivado_fast.py` | Dựng mô phỏng XSim bản 63 MHz: đạo hàm, 64 vòng, toàn hệ thống. Thêm `--src` để mô phỏng đúng RTL cuối |

### Camera, thu dữ liệu, huấn luyện lại

| Script | Chức năng |
|---|---|
| `16_uart_host_test.py` | Thử bản OC-SVM giao tiếp UART (`ocsvm_top.v`) từ máy tính |
| `17_cam_grab.py` | Nhận ảnh thử từ `esp32_camtest` |
| `18_cam_timing.py` | Phân tích độ đều của khung hình từ `esp32_cam_timing` |
| `19_preproc_check.py` | Kiểm Gauss trên ESP32 khớp Golden Model |
| `42_record_scene_view.py` | Ghi dữ liệu cảnh thật có hình camera trực tiếp. Đây là bản nên dùng, mặc định lấy scaler của mô hình cuối |
| `29_record_scene.py`, `33_record_scene.py`, `36_record_scene.py` | Ba bản ghi dữ liệu cũ, không có hình. Code giống nhau, chỉ khác số trong phần hướng dẫn |
| `36_train_scene.py`, `37_train_scene.py` | Huấn luyện mô hình cuối: IITB-Corridor cộng dữ liệu tự quay. Hai file có code giống nhau, chỉ khác số trong hướng dẫn |

### Demo và đo trên bo

| Script | Chức năng |
|---|---|
| `27_demo_monitor.py` | Cửa sổ OpenCV đọc kết quả FPGA và ảnh ESP32, ghi CSV và video |
| `37_web_demo.py` | Trang web đơn giản cũ, chạy bằng thư viện chuẩn. Bộ lọc cảnh báo tính trên máy tính. Khác với `fpga-anomaly-web/` |
| `34d_fpga_replay.py` | Phát lại video IITB-Corridor qua ESP32-S3 vào FPGA, so từng cặp với Golden Model. Bản mới nhất |
| `34_`, `34b_`, `34c_fpga_replay.py` | Các bản trước của 34d: 34 tính bộ lọc trên máy, 34b lấy trường L của FPGA, 34c gọn còn hai dải màu; 34d thêm chữ có dấu |
| `30_golden_preview.py` | So Golden Model với bo trên ảnh xem trước. Chỉ gần đúng vì ảnh đã nén JPEG |
| `demo1_launcher.py` | Cửa sổ có nút cho các bước. Phần FPGA của launcher dựng project 54 MHz cũ, không dựng lại bitstream cuối |
| `demo1_uart_peek.py` | In các dòng UART trong vài giây |
| `esp_preview_check.py` | Đo tốc độ luồng ảnh xem trước từ ESP32 |
| `43_patch_launcher.py`, `45_cap_nhat_launcher.py` | Hai script chạy một lần để cập nhật launcher và màn hình demo, đã chạy xong |

### Số liệu cho báo cáo

| Script | Chức năng |
|---|---|
| `23_hs_cpu_bench.py` | Đo thời gian Horn-Schunck trên máy tính, sinh véc-tơ cho `esp32_hs_bench` |
| `28_accel_report.py` | Báo cáo tăng tốc bản đầu, chỉ có phần Horn-Schunck |
| `40_esp32_full_vectors.py` | Sinh véc-tơ cho `esp32_full_bench` |
| `41_full_accel_report.py` | Bảng tăng tốc cả chuỗi từ log ESP32 và log mô phỏng FPGA |
| `44_test_scene_model.py` | Chấm mô hình trên tập kiểm tra cảnh thật |
| `46_auc_ci.py` | Khoảng tin cậy 95 % của AUC IITB-Corridor |
| `47_event_metrics.py` | Phát hiện theo từng lần chạy, độ trễ, TPR ở FPR 1/3/5 %, AUC theo loại hành vi |
| `50_exposure_ab.py` | So trước và sau khi khóa phơi sáng |
| `do_tre_canh_bao.py` | Độ trễ cảnh báo tính từ `pairs.csv` của lần phát lại |

Hai file `*.bak` là bản lưu trước khi script 43 và 45 sửa launcher và màn hình demo.

## `rtl/`: RTL gốc và mô phỏng

| Đường dẫn | Chức năng |
|---|---|
| `src/ocsvm_core.v` | Lõi OC-SVM: P PE song song, cây cộng, nhân γ, tra bảng exp, cộng dồn, so ngưỡng |
| `src/ocsvm_top.v`, `src/uart_rx.v`, `src/uart_tx.v` | Bản thử đầu: nhận véc-tơ 48 chiều qua UART, trả kết quả. `uart_tx.v` vẫn dùng trong bản cuối |
| `src/hs/hs_deriv.v`, `hs_div_pipe.v` | Đạo hàm và hệ số a, b của từng điểm ảnh; bộ chia pipeline |
| `src/hs/hs_iter.v`, `hs_uv_ram.v` | Khối lặp Horn-Schunck; bộ nhớ u, v dùng 30 khối BSRAM |
| `src/hs/hs_feat.v`, `hs_isqrt_pipe.v` | 48 đặc trưng, nén log, chuẩn hóa; căn bậc hai nguyên |
| `src/hs/hs_engine.v`, `hs_board_test.v`, `hs_pixgen.v` | Bản ghép khối khi chưa có SDRAM, top thử trên bo và bộ tạo ảnh thử. Bản cuối không dùng |
| `src/sys/hs_system_top.v` | Top hệ thống: SPI, SDRAM, Horn-Schunck, OC-SVM, UART |
| `src/sys/hs_engine_sd.v`, `hs_img_reader.v` | Khối trích đặc trưng đọc ảnh từ SDRAM; bộ đọc hai khung |
| `src/sys/spi_frame_rx.v`, `sdram_arb.v`, `hs_pll.v` | Nhận ảnh qua SPI; phân xử truy cập SDRAM; tạo xung nhịp |
| `src/sys/third_party/sdram.v` | Bộ điều khiển SDRAM của nand2mario, nguồn ghi trong `NOTICE.md` |
| `sim/tb_ocsvm_core.v`, `sim/tb_ocsvm_top.v` | Testbench của lõi OC-SVM và bản UART |
| `sim/hs/tb_hs_*.v` | Testbench từng khối: đạo hàm, lặp, đặc trưng, ghép khối, bản thử trên bo |
| `sim/sys/` | Testbench hệ thống 54 MHz, mô hình SDRAM và PLL cho mô phỏng |
| `build/` | Tham số và script mô phỏng của mô hình ban đầu, 109 véc-tơ hỗ trợ |
| `build_scene/` | Như trên, cho mô hình cuối, 114 véc-tơ hỗ trợ |
| `constraints/` | Gán chân cho bản OC-SVM UART trên Tang Nano 9K và 20K |

`src/ocsvm_params.vh` và `src/hs/ocsvm_core.v` là bản sao phục vụ Gowin. File tham số ở `src/` đang là của mô hình 109 véc-tơ hỗ trợ.

## `rtl_fast/`: bản nâng tần số

Bốn file thay cho file cùng tên trong `rtl/src`: `hs/hs_iter.v`, `hs/hs_deriv.v`, `sys/hs_pll.v`, `sys/hs_system_top.v`. Các tầng tính dài được tách đôi để đạt 63 MHz, kết quả không đổi. `thay_doi.diff` ghi từng dòng đã sửa.

`sim/tb_hs_system_fast.v` là testbench toàn hệ thống, dùng cùng `sdram_model.v` và `gowin_rpll_sim.v`. Hai file `ket_qua_mau_*.txt` là log mẫu chạy với một mô hình cũ 61 véc-tơ hỗ trợ, nên thời gian toàn chuỗi trong đó (49,4841 ms) không phải số của bản cuối.

## `fpga_gowin/`: project Gowin

| Thư mục | Nội dung |
|---|---|
| `hs_scene_fast_LED_57_neg/` | **Bản cuối.** P = 8, 63 MHz, bộ lọc 5/7, LED ngoài, chốt dữ liệu SDRAM ở cạnh xuống. Mở `hs_demo.gprj`, bitstream là `impl/pnr/hs_demo.fs` |
| `hs_scene_fast_LED_57_neg_P1`, `_P4`, `_P16` | Ba cấu hình khảo sát số PE. Logic chỉ khác `ocsvm_core.v` và giá trị P trong `hs_system_top.v` |
| `hs_scene_fast_LED_57` | Bản trước: có bộ lọc 5/7 nhưng chốt SDRAM ở cạnh lên |
| `hs_scene_fast_LED` | Bản trước nữa: có LED ngoài, chưa có bộ lọc 5/7 |
| `New folder/` | Hai project cũ `hs_system` và `hs_scene_fast` |

So với `rtl/src` và `rtl_fast`, thư mục `src/` của bản cuối khác ở các điểm sau:

- `alarm57.v` là bộ lọc 5/7, chỉ có ở đây.
- `hs_system_top.v` thêm trường L trên UART và hai LED ngoài.
- `sdram_arb.v` chốt dữ liệu SDRAM ở cạnh xuống.
- `ocsvm_core.v` và `hs_feat.v` có toàn bộ số của mô hình **viết thẳng trong Verilog**, không đọc file `.mem` nữa. Các file `.mem` trong `src/` chỉ là bản đối chiếu và đang khớp với số trong code.

## `firmware/`: ESP32-S3

| Project | Chức năng |
|---|---|
| `esp32_demo/` | **Firmware chạy demo.** `app_main.c` điều phối, `ov5640_fps.c` đặt 12,5 fps, `ov5640_lock.c` khóa phơi sáng, tăng ích và cân bằng trắng, `frame_pacer.c` giữ hai khung cách nhau 80 ms, `preproc.c` lọc Gauss, `spi_link.c` gửi ảnh, `board_pins.h` khai chân camera |
| `esp32_replay/` | Nhận ảnh từ máy tính thay cho camera, dùng chung `preproc.c` và `spi_link.c` với `esp32_demo` |
| `esp32_full_bench/` | Cả chuỗi của FPGA viết bằng C số nguyên, đo thời gian một lõi |
| `esp32_full_bench_2core/` | Như trên, thêm bản chia vòng lặp cho hai lõi (`hs_iter2.c`) |
| `esp32_hs_bench/` | Bản đo trước đó, chưa có OC-SVM |
| `esp32_preproc/` | Thử Gauss số nguyên và khung tối trên chip |
| `esp32_cam_timing/` | Đo độ đều của khung hình camera |
| `esp32_camtest/`, `esp32_camview/` | Kiểm tra bo và camera; xem camera màu qua Wi-Fi |
| `esp32_app/`, `esp32_features/` | Kiến trúc cũ: ESP32 tính đặc trưng hiệp biến rồi gửi véc-tơ qua UART. Bản cuối không dùng |
| `esp32_demo - Copy/` | Bản cũ của `esp32_demo`, chưa khóa phơi sáng |

## `fpga-anomaly-web/`: giao diện web

Đây là giao diện web năm trang ở mục 3.3.2 của báo cáo. Web chỉ hiển thị: cờ lấy từ trường A, cảnh báo lấy từ trường L của FPGA.

| Đường dẫn | Chức năng |
|---|---|
| `MO_WEB.bat` | Nhấp đúp để chạy. Lần đầu tự tạo môi trường và cài thư viện, sau đó mở http://localhost:8000 |
| `backend/run.py` | Khởi động máy chủ: chế độ DEMO, phát lại file hoặc đọc bo thật |
| `backend/app/main.py`, `service.py` | API, WebSocket; nối nguồn dữ liệu với trình duyệt |
| `backend/app/sources.py`, `uart_parser.py` | Đọc cổng COM hoặc dữ liệu giả; tách dòng HS và SD |
| `backend/app/esp_preview.py`, `recorder.py` | Nhận ảnh từ ESP32; tự ghi video khi có cảnh báo |
| `backend/app/events.py`, `model_params.py` | Gom cảnh báo thành sự kiện; hằng số ρ và ngưỡng để hiển thị |
| `backend/app/filter57.py` | Bản phần mềm của bộ lọc 5/7, chỉ dùng ở chế độ DEMO và phát lại |
| `backend/tools/check_fq_range.py` | Kiểm tra f_q có vừa 32 bit trên UART không |
| `backend/tests/` | Kiểm thử của máy chủ |
| `backend/recordings/` | Video tự ghi |
| `fpga-anomaly-dashboard/` | Phần giao diện: `index.html`, `assets/css/`, `assets/js/` (mỗi trang một file trong `js/pages/`) |

## `data/` và các thư mục `outputs*`

```text
data/
├── IITB-Corridor/      Train/ (bình thường), Test/ (video và nhãn), test.txt
├── scene/
│   ├── normal/         4 lần ghi, dùng để học và chỉnh ngưỡng
│   └── test/           normal/ 2 lần ghi, abnormal/ 1 lần ghi và run_times.csv
└── New folder/scene/   các lần ghi thử trước đó, không dùng cho mô hình cuối
```

Mỗi lần ghi có `.npz` (48 đặc trưng, dùng để huấn luyện), `.csv`, `.json` và `.mp4`.

| Thư mục | Nội dung |
|---|---|
| `outputs/` | Mô hình số thực đầu tiên, cache khung hình, các thí nghiệm ban đầu |
| `outputs_hw/` | Mô hình ban đầu trên đặc trưng số nguyên (109 véc-tơ hỗ trợ), cache đặc trưng IITB-Corridor, các lần chạy demo |
| `outputs_scene/` | **Mô hình cuối.** `models/` mô hình, `fpga/` tham số xuất, `replay/` lần phát lại 448 cặp, `reports/` đánh giá, `accel_full/` tăng tốc, `vivado_neg/` mô phỏng RTL cuối, `anh_bo_that/` xem lại kết quả trên bo |
| `outputs_hw_n32/` | Horn-Schunck 32 vòng |
| `outputs_hw_q55/`, `outputs_hw_q77/` | Định dạng u, v là Q5.5 và Q7.7 |
| `outputs_res/`, `outputs_grid/` | Thí nghiệm độ phân giải và lưới 2×2 |
| `outputs_test_610sv/`, `outputs_test_khonglap/`, `outputs_test_scene/` | Các lần huấn luyện thử để so sánh, chỉ giữ báo cáo |

Đừng xóa `outputs/` và `outputs_hw/`: `hw.yaml` dùng lại cách chia tập và cache khung trong `outputs/`, còn bước huấn luyện mô hình cuối đọc đặc trưng trong `outputs_hw/`.

## Cài đặt

Python 3.9 trở lên:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
pip install pyserial pillow
```

`requirements.txt` không có `pyserial`, thư viện cần cho mọi script đọc cổng COM, và `pillow`, dùng để vẽ chữ có dấu trong `34d_fpga_replay.py`.

Công cụ phần cứng: Gowin EDA V1.9.12.04 (phiên bản ghi trong báo cáo đặt-đi dây của bản cuối), Vivado 2026.1 với XSim hoặc Icarus Verilog 12 để mô phỏng, ESP-IDF 5.3.5.

## Cách chạy

### 1. Huấn luyện

```bat
python scripts/01_extract_features.py --config configs/hw.yaml --jobs 8
python scripts/02_train.py            --config configs/hw.yaml
python scripts/03_evaluate.py         --config configs/hw.yaml

rem Mô hình có thêm dữ liệu tự quay (30 % tập học). Ghi ra thư mục mới để giữ mô hình cuối
python scripts/37_train_scene.py --config configs/hw.yaml --out outputs_scene_moi
python scripts/04_export_fpga.py --config configs/hw.yaml --set project.output_dir=outputs_scene_moi
```

Nếu bỏ `--out`, `37_train_scene.py` ghi đè lên `outputs_scene/`. Mô hình dùng ν = 0,02, γ = 0,042, ngưỡng đặt ở phân vị 98 % điểm bất thường của dữ liệu bình thường. IITB-Corridor có 25 khung/s nên mỗi cặp ghép khung t với t + 2, cách nhau 80 ms như camera 12,5 khung/s.

### 2. Kiểm Golden Model và mô phỏng RTL

```bat
python scripts/20_hs_golden.py --selftest
python scripts/24_hs_rtl_sim.py --config configs/hw.yaml

rem Mô phỏng đúng RTL và mô hình cuối bằng Vivado
python scripts/39_vivado_fast.py --config configs/scene.yaml --build rtl/build_scene --src fpga_gowin/hs_scene_fast_LED_57_neg/src
vivado -mode batch -source outputs_scene/vivado_neg/run_all.tcl -log outputs_scene/vivado_neg/logs/run_all.log -nojournal
```

Bốn mức kiểm chứng trong Bảng 3-1 của báo cáo: đạo hàm 16/16, lặp 1 vòng 16/16, lặp 64 vòng 4/4, toàn hệ thống 1/1 (case_01).

### 3. Tổng hợp và nạp FPGA

Mở `fpga_gowin/hs_scene_fast_LED_57_neg/hs_demo.gprj` trong Gowin EDA, chạy Synthesize và Place & Route, rồi nạp `impl/pnr/hs_demo.fs` bằng Gowin Programmer ở chế độ External Flash.

Khi đổi mô hình, **chỉ chép file `.mem` mới vào `src/` là chưa đủ**. Phải thay cả các số viết thẳng trong `ocsvm_core.v` và `hs_feat.v`, cùng `ocsvm_params.vh`. Trong thư mục này không có script sinh hai file Verilog đó. Riêng đổi ngưỡng thì chỉ cần sửa `THR_Q` trong `ocsvm_params.vh` rồi tổng hợp lại.

### 4. Nạp firmware ESP32-S3

```bat
cd firmware\esp32_demo
idf.py -p COM5 build flash monitor
```

Thư mục đã có `sdkconfig` đúng cho demo, nên **không chạy lại `idf.py set-target`**. Lệnh đó tạo `sdkconfig` mới theo giá trị mặc định: baud về 921 600 và camera chuyển sang chụp 320×240.

| Tín hiệu | ESP32-S3 | Tang Nano 20K |
|---|---|---|
| SPI SCLK | GPIO20 | chân 52 |
| SPI MOSI | GPIO21 | chân 53 |
| SPI CS | GPIO47 | chân 71 |
| UART kết quả | | chân 69, qua BL616 ra cổng COM |
| LED xanh / đỏ (cảnh báo 5/7) | | chân 30 / 31 |

Hai bo cùng mức 3,3 V, nối thêm dây GND chung. Cổng ESP32-S3 chạy 2 000 000 baud, cổng FPGA chạy 115 200 baud.

### 5. Chạy demo

Nhấp đúp `fpga-anomaly-web\MO_WEB.bat`, vào trang Cài đặt, chọn "Bo FPGA trực tiếp" và hai cổng COM. Hoặc chạy bằng lệnh:

```bat
cd fpga-anomaly-web\backend
.venv\Scripts\python.exe run.py --mode live --port COM9 --esp-port COM5
```

Mỗi cổng COM chỉ một chương trình mở được, nên phải đóng launcher, `27_demo_monitor.py` và Gowin Programmer trước. COM9 và COM5 là cổng trên máy của nhóm, máy khác có thể khác.

Các lệnh khác chạy từ thư mục gốc:

```bat
rem Cửa sổ OpenCV thay cho web
python scripts/27_demo_monitor.py --fpga COM9 --esp COM5 --esp-baud 2000000

rem Phát lại một video IITB-Corridor, cần nạp firmware esp32_replay trước
python scripts/34d_fpga_replay.py --config configs/scene.yaml --esp COM5 --fpga COM9 --videos 286 --per-video 0 --pairs 0 --require-z --show

rem Ghi thêm dữ liệu cảnh thật
python scripts/42_record_scene_view.py --fpga COM9 --esp COM5 --label normal --minutes 10
```

Lệnh phát lại phải có `--config configs/scene.yaml`. Thiếu thì Golden Model dùng mô hình khác với bitstream và kết quả không khớp.

### 6. Đánh giá và kiểm thử

```bat
python scripts/46_auc_ci.py --config configs/hw.yaml
python scripts/44_test_scene_model.py --config configs/hw.yaml
python scripts/47_event_metrics.py --config configs/hw.yaml --runs data/scene/test/abnormal/run_times.csv

python -m unittest discover tests
```

## Hạn chế

- Tỉ lệ phát hiện trên cảnh thật còn thấp: 11,4 % số cặp ở ngưỡng mặc định, 17,9 % ở ngưỡng hiệu chỉnh. Tập kiểm tra cảnh thật chỉ có 3 video quay trong một lớp học.
- Đặc trưng đo vận tốc theo điểm ảnh. Người đi sát camera cho đặc trưng gần giống người chạy ở xa. Các bất thường có vận tốc gần người đi bộ (BagExchange, AUC 0,5646) phân biệt kém.
- Cận dưới KTC 95 % của AUC IITB-Corridor (0,682) thấp hơn mục tiêu 0,70.
- Ngưỡng và tham số bộ lọc 5/7 là hằng số trong bitstream. UART chỉ gửi 32 bit thấp của f_q, nên máy tính hiển thị đúng khi |f_q| < 2.
- BSRAM đã dùng 92 %, chưa tăng được độ phân giải hay vượt 128 véc-tơ hỗ trợ. Bộ điều khiển SDRAM không đọc theo cụm.
- Hệ số tăng tốc so với bản C chưa dùng SIMD của ESP32-S3.

## Ghi chú về mã nguồn

- Kiểm thử Python có 20/21 bài đạt. Bài `test_signature_backward_compatible` không đạt vì mã băm cache của đặc trưng hiệp biến cũ đã đổi, không liên quan mô hình cuối.
- Kiểm thử web có 84/85 bài đạt. Bài không đạt nằm ở `test_filter57.py`, còn kiểm theo quy tắc tắt cảnh báo cũ (dưới 5 cờ). Code và FPGA đang dùng quy tắc còn từ 1 cờ trở xuống.
- `38_gowin_fast.py` không dựng ra bản cuối: project tạo ra chưa có bộ lọc 5/7, LED ngoài và thay đổi chốt SDRAM.
- Một số chú thích cũ còn ghi 54 MHz. Tần số thật do `CLK_HZ = 63000000` trong `hs_demo_top.v` quyết định.
- Chú thích ở mục `threshold` của `default.yaml` ghi khoảng 1 % báo động giả, trong khi giá trị là 2 %.
- Vài chú thích nhắc tới `claude/hs_fixed_point_spec.md` và `FIX_DAU_MU.md`. Hai file này không có trong thư mục.
- Các README con viết theo từng giai đoạn, có chỗ chưa cập nhật theo bản cuối. Khi khác nhau thì theo README này.

## Tài liệu tham khảo

- B. Schölkopf et al., "Estimating the Support of a High-Dimensional Distribution", Neural Computation, 2001.
- B. K. P. Horn, B. G. Schunck, "Determining Optical Flow", Artificial Intelligence, 1981.
- R. Rodrigues et al., "Multi-timescale Trajectory Prediction for Abnormal Human Activity Detection", WACV 2020 (bộ dữ liệu IITB-Corridor).
- Danh mục đầy đủ: báo cáo đồ án, mục Tài liệu tham khảo.
