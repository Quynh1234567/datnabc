#!/usr/bin/env python3
"""MÔ PHỎNG VIVADO (xsim) BẢN TẦN SỐ CAO rtl_fast – xem chi tiết kết quả và kiểm nghiệm hệ thống.

Dựng một project Vivado MỚI (outputs_hw/vivado_fast/…), không đụng project của 29_vivado_project.py.
Ba bộ mô phỏng (simset), cùng véc-tơ Golden của 04_export_fpga.py (outputs_hw/fpga/hs/case_XX):

  sim_1      tb_hs_system_fast : TOÀN HỆ THỐNG như trên board ở 63 MHz
             SPI (như ESP32) → spi_frame_rx → SDRAM (mô hình) → DERIV → HS × 64 → FEAT → OC-SVM → UART
             In: mốc thời gian từng giai đoạn, thời gian mỗi 8 vòng, bảng 48 z FPGA so Golden,
             f_q, cờ, số chu kỳ, ms, so với bản 54 MHz. Kết luận PASS / FAIL.
  sim_iter   tb_hs_iter (64 vòng) : u, v sau 64 vòng khớp uv_final.mem (khối đã sửa nhiều nhất)
  sim_deriv  tb_hs_deriv          : 19 200 gói đạo hàm khớp deriv.mem

    python scripts/39_vivado_fast.py --config configs/hw.yaml                      # sinh Tcl (63 MHz, case_01)
    vivado -mode batch -source outputs_hw/vivado_fast/run_all.tcl -log outputs_hw/vivado_fast/logs/run_all.log -nojournal
                                                                                   # chạy cả 3, không GUI
    python scripts/39_vivado_fast.py --config configs/hw.yaml --parse              # bảng PASS/FAIL + chi tiết
    vivado -mode gui   -source outputs_hw/vivado_fast/wave_system.tcl              # GUI + dạng sóng toàn hệ thống

Tuỳ chọn:
    --clk 64.8          mô phỏng ở 64,8 MHz      --case case_03     đổi ca IITB
    --ban goc           dựng project song song cho bản GỐC rtl/src ở 54 MHz (để so dạng sóng, số chu kỳ)
    --build rtl/build_scene  dùng mô hình OC-SVM khác (cần 04 + 15 export cùng mô hình đó)

Thời gian: mô phỏng toàn hệ thống ≈ 3,2 triệu chu kỳ → 10–40 phút tuỳ máy; sim_iter ~ 5–15 phút; sim_deriv < 1 phút.
Primitive Gowin rPLL được thay bằng mô hình mô phỏng (rtl_fast/sim/gowin_rpll_sim.v) tính đúng tần số
từ hệ số IDIV/FBDIV. Số liệu thời gian là chu kỳ đếm trong RTL, độc lập với chip Xilinx của project.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ocsvm_fpga.cli import base_parser, setup  # noqa: E402

FAST = ROOT / "rtl_fast"
FAST_FILES = {"hs_iter.v": "hs", "hs_deriv.v": "hs", "hs_pll.v": "sys", "hs_system_top.v": "sys"}
CLK = {54.0: 54_000_000, 63.0: 63_000_000, 64.8: 64_800_000}
HS_KEEP = ("hs_div_pipe.v", "hs_uv_ram.v", "hs_isqrt_pipe.v", "hs_feat.v", "hs_deriv.v", "hs_iter.v")


def p(x: Path) -> str:
    return x.resolve().as_posix()


def sources(ban: str, src_dir: str | None = None) -> list[Path]:
    if src_dir:  # RTL cuối của project Gowin (mọi .v trừ khối đỉnh riêng của board)
        return sorted(f for f in Path(src_dir).glob("*.v") if f.name != "hs_demo_top.v")
    rtl = ROOT / "rtl" / "src"
    s = []
    for f in HS_KEEP:
        s.append(FAST / "hs" / f if (ban == "fast" and f in FAST_FILES) else rtl / "hs" / f)
    for f in sorted((rtl / "sys").glob("*.v")):
        s.append(FAST / "sys" / f.name if (ban == "fast" and f.name in FAST_FILES) else f)
    s += [rtl / "sys" / "third_party" / "sdram.v", rtl / "ocsvm_core.v", rtl / "uart_tx.v"]
    return s


def build(args, out: Path, log):
    ban = args.ban
    clk_hz = CLK[args.clk] if ban == "fast" else 54_000_000
    hs_dir, build_dir = out / "fpga" / "hs", ROOT / args.build
    sim = FAST / "sim"
    srcs = sources(ban, args.src)
    tbs = {"sys": sim / "tb_hs_system_fast.v", "rpll": sim / "gowin_rpll_sim.v", "sdm": sim / "sdram_model.v",
           "iter": ROOT / "rtl" / "sim" / "hs" / "tb_hs_iter.v", "deriv": ROOT / "rtl" / "sim" / "hs" / "tb_hs_deriv.v"}
    mems = {"LUT_FILE": hs_dir / "mem" / "log_lut.mem", "MEAN_FILE": hs_dir / "mem" / "scaler_mean_q.mem",
            "INV_FILE": hs_dir / "mem" / "scaler_inv_q.mem", "SV_FILE": build_dir / "sv_lanes.mem",
            "ALPHA_FILE": build_dir / "alpha.mem", "EXP_FILE": build_dir / "exp_lut.mem"}
    case = hs_dir / args.case
    need = srcs + list(tbs.values()) + list(mems.values()) + \
        [hs_dir / "hs_params.vh", build_dir / "ocsvm_params.vh", case / "img1.mem", case / "feat_z.mem",
         case / "expected.txt", case / "deriv.mem", case / "uv_final.mem"]
    miss = [str(f) for f in need if not f.exists()]
    if miss:
        sys.exit("Thiếu file:\n  " + "\n  ".join(miss) +
                 "\n→ giải nén rtl_fast_63mhz.zip / vivado_fast.zip vào thư mục project; "
                 "véc-tơ: 04_export_fpga.py rồi 15_export_rtl.py --lanes 8 (cùng --config).")

    name = "hs_fast" if ban == "fast" else "hs_goc"
    vdir = out / ("vivado_neg" if args.src else "vivado_fast" if ban == "fast" else "vivado_goc")
    vdir.mkdir(parents=True, exist_ok=True)
    proj = vdir / name
    inc = (f"[list {{{p(Path(args.src))}}}]" if args.src else f"[list {{{p(hs_dir)}}} {{{p(build_dir)}}}]")
    gen = f"CLK_HZ={clk_hz} " + " ".join(f'{k}="{p(v)}"' for k, v in mems.items())
    plus_case = f"-testplusarg CASE={p(case)}"
    mem_list = " ".join(p(m) for m in mems.values())

    def simset(fs: str, tb: Path, top: str, generic: str, plus: str, extra: list[Path]) -> str:
        files = " ".join(p(f) for f in [tb] + extra)
        mk = "" if fs == "sim_1" else f"create_fileset -simset {fs}\n    set_property SOURCE_SET sources_1 [get_filesets {fs}]\n    "
        return f"""    {mk}add_files -fileset {fs} -norecurse {{{files} {mem_list}}}
    set_property file_type SystemVerilog [get_files -of_objects [get_filesets {fs}] {p(tb)}]
    set_property include_dirs {inc} [get_filesets {fs}]
    set_property top {top} [get_filesets {fs}]
    set_property top_lib xil_defaultlib [get_filesets {fs}]
    set_property generic {{{generic}}} [get_filesets {fs}]
    set_property -name {{xsim.simulate.xsim.more_options}} -value {{{plus}}} -objects [get_filesets {fs}]
    set_property -name {{xsim.simulate.runtime}} -value {{0ns}} -objects [get_filesets {fs}]
    set_property -name {{xsim.simulate.log_all_signals}} -value {{false}} -objects [get_filesets {fs}]
    set_property -name {{xsim.elaborate.debug_level}} -value {{all}} -objects [get_filesets {fs}]
