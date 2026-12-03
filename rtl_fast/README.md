# rtl_fast – bản RTL chạy xung nhịp cao hơn 54 MHz

Chỉ 4 file khác bản gốc trong `rtl/src`; mọi file khác dùng lại nguyên. Không ghi đè gì trong `rtl/src`
hay các project Gowin đang có. Chi tiết từng dòng: `thay_doi.diff`.

| File | Thay đổi | Vì sao |
|---|---|---|
| `hs/hs_iter.v` | Đọc 4 bộ đệm hàng tại địa chỉ **thanh ghi** `ra_n` (= cột x+2), chốt vào `qn_*`; chọn hàng `s_u/s_m/s_d` đặt sẵn ở S_ROWWAIT; thêm trạng thái `S_PRIME0`, `S_PRIME1` | Đường tới hạn Gowin ở 54 MHz: bộ đếm x → x+1 → đọc bộ đệm → chọn hàng → cộng 4 số → thanh ghi (16–17 tầng logic). Nay tách làm 2 chu kỳ |
| | Địa chỉ ghi uv_ram `pa` đếm tăng dần (thay `y·160 + x`); con trỏ nạp trước `pf_ptr` (thay `pf_row·160 + pf_c`) | Bỏ phép nhân hằng khỏi đường dữ liệu |
| | P2 tách thành P2a (2E + C) và P2b (× 10923) | Cộng + nhân trong một chu kỳ |
| | P6 tách: a·N = a·N_cao·2¹² + a·N_thấp (hai tích 15×13 bit, mỗi tích một DSP 18×18), P6b cộng kèm hằng làm tròn 2¹⁷ | Nhân 15×25 bit phải ghép nhiều DSP trong một chu kỳ |
| | `S_DRAIN` chờ 14 thay 12 chu kỳ | Pipeline dài thêm 2 tầng |
| `hs/hs_deriv.v` | Tầng B tách thành B1 (\|Ix\|, \|Iy\|, bình phương) và B2 (D16, tử số); `LAT` + 1 | Bình phương + cộng + so sánh trong một chu kỳ |
| | Cột đọc từ bộ đệm hàng chốt vào thanh ghi `ccur/cnxt` trước khi vào tầng A; `emit` trễ 1 nhịp theo | Đọc bộ đệm → trừ → trị tuyệt đối cùng một chu kỳ |
| `sys/hs_pll.v` | Hệ số rPLL thành tham số `IDIV_SEL / FBDIV_SEL / ODIV_SEL` | Đổi tần số không cần sửa IP |
| `sys/hs_system_top.v` | Chọn hệ số rPLL theo `CLK_HZ`: 54 MHz (0, 1, 16), 63 MHz (2, 6, 16), 64,8 MHz (4, 11, 8) | |

Không đổi: định dạng số, thứ tự tính, mọi kết quả (khớp từng bit). Số chu kỳ mỗi cặp gần như giữ nguyên:
3 117 133 so với 3 116 862 (+271 chu kỳ, +0,009 %).

## Kiểm chứng đã chạy (Icarus Verilog 12, véc-tơ Golden case_00…07)

- `iter1` (N = 1): 8 ca × {không chờ, chèn chờ 30 %} → 16/16 PASS
- `deriv`: 8 ca × 2 → 16/16 PASS
- `iter64` (N = 64): case_00, case_01 × 2 → 4/4 PASS, u v khớp uv_final
- Toàn hệ thống `tb_hs_system` (SPI → SDRAM mô hình → HS → OC-SVM → UART), case_01: PASS,
  `SD E=0000`, quyết định OC-SVM và 48 đặc trưng khớp Golden, HS 3 117 133 chu kỳ

Fmax từng khối (nextpnr-himbaechel GW2AR-18, chỉ để **so sánh tương đối** – nextpnr lạc quan hơn Gowin nhiều):

| Khối | Bản gốc | Bản rtl_fast |
|---|---|---|
| hs_iter | 98,7 MHz | 137,1 MHz |
| hs_deriv | 98,1 MHz | 147,9 MHz |
| hs_feat / ocsvm_core / hs_img_reader | 171,7 / 137,2 / 363,1 | không đổi |

Hai khối từng chậm nhất nay không còn là nút cổ chai: chậm nhất bây giờ là hs_iter và ocsvm_core, ngang nhau.
Trên Gowin bản gốc đạt 54,07 MHz với đường tới hạn trong hs_iter; tỉ lệ cải thiện trên gợi ý vượt 63 MHz,
nhưng **con số quyết định là báo cáo Timing của Gowin**.

## Giới hạn tần số

`sys/third_party/sdram.v` ghi rõ "max 66,7 MHz với bộ T_xx/CAS hiện tại" (T_RCD = T_RP = 1 chu kỳ ≥ 15 ns).
Vì vậy chỉ hỗ trợ 63 MHz (khuyên dùng, chu kỳ 15,9 ns) và 64,8 MHz (15,4 ns). Cao hơn phải sửa bộ điều khiển SDRAM.
Ở 64,8 MHz, giá trị K trên UART là 64 (số nguyên) nên thời gian monitor hiển thị lệch khoảng 1,2 %.

## Dựng project

```
python scripts/38_gowin_fast.py --config configs/hw.yaml --dump-z            # → fpga_gowin/hs_system_fast, 63 MHz
```
Gowin: Synthesize → Place & Route → Timing Analysis Report: Max Frequency ≥ 63 MHz, 0 vi phạm.
Nạp board: `SD E=0000 … K=3F` (63 MHz). Nếu `SD E` ≠ 0000: SDRAM đọc lệch pha ở tần số mới →
thử `EARLY_CAPTURE = 0` trong `hs_demo_top.v` (tham số của hs_system_top), build lại.
Quay về bản cũ: nạp lại file .fs của `hs_system_z`.
