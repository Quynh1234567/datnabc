# FPGA Video Anomaly Detection – Dashboard (frontend, DEMO)

Giao diện Dashboard tĩnh (HTML/CSS/JS thuần, không cần build, không cần cài thư viện).
Mọi số liệu trên trang là DEMO; chưa kết nối UART, FPGA, ESP32, FastAPI hay cơ sở dữ liệu.

## Chạy
Cách 1: mở trực tiếp `index.html` bằng Chrome/Edge/Firefox.
Cách 2 (khuyên dùng, giống khi có backend):
    cd fpga-anomaly-dashboard
    python -m http.server 8000
rồi mở http://localhost:8000

Font Geist và Geist Mono tải từ Google Fonts; khi không có mạng trang tự dùng font hệ thống.

## Cấu trúc
    index.html                 bố cục trang
    assets/css/styles.css      màu, bố cục, responsive
    assets/js/demo-source.js   nguồn dữ liệu DEMO (f_q, flag, bộ lọc 5/7 phía PC)
    assets/js/score-chart.js   biểu đồ f_q (SVG), đường THR_Q, điểm flag, dải cảnh báo 5/7
    assets/js/camera-view.js   khung camera minh họa (canvas) + lưới 4 × 4
    assets/js/app.js           Dashboard: đồng hồ, thẻ trạng thái, bảng sự kiện, chọn nguồn dữ liệu
    assets/js/backend-source.js  WebSocket tới backend
    assets/js/store.js         dữ liệu dùng chung cho các trang, tùy chọn hiển thị (localStorage)
    assets/js/router.js        chuyển trang theo #/dashboard, #/analytics, #/events, #/hardware, #/settings
    assets/js/ui.js            định dạng số/giờ, tooltip biểu đồ, xuất CSV
    assets/js/hardware-info.js thông số thiết kế đọc từ RTL (kèm tên file nguồn)
    assets/js/pages/*.js       Analytics, Event History, Hardware Details, Settings
    assets/js/camera-live.js   giải mã ảnh ESP32 (JPEG / YUV 4:2:0 / xám) và chỉnh hiển thị
    assets/js/camera-tools.js  thanh công cụ camera: chỉnh ảnh, chế độ có sẵn, xem ảnh gốc, chụp ảnh, toàn màn hình

## Chỉnh hiển thị ảnh camera
Nút “Chỉnh ảnh” trong khung Giám sát camera (chế độ trực tiếp, khi có cổng ESP32): độ sáng, tương phản, giảm chói,
làm sáng vùng tối, tự cân sáng, độ bão hòa, độ nét, giảm nhiễu, lật ảnh; chế độ có sẵn Phòng tối / Ngược sáng /
Chói đèn / Rõ nét; giữ nút để so với ảnh gốc; biểu đồ độ sáng. Chỉ xử lý trên trình duyệt: ảnh ESP32 gửi sang FPGA
không đổi nên kết quả phát hiện không bị ảnh hưởng. Ảnh chụp tải về có dòng ghi thời gian, kết luận và
“ảnh đã chỉnh hiển thị” nếu có chỉnh.

## Số liệu lấy từ thiết kế (không phải số đo)
- THR_Q = −962899585 / 2^30 ≈ −0,897 (ocsvm_params.vh)
- Ảnh 160 × 120, N_ITER = 64 (hs_params.vh); lưới 4 × 4 ô × [u, v, |v|] = 48 đặc trưng (hs_feat.v)
- 12,5 khung/s là cấu hình danh định của camera, không phải tốc độ đo được.

## Chạy cùng backend (bước 3)
Chạy `python run.py` trong thư mục `backend` rồi mở http://localhost:8000. Trang tự nhận backend
(`assets/js/backend-source.js`, WebSocket `/ws`) và hiển thị đúng chế độ DEMO hoặc LIVE do backend báo.
Mở thẳng `index.html` (file://) thì trang dùng `demo-source.js` trong trình duyệt như trước.
Ở LIVE không có nhãn DEMO; camera và ESP32-S3 hiện "NOT MONITORED" vì chưa nối vào backend ở bước này.