"""

    create = f"""# create_project.tcl – sinh bởi scripts/39_vivado_fast.py (bản {ban}, {clk_hz / 1e6:g} MHz, {args.case})
set proj_dir "{p(proj)}"
if {{[file exists $proj_dir/{name}.xpr]}} {{
    open_project $proj_dir/{name}.xpr
}} else {{
    # mô phỏng không phụ thuộc chip: dùng {args.part} nếu Vivado có, không thì tự lấy chip đã cài (ưu tiên 7-series)
    set part {{{args.part}}}
    if {{[llength [get_parts -quiet $part]] == 0}} {{
        set part ""
        foreach pat {{xc7a* xc7s* xc7z* xc7k* xc* *}} {{
            set cand [get_parts -quiet $pat]
            if {{[llength $cand] > 0}} {{ set part [lindex $cand 0]; break }}
        }}
        if {{$part eq ""}} {{ error "Vivado chưa cài chip nào – mở Vivado Installer → Add Design Tools or Devices" }}
        puts "Không có {args.part} – dùng chip đã cài: $part (chỉ để mô phỏng, không ảnh hưởng kết quả)"
    }}
    create_project {name} $proj_dir -part $part -force
    add_files -norecurse {{{" ".join(p(s) for s in srcs)}}}
    add_files -norecurse {{{p((Path(args.src) if args.src else hs_dir) / "hs_params.vh")} {p((Path(args.src) if args.src else build_dir) / "ocsvm_params.vh")}}}
    set_property include_dirs {inc} [get_filesets sources_1]
    set_property top hs_system_top [get_filesets sources_1]
{simset("sim_1", tbs["sys"], "tb_hs_system_fast", gen, plus_case, [tbs["rpll"], tbs["sdm"]])}
{simset("sim_iter", tbs["iter"], "tb_hs_iter", "NIT=64", plus_case + " -testplusarg STALL=0 -testplusarg RATE=1", [])}
{simset("sim_deriv", tbs["deriv"], "tb_hs_deriv", "", plus_case + " -testplusarg STALL=0", [])}
    update_compile_order -fileset sources_1
}}
"""
    create = create.replace("set_property generic {} ", "# (không có generic) ")
    (vdir / "create_project.tcl").write_text(create, encoding="utf-8")

    logs = vdir / "logs"
    run = f"""# run_all.tcl – chạy 3 mô phỏng không GUI, ghi log vào {p(logs)}
