# Mô phỏng Vivado bản 63 MHz (rtl_fast)

File mới, không ghi đè gì trong `rtl/sim` hay project Vivado của `29_vivado_project.py`.

| File | Vai trò |
|---|---|
| `tb_hs_system_fast.v` | Testbench toàn hệ thống ở tần số tham số `CLK_HZ` (mặc định 63 MHz). In mốc thời gian, bảng 48 z FPGA so Golden, f_q, cờ, chu kỳ, ms, so với bản 54 MHz |
| `gowin_rpll_sim.v` | Mô hình rPLL Gowin chỉ dùng mô phỏng; tần số tính từ hệ số: 27·(FBDIV+1)/(IDIV+1) |
| `sdram_model.v` | Mô hình SDRAM 32 bit (bản sao của `rtl/sim/sys/sdram_model.v`) |
| `../../scripts/39_vivado_fast.py` | Sinh project Vivado `outputs_hw/vivado_fast/hs_fast` với 3 bộ mô phỏng |

## Chạy

```powershell
python scripts/39_vivado_fast.py --config configs/hw.yaml
vivado -mode batch -source outputs_hw/vivado_fast/run_all.tcl -log outputs_hw/vivado_fast/logs/run_all.log -nojournal
python scripts/39_vivado_fast.py --config configs/hw.yaml --parse      # → outputs_hw/vivado_fast/vivado_fast_summary.md
```

Xem dạng sóng: `vivado -mode gui -source outputs_hw/vivado_fast/wave_system.tcl`
(hoặc mở `outputs_hw/vivado_fast/hs_fast/hs_fast.xpr` → Simulation Settings chọn simset → Run Behavioral Simulation → `run all`).

| Bộ mô phỏng | Testbench | Kiểm tra | Thời gian chạy (ước tính) |
|---|---|---|---|
| `sim_deriv` | `rtl/sim/hs/tb_hs_deriv.v` | 19 200 gói đạo hàm khớp `deriv.mem` | < 1 phút |
| `sim_iter` | `rtl/sim/hs/tb_hs_iter.v`, NIT = 64 | u, v sau 64 vòng khớp `uv_final.mem` | 5–15 phút |
| `sim_1` | `tb_hs_system_fast.v` | SPI → SDRAM → HS → OC-SVM → UART khớp Golden ở 63 MHz | 10–40 phút |

So sánh với bản gốc: `--ban goc` dựng project `outputs_hw/vivado_goc/hs_goc` từ `rtl/src` ở 54 MHz, cùng testbench.

## Dạng sóng nên xem (wave_system.tcl đã thêm sẵn theo nhóm)

1. Xung nhịp + SPI: `sclk` chu kỳ 15,87 ns (63 MHz), 5 khối SPI mỗi ảnh.
2. SDRAM: tự kiểm tra lúc khởi động (`tst` 0 → 3, `sd_err` = 0).
3. Điều khiển HS: `pass` đếm 1 → 64, `cycles` tăng.
4. hs_deriv: `ccur/cnxt` (cột đã chốt) đi trước tầng A một nhịp.
5. hs_iter: `ra_n` luôn đi trước `x` 3 cột; `qr0` → `qn_m` → `cm` là 3 tầng chốt mới; `tu2a` → `su2` (P2 tách đôi); `pah6`, `pal6` → `pa6` (P6 tách đôi).
6. FEAT → OC-SVM: 48 xung `x_we`, `x_addr` 0 … 47, rồi `svm_done`, `f_out`, `anomaly`.
7. UART: dòng `HS N=… C=…` gửi về PC.
