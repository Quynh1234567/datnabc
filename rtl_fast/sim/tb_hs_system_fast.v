// -----------------------------------------------------------------------------
// tb_hs_system_fast.v – kiểm nghiệm TOÀN HỆ THỐNG ở tần số bất kỳ (54 / 63 / 64,8 MHz), in kết quả chi tiết.
//   Luồng mô phỏng giống board: SPI (như ESP32) → spi_frame_rx → SDRAM (mô hình) → hs_engine_sd
//   (DERIV → HS × 64 → FEAT) → ocsvm_core → UART.
//   +CASE=<thư mục case_XX>  gửi img1 (seq 1, cờ RESET) rồi img2 (seq 2), so với Golden Model:
//        48 giá trị z (feat_z.mem, so TỪNG phần tử), f_q và cờ (expected.txt), Σz.
//   +SCK_NS=<nửa chu kỳ SCK, ns>   (mặc định 50 → SPI 10 MHz)
//   Tham số: CLK_HZ (63 000 000 mặc định) – truyền xuống hs_system_top, chọn hệ số rPLL tương ứng.
// In ra: mốc thời gian từng giai đoạn, thời gian mỗi 8 vòng HS, bảng 48 z, f_q, chu kỳ, ms, so với bản 54 MHz.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps
module tb_hs_system_fast;
    parameter integer CLK_HZ     = 63_000_000;
    parameter         LUT_FILE   = "log_lut.mem";
    parameter         MEAN_FILE  = "scaler_mean_q.mem";
    parameter         INV_FILE   = "scaler_inv_q.mem";
    parameter         SV_FILE    = "sv_lanes.mem";
    parameter         ALPHA_FILE = "alpha.mem";
    parameter         EXP_FILE   = "exp_lut.mem";
    localparam real   MHZ        = CLK_HZ / 1.0e6;
    localparam integer OLD_CYC   = 3116862;            // bản gốc 54 MHz (đo trên board)

    reg clk27 = 1'b0;
    always #18.518 clk27 = ~clk27;
    reg sck = 1'b0, mosi = 1'b0, cs_n = 1'b1;
    wire tx;
    wire [5:0] led;
    wire sd_clk, sd_cke, sd_cs, sd_cas, sd_ras, sd_we;
    wire [31:0] sd_dq;
    wire [10:0] sd_a;
    wire [1:0]  sd_ba;
    wire [3:0]  sd_dqm;
    hs_system_top #(.CLK_HZ(CLK_HZ), .LUT_FILE(LUT_FILE), .MEAN_FILE(MEAN_FILE), .INV_FILE(INV_FILE),
                    .SV_FILE(SV_FILE), .ALPHA_FILE(ALPHA_FILE), .EXP_FILE(EXP_FILE)) dut (
        .clk(clk27), .spi_sck(sck), .spi_mosi(mosi), .spi_cs_n(cs_n), .uart_tx(tx), .led(led),
        .O_sdram_clk(sd_clk), .O_sdram_cke(sd_cke), .O_sdram_cs_n(sd_cs), .O_sdram_cas_n(sd_cas),
        .O_sdram_ras_n(sd_ras), .O_sdram_wen_n(sd_we), .IO_sdram_dq(sd_dq), .O_sdram_addr(sd_a),
        .O_sdram_ba(sd_ba), .O_sdram_dqm(sd_dqm));
    sdram_model u_mem (.clk(sd_clk), .cke(sd_cke), .cs_n(sd_cs), .ras_n(sd_ras), .cas_n(sd_cas), .we_n(sd_we),
                       .ba(sd_ba), .a(sd_a), .dqm(sd_dqm), .dq(sd_dq));

    string cdir;
    integer half, fd, r, i, k, nres, errs, zerr, nz;
    reg [7:0]  img1 [0:19199];
    reg [7:0]  img2 [0:19199];
    reg [15:0] ez [0:47];
    reg [15:0] gz [0:47];
    reg signed [63:0] exp_f;
    integer exp_a;
    reg [15:0] exp_z;
    real t_eng, t_hs, t_svm, t_f2;
    integer c_iter, c_svm, c_tot;                          // chu ky tung khoi

    // ---------------------------------------------------------------- SPI giống ESP32
    task spi_byte(input [7:0] b);
        integer j;
        begin
            for (j = 7; j >= 0; j = j - 1) begin
                mosi = b[j]; #(half); sck = 1'b1; #(half); sck = 1'b0;
            end
        end
    endtask
    task send_frame(input integer which, input [7:0] seq, input [7:0] flags);
        integer c, n, p;
        begin
            for (c = 0; c < 5; c = c + 1) begin
                n = (c < 4) ? 4096 : 19200 - 4 * 4096;
                cs_n = 1'b0; #(half);
                spi_byte(8'hA5); spi_byte(flags); spi_byte(c); spi_byte(seq);
                for (p = 0; p < n; p = p + 1) spi_byte(which == 1 ? img1[c * 4096 + p] : img2[c * 4096 + p]);
                #(half); cs_n = 1'b1; #2000;
            end
        end
    endtask

    // ---------------------------------------------------------------- giải mã UART (115 200 baud)
    localparam real BIT_NS = (CLK_HZ / 115200) * 1.0e3 / MHZ;
    reg [8*100-1:0] line;
    reg [7:0] b;
    integer bi;
    initial begin
        line = 0;
        forever begin
            @(negedge tx);
            #(BIT_NS * 1.5);
            for (bi = 0; bi < 8; bi = bi + 1) begin b[bi] = tx; #(BIT_NS); end
            if (b == 8'h0A) begin $display("[%9.3f ms] UART: %0s", $realtime / 1e6, line); line = 0; end
            else if (b != 8'h0D) line = {line[8*99-1:0], b};
        end
    end

    // ---------------------------------------------------------------- mốc thời gian
    always @(posedge dut.sclk) begin
        if (dut.e_start) begin
            t_eng = $realtime;
            $display("[%9.3f ms] Bat dau HS: cap (seq %0d), anh A o slot %0d, anh B o slot %0d",
                     $realtime / 1e6, dut.e_seq, dut.ea, dut.eb);
        end
        if (dut.u_eng.i_done) begin
            c_iter = dut.u_eng.cycles;
            $display("[%9.3f ms] Xong DERIV + HS_ITER (64 vong): %0d chu ky", $realtime / 1e6, c_iter);
        end
        if (dut.svm_busy || dut.svm_start) c_svm = c_svm + 1;
        if (dut.u_eng.p_start && dut.u_eng.pass > 1 && (dut.u_eng.pass % 8) == 1)
            $display("[%9.3f ms]   xong %2d vong HS, %8d chu ky", $realtime / 1e6, dut.u_eng.pass - 1, dut.u_eng.cycles);
        if (dut.svm_start) begin
            t_hs = $realtime;
            $display("[%9.3f ms] Xong HS + FEAT: %0d chu ky = %0.3f ms o %0.1f MHz -> OC-SVM", $realtime / 1e6,
                     dut.cycles, dut.cycles / (MHZ * 1e3), MHZ);
        end
        if (dut.x_we && dut.x_addr < 48) begin gz[dut.x_addr] = dut.x_data; nz = nz + 1; end
        if (dut.svm_done) begin
            t_svm = $realtime;
            c_tot = dut.lat;
            nres = nres + 1;
            $display("[%9.3f ms] Xong OC-SVM: f_q = %0d, co bat thuong = %0d (OC-SVM %0.1f us)", $realtime / 1e6,
                     dut.f_out, dut.anomaly, (t_svm - t_hs) / 1e3);
            if (exp_a >= 0 && (dut.f_out !== exp_f || dut.anomaly !== exp_a[0])) errs = errs + 1;
            if (dut.zsum !== exp_z) errs = errs + 1;
        end
    end

    // ---------------------------------------------------------------- kịch bản
    initial begin
        if (!$value$plusargs("CASE=%s", cdir)) begin $display("FAIL: thieu +CASE"); $finish; end
        if (!$value$plusargs("SCK_NS=%d", half)) half = 50;
        $readmemh($sformatf("%0s/img1.mem", cdir), img1);
        $readmemh($sformatf("%0s/img2.mem", cdir), img2);
        $readmemh($sformatf("%0s/feat_z.mem", cdir), ez);
        if ((^img1[0] === 1'bx) || (^img2[19199] === 1'bx) || (^ez[47] === 1'bx)) begin
            $display("FAIL tb_hs_system_fast: khong doc duoc file .mem trong %0s", cdir); $finish;
        end
        exp_z = 0; for (k = 0; k < 48; k = k + 1) exp_z = exp_z + ez[k];
        exp_a = -1; fd = $fopen($sformatf("%0s/expected.txt", cdir), "r");
        if (fd != 0) begin r = $fscanf(fd, "f_q %d\nanomaly %d", exp_f, exp_a); $fclose(fd); end
        nres = 0; errs = 0; nz = 0; c_iter = 0; c_svm = 0; c_tot = 0;
        $display("==== tb_hs_system_fast: CLK_HZ = %0d (%0.1f MHz), ca %0s ====", CLK_HZ, MHZ, cdir);
        wait (dut.tst == 2'd3);
        $display("[%9.3f ms] SDRAM tu kiem tra: %0d tu sai / %0d", $realtime / 1e6, dut.sd_err, dut.sd_words);
        #20000;
        send_frame(1, 8'd1, 8'h01);
        $display("[%9.3f ms] ESP32 gui xong anh 1 (seq 1, co RESET) qua SPI %0.1f MHz", $realtime / 1e6, 500.0 / half);
        #50000;
        send_frame(2, 8'd2, 8'h00);
        t_f2 = $realtime;
        $display("[%9.3f ms] ESP32 gui xong anh 2 (seq 2)", $realtime / 1e6);
        wait (nres == 1);
        #(BIT_NS * 10 * 90);                                   // chờ dòng UART

        // ------------------------------------------------ bảng 48 z
        zerr = 0;
        $display("\n---- 48 dac trung z (Q5.10, 16 bit bu 2, da chuan hoa): FPGA so voi Golden Model ----");
        $display("  i   o(hang,cot) loai   FPGA     Golden   ");
        for (k = 0; k < 48; k = k + 1) begin
            if (gz[k] !== ez[k]) zerr = zerr + 1;
            $display(" %2d     (%0d,%0d)    %s  %7.3f  %7.3f  %s", k, (k / 3) / 4, (k / 3) % 4,
                     (k % 3 == 0) ? "u_tb " : (k % 3 == 1) ? "v_tb " : "|v|  ",
                     $signed(gz[k]) / 1024.0, $signed(ez[k]) / 1024.0, (gz[k] === ez[k]) ? "khop" : "SAI");
        end
        if (zerr != 0) errs = errs + 1;

        // ------------------------------------------------ tóm tắt
        $display("\n---- TOM TAT ----");
        $display("SDRAM tu kiem tra      : %0d tu sai", dut.sd_err);
        $display("48 z                   : %0d/48 khop Golden", 48 - zerr);
        $display("f_q                    : FPGA %0d | Golden %0d", dut.f_out, exp_f);
        $display("co bat thuong          : FPGA %0d | Golden %0d", dut.anomaly, exp_a);
        $display("HS (64 vong + FEAT)    : %0d chu ky = %0.3f ms o %0.1f MHz", dut.q_cyc, dut.q_cyc / (MHZ * 1e3), MHZ);
        $display("Ban goc 54 MHz         : %0d chu ky = %0.3f ms  -> nhanh hon %0.1f %%", OLD_CYC, OLD_CYC / 54000.0,
                 100.0 * (1.0 - (dut.q_cyc / MHZ) / (OLD_CYC / 54.0)));
        $display("Tu luc du anh 2 -> f_q : %0.3f ms", (t_svm - t_f2) / 1e6);
        $display("\n---- THOI GIAN TUNG KHOI TREN FPGA (%0.1f MHz) ----", MHZ);
        $display("DERIV + HS_ITER (64 vong) : %8d chu ky = %9.4f ms  (DERIV chay song song trong moi vong)", c_iter, c_iter / (MHZ * 1e3));
        $display("FEAT (phan sau vong cuoi) : %8d chu ky = %9.4f ms", dut.q_cyc - c_iter, (dut.q_cyc - c_iter) / (MHZ * 1e3));
        $display("OC-SVM (%0d SV, 8 lan PE)   : %8d chu ky = %9.4f ms", dut.u_svm.N_SV, c_svm, c_svm / (MHZ * 1e3));
        $display("TOAN CHUOI (anh du -> co) : %8d chu ky = %9.4f ms", c_tot, c_tot / (MHZ * 1e3));
        $display("KHOI_FPGA clk_mhz=%0.3f iter=%0d feat=%0d ocsvm=%0d chain=%0d n_sv=%0d", MHZ, c_iter, dut.q_cyc - c_iter, c_svm, c_tot, dut.u_svm.N_SV);
        if (dut.sd_err != 0) $display("FAIL tb_hs_system_fast: SDRAM tu kiem tra sai %0d tu", dut.sd_err);
        else if (errs != 0)  $display("FAIL tb_hs_system_fast %0s: ket qua khac Golden", cdir);
        else $display("PASS tb_hs_system_fast %0s: SPI -> SDRAM -> HS -> OC-SVM khop Golden o %0.1f MHz, HS %0d chu ky = %0.3f ms",
                      cdir, MHZ, dut.q_cyc, dut.q_cyc / (MHZ * 1e3));
        $finish;
    end
    initial begin #400_000_000; $display("FAIL tb_hs_system_fast: het thoi gian"); $finish; end
endmodule
