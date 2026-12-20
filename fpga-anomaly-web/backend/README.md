# Backend FastAPI – FPGA UART → bộ lọc 5/7 → WebSocket → Dashboard

```
FPGA UART (115200, 8N1) → PySerial → UART parser → bộ lọc 5/7 → FastAPI (REST + /ws) → Dashboard
```
PC **không** chạy lại Optical Flow hay OC-SVM. Định dạng UART của FPGA giữ nguyên.

## 1. Cài đặt (Windows)

```bat
cd fpga-anomaly-web\backend
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Chạy

```bat
:: DEMO – dữ liệu giả lập, không cần bo
python run.py

:: DEMO – phát lại file CSV của 27_demo_monitor.py (hoặc file log các dòng UART)
python run.py --replay D:\datn\...\outputs_hw\demo_runs\20261120_101500\fpga_results.csv

:: Xem các cổng COM
python run.py --list-ports

:: LIVE – đọc FPGA trên COM5
python run.py --mode live --port COM5 --clock-mhz 63
```

Mở trình duyệt: **http://localhost:8000**. Backend phục vụ luôn thư mục `fpga-anomaly-dashboard`.
Nếu mở thẳng `index.html` (file://) thì trang dùng demo trong trình duyệt như trước, không có backend.

- **Một cổng COM chỉ một chương trình mở được.** Phải đóng `27_demo_monitor.py`, Gowin Programmer hoặc
  serial monitor đang mở cổng FPGA trước khi chạy LIVE.
- `--clock-mhz 63`: chỉ dùng để đổi C/T ra ms **cho đến khi nhận được dòng SD**. Dòng SD chỉ gửi một lần
  sau reset, nên nếu mở cổng muộn sẽ không thấy. Khi có dòng SD, giá trị K trong đó được dùng.
- `--params-vh ...\ocsvm_params.vh --alpha-mem ...\alpha.mem`: dùng đúng tham số của bitstream đang nạp
  (mặc định là bản sao của hs_scene_fast, N_SV = 114).
- Đổi chế độ khi đang chạy: `POST /api/mode` với `{"mode":"live","port":"COM5"}` hoặc `{"mode":"demo"}`.
  Khi đổi chế độ, lịch sử và cửa sổ 5/7 bị xóa để dữ liệu DEMO và LIVE không bao giờ lẫn nhau.

## 3. Kiểm tra bằng DEMO trước khi nối bo

1. `python run.py`, mở http://localhost:8000. Trang phải ghi **DEMO MODE**, có nhãn DEMO trên các thẻ,
   nhãn DEMO DATA trên khung camera và biểu đồ.
2. http://localhost:8000/api/status → `"mode": "demo"`, `"demo": true`, `data_source.kind = "synthetic"`.
3. http://localhost:8000/api/latest và `/api/history?limit=20`: các bản ghi có `"demo": true`.
4. Chạy test: `python -m pytest -q` (76 test, không cần phần cứng).
5. Khi nối bo: `python run.py --list-ports`, rồi chạy LIVE. Trang phải đổi thành **LIVE · FPGA UART**,
   mọi nhãn DEMO biến mất. Thẻ FPGA: CONNECTED (có kết quả trong 3 s), NO DATA (cổng mở nhưng
   không có dòng), DISCONNECTED (mất cổng, backend tự mở lại sau mỗi 2 s).

## 4. API

| Đường dẫn | Nội dung |
|---|---|
| `GET /api/status` | chế độ, trạng thái cổng (opening/open/disconnected/error), lỗi gần nhất, thời điểm nhận dòng/bản ghi gần nhất, số dòng hợp lệ/bị loại, 5 dòng lỗi gần nhất, dòng SD, số client |
| `GET /api/latest` | bản ghi HS mới nhất |
| `GET /api/history?limit=300` | các bản ghi gần đây (giữ tối đa 20 000 trong bộ nhớ) |
| `GET /api/events?limit=500` | các sự kiện báo động (khoảng thời gian bộ lọc 5/7 bật) |
| `GET /api/frame` | ảnh camera mới nhất từ ESP32 (base64, kèm loại jpeg / yuv420 / gray) |
| `GET /api/config` | cấu hình hiện tại: cổng, baud, file phát lại, xung nhịp, bộ lọc |
| `POST /api/mode` | đổi DEMO/LIVE/phát lại: `{"mode", "port", "baud", "replay", "clock_mhz"}` (`clock_mhz: 0` để xóa) |
| `GET /api/ports` | danh sách cổng COM |
| `WS /ws` | `hello` (trạng thái, lịch sử, sự kiện, cấu hình), rồi `record`, `event`, `sd`, `status` (mỗi giây), `reset` |

Bản ghi HS: `timestamp, n, seq, fq_hex, fq_raw_signed, fq, fq_status, flag, votes, window_size, alarm,
cycles, latency_cycles, cycles_ms, latency_ms, clock_mhz, sat, zsum, drop, rx, zv_present, zv_zsum_match,
raw_line, mode, demo, data_source`.

## 5. Giải mã F và rủi ro tràn 32 bit

FPGA tính f_q trên bộ cộng dồn 48 bit (Q·30) nhưng chỉ gửi `f_out[31:0]`. F đúng khi −2 ≤ f_q < 2.
`tools/check_fq_range.py` cho mô hình hiện tại:

- Mọi α ≥ 0 (nhỏ nhất 49) và giá trị LUT k không âm ⇒ **f_q ≥ −RHO_Q/2³⁰ ≈ −1,0001**. Phía âm luôn
  nằm trong 32 bit nên mọi cặp có A = 1 được giải mã chính xác.
- Chặn trên lý thuyết Σα·k_max − ρ ≈ 63,5, **vượt 32 bit**. Giá trị f_q thực tế lớn nhất là bao nhiêu
  thì CHƯA XÁC ĐỊNH (chưa có số liệu đo).
- Cờ A do FPGA tính trên đủ 48 bit nên **không bị ảnh hưởng**. Bộ lọc 5/7 chỉ dùng A.

`fq_status` của mỗi bản ghi:

| Giá trị | Nghĩa | `fq` |
|---|---|---|
| `exact` | A = 1 và −1,0001 ≤ F < THR_Q: chắc chắn đúng | F / 2³⁰ |
| `exact_if_below` | A = 0 và F ≥ THR_Q: đúng nếu f_q thực < 2,99991 (tràn từ mức này trở lên không phát hiện được) | F / 2³⁰ |
| `wrapped` | A = 0 nhưng F < THR_Q, hoặc F < −1,0001: chắc chắn đã tràn (f_q thực ≥ 2) | `null` |
| `inconsistent` | A = 1 nhưng F không khớp miền giá trị của mô hình | `null` |

Dashboard bỏ các điểm `null` khỏi đường f_q, đánh dấu `ovf` hoặc `chk` trong bảng. Cờ và báo động vẫn hiển thị đúng.

**Ví dụ trong báo cáo** `HS N=0001 … F=8B8BD9A2 A=1 …` giải ra −1,8196 < −1,0001, nên với mô hình hiện tại
backend xếp là `inconsistent`. Dòng này có thể sinh từ mô hình hoặc bitstream khác, hoặc chỉ là minh họa.
Nó chỉ được dùng làm fixture định dạng trong test.

## 6. Cảnh báo 5/7 (tính trên FPGA)

- Bộ lọc 5/7 chạy trên FPGA (`alarm57.v`): bật khi ≥ 5 trong 7 cờ A gần nhất bằng 1, tắt khi còn ≤ 1.
  FPGA gửi kết quả trong trường `L=0/1` của mỗi dòng HS. Web lấy `alarm = L`, không tính lại.
- Dòng HS không có `L` (bitstream cũ, chưa có `alarm57.v`) bị loại với lỗi "missing L field".
- `votes`/`window_size` chỉ để hiển thị "x/7": số cờ A bằng 1 trong tối đa 7 kết quả gần nhất mà web nhận.
  Hai trường này không quyết định gì. Cửa sổ hiển thị làm lại từ đầu khi nhận dòng SD, cổng COM nối lại, đổi chế độ.
- `app/filter57.py` là bản phần mềm của `alarm57.v`, chỉ dùng cho chế độ DEMO và phát lại file: hai nguồn này
  đóng vai FPGA nên phải tự sinh `L`. File CSV có cột `L` (từ `27_demo_monitor.py` bản mới) thì dùng `L` trong file.

## 7. Cấu trúc

```
backend/
  run.py                  khởi động (DEMO/LIVE/replay)
  requirements.txt
  app/
    uart_parser.py        RE_HS, RE_SD, s32() chép từ 27_demo_monitor.py + ZV + giải mã F
    model_params.py       RHO_Q, THR_Q, ACC_FRAC; đọc ocsvm_params.vh
    filter57.py           bộ lọc 5/7
    events.py             gom các kết quả có alarm = 1 liên tiếp thành sự kiện
    esp_preview.py        đọc khối ảnh PJ/PC/PV và dòng F seq=… từ cổng ESP32 (theo 27_demo_monitor.py)
    recorder.py           tự ghi video AVI (Motion-JPEG) khi bộ lọc 5/7 báo động
    sources.py            SerialSource (LIVE, tự nối lại), DemoSource, ReplaySource
    service.py            parser → bộ lọc → lịch sử → phát cho client
    main.py               FastAPI: /api/*, /ws, phục vụ Dashboard
  tools/check_fq_range.py kiểm tra miền f_q từ alpha.mem / exp_lut.mem
  tests/                  76 test (pytest)
```

## 8. Các trang của Dashboard

| Trang | Nội dung | Nguồn số liệu |
|---|---|---|
| Dashboard | trạng thái, camera, f_q, sự kiện gần đây | bản ghi nhận được |
| Analytics | tổng số kết quả, tỉ lệ cờ, sự kiện, tốc độ nhận, số cặp bị bỏ (D), phân bố f_q, trạng thái giải mã F, cờ theo thời gian, thời gian xử lý từ bộ đếm C/T | chỉ đếm từ các bản ghi nhận được trong phiên |
| Event History | danh sách sự kiện báo động, bấm vào để xem dòng UART gốc; nhật ký kết quả có lọc; xuất CSV | `/api/events`, bản ghi |
| Hardware Details | thông số thiết kế đọc từ RTL (có ghi tên file nguồn) và bộ đếm bo gửi qua UART | RTL hs_scene_fast, dòng SD/HS |
| Settings | đổi nguồn dữ liệu (DEMO / phát lại / LIVE, chọn cổng COM, baud, xung nhịp), tùy chọn hiển thị, tham số mô hình | `/api/mode`, `/api/ports`, `/api/config` |

Trang Hardware không ghi số tài nguyên hay công suất. File số liệu Gowin duy nhất tìm được (`gowin_metrics.json`) thuộc bản build 54 MHz cũ, không phải hs_scene_fast 63 MHz.

## 9. Ảnh camera từ ESP32-S3 (cổng thứ hai, không bắt buộc)

Chọn ở trang **Cài đặt** → Bo FPGA trực tiếp → **Cổng ESP32** (thường là CH343), baud **2000000** (firmware esp32_demo hiện tại; bản cũ 921600). Hoặc chạy: `python run.py --mode live --port COM9 --esp-port COM5`.

- Định dạng đọc đúng như `27_demo_monitor.py`: `PJ seq w h [age]` (JPEG), `PC …` (YUV 4:2:0), `PV …` (ảnh xám), mỗi khối gồm các dòng base64 rồi `END`; dòng `F seq=…` và `#INFO …` chen giữa không làm hỏng ảnh.
- JPEG thiếu đuôi FF D9 (mất byte trên UART) bị bỏ, giữ ảnh trước. Số ảnh tốt / lỗi xem ở trang Phần cứng.
- Mở cổng ESP32 giống chương trình cũ: thả DTR/RTS rồi nháy RTS để ESP32 khởi động lại vào chế độ chạy; camera cần khoảng 3 s. Cổng FPGA giữ DTR (thiếu DTR thì cầu BL616 không gửi dữ liệu).
- Ảnh chỉ để xem. Kết quả phát hiện vẫn lấy từ UART của FPGA; mất cổng ESP32 không ảnh hưởng phát hiện.
- Mỗi cổng COM chỉ một chương trình mở được: đóng launcher / `27_demo_monitor.py` trước khi chạy web.

## 10. Tự ghi video khi bất thường

- Backend luôn giữ vài giây ảnh camera gần nhất. Khi bộ lọc 5/7 báo động, nó ghi một video gồm các giây trước đó,
  toàn bộ thời gian báo động và vài giây sau (mặc định 5 s trước, 5 s sau, tối đa 120 s một video).
  Báo động lại trong thời gian ghi thêm thì ghi chung một video.
- Lưu ở `backend/recordings/<ngày_giờ>_e<số sự kiện>/`: `clip.avi` (Motion-JPEG, ảnh JPEG của ESP32 giữ nguyên,
  mở bằng Windows Media Player / VLC) và `meta.json` (thời điểm từng khung, kết quả FPGA trong video).
  Vượt giới hạn dung lượng (mặc định 500 MB) thì tự xóa video cũ nhất.
- Chỉ ghi ở chế độ trực tiếp có cổng ESP32 và firmware gửi ảnh JPEG (khối PJ).
- Xem, tải, xóa ở trang **Lịch sử sự kiện**; chỉnh ở trang **Cài đặt** → “Tự ghi video khi bất thường”.
- API: `GET /api/recordings`, `GET /api/recordings/<id>`, `GET /api/recordings/<id>/clip.avi`,
  `GET /api/recordings/<id>/frame/<i>`, `DELETE /api/recordings/<id>`, `POST /api/record-settings`.
