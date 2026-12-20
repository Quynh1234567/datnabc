/* Thông số thiết kế của bitstream hs_scene_fast, mỗi dòng đọc từ file RTL / project ghi ở cột nguồn.
 * Dòng ghi "suy ra" là tính từ các tham số đó theo công thức đã nêu, không phải số đo.
 * Không có số tài nguyên hay công suất: file số liệu Gowin duy nhất tìm được thuộc bản build 54 MHz cũ.
 */
window.HardwareInfo = [
  {
    title: "Bo mạch và xung nhịp",
    rows: [
      ["Bo mạch", "Sipeed Tang Nano 20K", "hs_demo.gprj"],
      ["FPGA", "GW2AR-LV18QN88C8/I7 (GW2AR-18C)", "hs_demo.gprj, Device"],
      ["Thạch anh", "27 MHz", "hs_system_top.v, cổng clk"],
      ["Xung nhịp hệ thống", "63 MHz từ rPLL (IDIV 2, FBDIV 6, ODIV 16)", "hs_demo_top.v CLK_HZ, bảng PLL trong hs_system_top.v"],
      ["Bộ nhớ khung ảnh", "SDRAM 64 Mbit nằm trong vỏ GW2AR-18, 4 ô chứa ảnh", "đầu file hs_system_top.v"],
      ["Bộ điều khiển SDRAM", "bộ điều khiển của nand2mario, tối đa 66,7 MHz", "sdram.v, hs_system_top.v dòng 54"]
    ]
  },
  {
    title: "Đường nhận ảnh từ ESP32-S3",
    rows: [
      ["Giao tiếp", "SPI mode 0, bit cao trước; FPGA lấy mẫu SCK bằng xung nhịp riêng (SCK ≤ clk / 5)", "đầu file spi_frame_rx.v"],
      ["Khung ảnh", "160 × 120 × 8 bit = 19 200 byte, gửi thành từng gói tối đa 4 096 byte", "spi_frame_rx.v FRAME_BYTES"],
      ["Phần đầu mỗi gói", "A5 | cờ | số gói | seq  (bit 0 của cờ = ngắt cặp khung)", "đầu file spi_frame_rx.v"]
    ]
  },
  {
    title: "Trích đặc trưng (Horn–Schunck)",
    rows: [
      ["Ảnh", "ảnh xám 160 × 120", "hs_params.vh IMG_W, IMG_H"],
      ["Số vòng lặp", "64 vòng lặp Jacobi, α = 2 (16α² = 64)", "hs_params.vh N_ITER, ALPHA2_16"],
      ["Định dạng vận tốc", "u, v có dấu Q6.6, 13 bit", "hs_params.vh UV_W, UV_FRAC"],
      ["Lưới", "4 × 4 ô, mỗi ô 40 × 30 điểm ảnh", "hs_params.vh GRID_R/C, CELL_W/H"],
      ["Đặc trưng", "48 = 16 ô × (u trung bình, v trung bình, |v| trung bình), nén log, chuẩn hóa z, Q5.10", "đầu file hs_feat.v"]
    ]
  },
  {
    title: "Lõi One-Class SVM",
    rows: [
      ["Mô hình", "One-Class SVM nhân RBF, γ = 0,042, bộ đặc trưng F4", "đầu file ocsvm_params.vh"],
      ["Số véc-tơ hỗ trợ × số chiều", "114 × 48", "ocsvm_params.vh N_SV, DIM"],
      ["Định dạng số", "x, SV Q5.10 · α Q1.14 · bảng exp 1 024 × Q0.16 · bộ cộng dồn 48 bit, 30 bit lẻ", "ocsvm_params.vh"],
      ["Số làn song song", "P = 8 phần tử xử lý, 6 nhóm cho mỗi véc-tơ hỗ trợ", "hs_system_top.v ocsvm_core #(.P(8))"],
      ["Độ trễ của lõi (suy ra)", "N_SV · DIM/P + 11 = 114 · 6 + 11 = 695 chu kỳ ≈ 11,0 µs ở 63 MHz", "công thức ở đầu file ocsvm_core.v"],
      ["Quyết định", "cờ bất thường A = 1 khi f_q < THR_Q (DECISION_MODE 0)", "ocsvm_core.v dòng 250–251"]
    ]
  },
  {
    title: "UART lên máy tính",
    rows: [
      ["Định dạng", "115 200 baud, 8N1, chỉ phát, qua chip cầu USB BL616 trên bo", "hs_system_top.v BAUD, uart_tx.v"],
      ["Độ dài một bit (suy ra)", "CLKS_PER_BIT = 63 000 000 / 115 200 = 546 → baud thực 115 385", "hs_system_top.v dòng 345"],
      ["Dòng khởi động", "SD E=số từ sai W=số từ kiểm tra K=xung nhịp MHz (hệ 16)", "hs_system_top.v dòng 312–339"],
      ["Dòng kết quả", "HS N Q C T F A S Z D R, hệ 16, kết thúc CR LF; F = 32 bit thấp của f_q", "hs_system_top.v dòng 205–296, 356"],
      ["48 giá trị z", "nối thêm trường ZV= khi DUMP_Z = 1; bản tổng hợp hiện tại dùng DUMP_Z = 1", "impl/gwsynthesis/hs_demo.log dòng 30"]
    ]
  },
  {
    title: "Đèn LED trên bo (sáng khi mức thấp)",
    rows: [
      ["LED 0", "đảo trạng thái sau mỗi kết quả", "đầu file hs_system_top.v"],
      ["LED 1", "cờ bất thường của kết quả gần nhất", "đầu file hs_system_top.v"],
      ["LED 2", "đảo trạng thái mỗi khi nhận một khung", "đầu file hs_system_top.v"],
      ["LED 3", "lỗi tự kiểm tra SDRAM", "đầu file hs_system_top.v"],
      ["LED 4", "khối HS đang tính", "đầu file hs_system_top.v"],
      ["LED 5", "nhấp nháy 1 Hz", "đầu file hs_system_top.v"]
    ]
  }
];
