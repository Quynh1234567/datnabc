"""Khảo sát số PE của lõi OC-SVM: mô phỏng iverilog (khớp bit với Golden, đo chu kỳ)
và tổng hợp Yosys synth_gowin (ước lượng tài nguyên). Chạy: python3 -I 48_pe_sweep.py <thư mục build_scene> <ocsvm_core.v> <tb_ocsvm_core.v>"""
import re, shutil, subprocess, sys, csv
from pathlib import Path

build, core, tb = map(lambda p: Path(p).resolve(), sys.argv[1:4])
out = Path(__file__).resolve().parent / "pe_sweep"
DIM, W = 48, 16
words = [l.strip() for l in open(build / "sv_lanes.mem") if l.strip() and not l.startswith("//")]
# sv_lanes P=8: từ i*6+g chứa phần tử g*8..g*8+7, phần tử nhỏ ở bit thấp
sv = []
for i in range(len(words) // 6):
    v = []
    for g in range(6):
        x = int(words[i * 6 + g], 16)
        v += [(x >> (W * l)) & 0xFFFF for l in range(8)]
    sv.append(v)

def run(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return r.stdout + r.stderr

rows = []
for P in [p for p in range(1, DIM + 1) if DIM % p == 0 and p <= 16]:
    d = out / f"P{P}"; d.mkdir(parents=True, exist_ok=True)
    for f in ["alpha.mem", "exp_lut.mem", "ocsvm_params.vh", "test_input.mem",
              "test_expected_score.mem", "test_expected_label.mem"]:
        shutil.copy(build / f, d / f)
    with open(d / "sv_lanes.mem", "w") as fo:
        for v in sv:
            for g in range(DIM // P):
                word = 0
                for l in range(P):
                    word |= v[g * P + l] << (W * l)
                fo.write(f"{word:0{P*4}X}\n")
    log = run(["iverilog", "-g2012", f"-Ptb_ocsvm_core.P={P}", "-o", "sim", str(tb), str(core)], d)
    log += run(["vvp", "-n", "sim"], d)
    m = re.search(r"sai f_q: (\d+) \| sai co bat thuong: (\d+) \| do tre = (\d+)", log)
    assert m, log
    ys = (f"read_verilog -I. {core}; chparam -set P {P} ocsvm_core; "
          "synth_gowin -family gw2a -top ocsvm_core; stat")
    syn = run(["yowasp-yosys", "-q", "-p", ys, "-l", "syn.log"], d)
    s = (d / "syn.log").read_text()
    stat = s[s.rfind("Printing statistics"):]
    cnt = lambda pat: sum(int(n) for n in re.findall(r"^\s+(\d+)\s+(?:\S+\s+)?" + pat + r"\s*$", stat, re.M))
    lut = cnt(r"LUT[1-4]"); alu = cnt("ALU"); ff = cnt(r"DFF\w*"); mult = cnt(r"MULT\w+"); bram = cnt(r"(?:DPX9B|DPB|SP|SPX9|SDPB|SDPX9B|pROM|pROMX9)")
    cyc = int(m[3])
    rows.append(dict(P=P, G=DIM // P, sai_f=int(m[1]), sai_co=int(m[2]), chu_ky=cyc,
                     cong_thuc=114 * (DIM // P) + 11, us_63MHz=round(cyc / 63, 2),
                     LUT=lut, ALU=alu, DFF=ff, MULT=mult, BSRAM=bram))
    print(rows[-1], flush=True)

with open(out / "pe_sweep.csv", "w", newline="") as fo:
    w = csv.DictWriter(fo, rows[0].keys()); w.writeheader(); w.writerows(rows)