source "{p(vdir / "create_project.tcl")}"
file mkdir "{p(logs)}"
foreach {{fs tag}} {{sim_deriv deriv sim_iter iter64 sim_1 system}} {{
    puts "==== BAT DAU $tag ===="
    launch_simulation -simset $fs -mode behavioral
    run all
    close_sim -force
    set src "{p(proj)}/{name}.sim/$fs/behav/xsim/simulate.log"
    if {{[file exists $src]}} {{ file copy -force $src "{p(logs)}/$tag.log" }}
    puts "==== HET $tag ===="
}}
puts "XONG. Tóm tắt: python scripts/39_vivado_fast.py --config {args.config or 'configs/hw.yaml'} --parse"
"""
    (vdir / "run_all.tcl").write_text(run, encoding="utf-8")

    T = "/tb_hs_system_fast"
    groups = [
        ("1 Xung nhịp + SPI (ESP32)", [f"{T}/clk27", f"{T}/dut/sclk", f"{T}/cs_n", f"{T}/sck", f"{T}/mosi",
                                       f"{T}/dut/f_done", f"{T}/dut/f_slot", f"{T}/dut/f_seq"]),
        ("2 SDRAM", [f"{T}/dut/tst", f"{T}/dut/sd_err", f"{T}/sd_clk", f"{T}/sd_ras", f"{T}/sd_cas", f"{T}/sd_we",
                     f"{T}/sd_ba", f"{T}/sd_a"]),
        ("3 Điều khiển HS", [f"{T}/dut/e_start", f"{T}/dut/e_seq", f"{T}/dut/ea", f"{T}/dut/eb",
                             f"{T}/dut/u_eng/busy", f"{T}/dut/u_eng/pass", f"{T}/dut/u_eng/cycles",
                             f"{T}/dut/u_eng/p_start"]),
        ("4 hs_deriv (đã pipeline)", [f"{T}/dut/u_eng/u_d/st", f"{T}/dut/u_eng/u_d/y", f"{T}/dut/u_eng/u_d/sc",
                                      f"{T}/dut/u_eng/u_d/ccur", f"{T}/dut/u_eng/u_d/cnxt",
                                      f"{T}/dut/u_eng/u_d/emit_q", f"{T}/dut/u_eng/u_d/gx_a",
                                      f"{T}/dut/u_eng/u_d/gy_a", f"{T}/dut/u_eng/u_d/gt_a",
                                      f"{T}/dut/u_eng/u_d/d16_b"]),
        ("5 hs_iter (đã pipeline)", [f"{T}/dut/u_eng/u_i/st", f"{T}/dut/u_eng/u_i/y", f"{T}/dut/u_eng/u_i/x",
                                     f"{T}/dut/u_eng/u_i/ra_n", f"{T}/dut/u_eng/u_i/s_u", f"{T}/dut/u_eng/u_i/s_m",
                                     f"{T}/dut/u_eng/u_i/s_d", f"{T}/dut/u_eng/u_i/qr0", f"{T}/dut/u_eng/u_i/qn_m",
                                     f"{T}/dut/u_eng/u_i/cm", f"{T}/dut/u_eng/u_i/pa", f"{T}/dut/u_eng/u_i/tu2a",
                                     f"{T}/dut/u_eng/u_i/su2", f"{T}/dut/u_eng/u_i/pah6",
                                     f"{T}/dut/u_eng/u_i/pal6", f"{T}/dut/u_eng/u_i/pa6",
                                     f"{T}/dut/u_eng/u_i/ram_we", f"{T}/dut/u_eng/u_i/ram_wa",
                                     f"{T}/dut/u_eng/u_i/drain_cnt"]),
        ("6 FEAT → OC-SVM", [f"{T}/dut/x_we", f"{T}/dut/x_addr", f"{T}/dut/x_data", f"{T}/dut/svm_start",
                             f"{T}/dut/svm_done", f"{T}/dut/f_out", f"{T}/dut/anomaly", f"{T}/dut/zsum"]),
        ("7 UART", [f"{T}/tx", f"{T}/dut/q_cyc"]),
    ]
    radix = {"cycles": "unsigned", "pass": "unsigned", "x_addr": "unsigned", "x_data": "signed",
             "f_out": "signed", "q_cyc": "unsigned", "y": "unsigned", "x": "unsigned", "sc": "unsigned",
             "ra_n": "unsigned", "pa": "unsigned", "ram_wa": "unsigned", "gx_a": "signed", "gy_a": "signed",
             "gt_a": "signed", "tu2a": "signed", "su2": "signed", "pah6": "signed", "pal6": "signed",
             "pa6": "signed", "d16_b": "unsigned"}
    lines = []
    for g, ws in groups:
        lines.append(f'set g [add_wave_group {{{g}}}]')
        for w in ws:
            r = radix.get(w.rsplit("/", 1)[1])
            lines.append(f'catch {{add_wave -into $g {"-radix " + r if r else ""} {{{{{w}}}}}}}')
    wave = f"""# wave_system.tcl – GUI: mô phỏng toàn hệ thống có dạng sóng (chỉ ghi các tín hiệu dưới đây)
source "{p(vdir / "create_project.tcl")}"
current_fileset -simset [get_filesets sim_1]
launch_simulation -simset sim_1 -mode behavioral
{chr(10).join(lines)}
run all
puts "Xem Tcl Console: mốc thời gian, bảng 48 z, TOM TAT, dòng PASS/FAIL. Dạng sóng: nhóm 5 để thấy pipeline hs_iter."
"""
    (vdir / "wave_system.tcl").write_text(wave, encoding="utf-8")
    log.info(f"Đã sinh Tcl ({ban}, {clk_hz / 1e6:g} MHz, {args.case}) trong {vdir}:")
    (vdir / "logs").mkdir(exist_ok=True)
    log.info(f"  vivado -mode batch -source {p(vdir / 'run_all.tcl')} -log {p(vdir / 'logs' / 'run_all.log')} -nojournal")
    log.info(f"  python scripts/39_vivado_fast.py --config {args.config or 'configs/hw.yaml'}"
             f"{' --ban goc' if ban == 'goc' else ''} --parse")
    log.info(f"  vivado -mode gui   -source {p(vdir / 'wave_system.tcl')}")


def parse(args, out: Path, log):
    vdir = out / ("vivado_neg" if args.src else "vivado_fast" if args.ban == "fast" else "vivado_goc")
    logs = vdir / "logs"
    res, L = {}, [f"# Kiểm nghiệm Vivado xsim – bản {'rtl_fast' if args.ban == 'fast' else 'gốc rtl/src'}", ""]
    L += ["| Mô phỏng | Kết quả | Chi tiết |", "|---|---|---|"]
    big = logs / "run_all.log"
    bt = big.read_text(encoding="utf-8", errors="ignore") if big.exists() else ""
    texts = {}
    for tag in ("deriv", "iter64", "system"):
        m = re.search(rf"==== BAT DAU {tag} ====(.*?)==== HET {tag} ====", bt, re.S)
        if m and re.search(r"^(PASS|FAIL)", m.group(1), re.M):
            texts[tag] = m.group(1)
        elif (logs / f"{tag}.log").exists():
            texts[tag] = (logs / f"{tag}.log").read_text(encoding="utf-8", errors="ignore")
    for tag, lab in (("deriv", "hs_deriv (đạo hàm)"), ("iter64", "hs_iter 64 vòng"), ("system", "Toàn hệ thống")):
        if tag not in texts:
            L.append(f"| {lab} | chưa chạy | không thấy kết quả trong {logs} |")
            continue
        t = texts[tag]
        m = re.search(r"^(PASS|FAIL)[^\n]*", t, re.M)
        res[tag] = {"ok": bool(m and m.group(1) == "PASS"), "line": m.group(0) if m else "không thấy PASS/FAIL"}
        L.append(f"| {lab} | **{'PASS' if res[tag]['ok'] else 'FAIL'}** | {res[tag]['line'][:160]} |")
    if "system" in texts:
        t = texts["system"]
        tl = [x.strip() for x in t.splitlines() if re.match(r"\s*\[\s*[\d.]+ ms\]", x) or x.startswith("rPLL")]
        if tl:
            L += ["", "## Mốc thời gian toàn hệ thống", "", "```"] + tl + ["```"]
        i = t.find("---- 48 dac trung z")
        j = t.find("---- TOM TAT ----")
        if i >= 0 and j > i:
            L += ["", "## 48 đặc trưng z: FPGA so với Golden Model", "", "```", t[i:j].strip(), "```"]
        if j >= 0:
            k = t.find("\n", t.find("PASS tb_hs_system_fast" if "PASS tb_hs_system_fast" in t else "FAIL", j))
            L += ["", "## Tóm tắt", "", "```", t[j:k if k > 0 else None].strip(), "```"]
    if not res:
        sys.exit(f"Chưa có log trong {logs} – chạy run_all.tcl trước")
    (vdir / "vivado_fast_summary.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (vdir / "vivado_fast_summary.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n".join(L))
    print(f"\n→ {vdir / 'vivado_fast_summary.md'}")


def main():
    ap = base_parser(__doc__)
    ap.add_argument("--clk", type=float, choices=[63.0, 64.8], default=63.0, help="MHz (bản fast)")
    ap.add_argument("--ban", choices=["fast", "goc"], default="fast", help="fast = rtl_fast; goc = rtl/src 54 MHz")
    ap.add_argument("--src", default=None, help="thư mục src của project Gowin cuối (vd fpga_gowin/hs_scene_fast_LED_57_neg/src)")
    ap.add_argument("--case", default="case_01", help="ca IITB (thư mục trong outputs_hw/fpga/hs)")
    ap.add_argument("--build", default="rtl/build", help="thư mục ocsvm_params.vh + sv_lanes.mem")
    ap.add_argument("--part", default="xc7z020clg400-1", help="chip Xilinx cho project (chỉ để mô phỏng; không có thì tự chọn chip đã cài)")
    ap.add_argument("--parse", action="store_true", help="đọc log → vivado_fast_summary.md")
    args = ap.parse_args()
    cfg, out, log, _ = setup(args, "39_vivado_fast")
    (parse if args.parse else build)(args, out, log)


if __name__ == "__main__":
    main()
