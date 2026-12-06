#!/usr/bin/env python3
"""BÁO CÁO TĂNG TỐC TOÀN BỘ CHUỖI TRÊN FPGA – từng khối VÀ cả chuỗi, ESP32-S3 so với FPGA.

So sánh đúng phạm vi việc FPGA làm cho mỗi cặp ảnh (ảnh xám 160×120 đã Gauss → cờ bất thường):
    DERIV + HS_ITER (64 vòng)  ·  FEAT (48 z)  ·  OC-SVM (f_q, cờ)  ·  TOÀN CHUỖI
Cả hai bên chạy cùng phép tính số nguyên, khớp từng bit (firmware tự kiểm, testbench tự kiểm).

Nguồn số liệu:
  --esp32-log   log monitor của firmware/esp32_full_bench (lưu ra file .txt)              [bắt buộc]
  --fpga-log    log mô phỏng toàn hệ thống có dòng KHOI_FPGA (Vivado: outputs_hw/vivado_fast/logs/run_all.log,
                hoặc file in từ tb_hs_system_fast) → chia thời gian FPGA theo từng khối          [bắt buộc]
  --board       (tuỳ chọn) một dòng UART đo trên board: "HS N=… C=<hex> T=<hex> …" → thay tổng
                HS và toàn chuỗi bằng số đo thật trên board; --clk là tần số board (MHz)

    python scripts/41_full_accel_report.py --esp32-log logs/esp32_full.txt \
        --fpga-log outputs_hw/vivado_fast/logs/run_all.log --board "HS N=0001 Q=02 C=002F903E T=002F91B8" --clk 63
Kết quả: outputs_hw/accel_full/<thời gian>/report.md, metrics.json, speedup.png
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def parse_esp32(p: Path) -> dict:
    t = p.read_text(encoding="utf-8", errors="replace")
    r: dict = {"stages": {}}
    for m in re.finditer(r"BENCH impl=c_int mem=(\w+) stage=(\w+) us_min=([\d.]+) us_med=([\d.]+) us_max=([\d.]+)", t):
        r["stages"].setdefault(m.group(1), {})[m.group(2)] = float(m.group(4)) / 1000.0     # ms
    m = re.search(r"#INFO bench=full .*?cpu_mhz=(\d+) case=(\w+) n_iter=(\d+) n_sv=(\d+)", t)
    if m:
        r.update(cpu_mhz=int(m.group(1)), case=m.group(2), n_iter=int(m.group(3)), n_sv=int(m.group(4)))
    m = re.search(r"KET LUAN:.*", t)
    r["ket_luan"] = m.group(0) if m else ""
    if not r["stages"]:
        sys.exit(f"Không thấy dòng BENCH trong {p} – đúng log của firmware/esp32_full_bench chưa?")
    return r


def parse_fpga(p: Path) -> dict:
    t = p.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"KHOI_FPGA clk_mhz=([\d.]+) iter=(\d+) feat=(-?\d+) ocsvm=(\d+) chain=(\d+) n_sv=(\d+)", t)
    if not m:
        sys.exit(f"Không thấy dòng KHOI_FPGA trong {p} – chạy lại mô phỏng toàn hệ thống bằng tb_hs_system_fast mới")
    r = dict(clk_mhz=float(m.group(1)), iter=int(m.group(2)), feat=int(m.group(3)), ocsvm=int(m.group(4)),
             chain=int(m.group(5)), n_sv=int(m.group(6)))
    r["pass"] = bool(re.search(r"^PASS tb_hs_system_fast", t, re.M))
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--esp32-log", required=True)
    ap.add_argument("--fpga-log", required=True)
    ap.add_argument("--board", default=None, help='dòng UART "HS N=… C=… T=…" đo trên board')
    ap.add_argument("--clk", type=float, default=None, help="MHz của board (mặc định = tần số trong --fpga-log)")
    ap.add_argument("--out", default="outputs_hw/accel_full")
    a = ap.parse_args()

    e = parse_esp32(Path(a.esp32_log))
    f = parse_fpga(Path(a.fpga_log))
    clk = a.clk or f["clk_mhz"]
    ms = lambda c, mhz=clk: c / (mhz * 1e3)                              # noqa: E731
    fp = {"hs": ms(f["iter"]), "feat": ms(f["feat"]), "ocsvm": ms(f["ocsvm"]), "chain": ms(f["chain"])}
    src = f"mô phỏng toàn hệ thống ({f['clk_mhz']:g} MHz{'' if clk == f['clk_mhz'] else f', quy đổi sang {clk:g} MHz'})"
    board = None
    if a.board:
        mc, mt = re.search(r"C=([0-9A-Fa-f]+)", a.board), re.search(r"T=([0-9A-Fa-f]+)", a.board)
        if not (mc and mt):
            sys.exit("--board phải có C=<hex> và T=<hex>")
        board = {"C": int(mc.group(1), 16), "T": int(mt.group(1), 16)}
        # trên board: C = DERIV+HS_ITER+FEAT, T = ảnh đủ → cờ. Chia C theo tỉ lệ mô phỏng.
        hs_sim = f["iter"] + f["feat"]
        fp["hs"] = ms(board["C"] * f["iter"] / hs_sim)
        fp["feat"] = ms(board["C"] * f["feat"] / hs_sim)
        fp["ocsvm"] = ms(board["T"] - board["C"])
        fp["chain"] = ms(board["T"])
        src = f"đo trên board ({clk:g} MHz, dòng UART C/T), chia khối theo mô phỏng"

    rows = [("DERIV + HS_ITER (64 vòng)", ("deriv", "iter"), "hs"), ("FEAT (48 đặc trưng z)", ("feat",), "feat"),
            ("OC-SVM (f_q, cờ)", ("ocsvm",), "ocsvm"), ("**TOÀN CHUỖI** (2 ảnh → cờ)", ("chain",), "chain")]
    mems = [m for m in ("sram", "psram") if m in e["stages"]]
    L = ["# Tăng tốc toàn bộ chuỗi trên FPGA – ESP32-S3 so với Tang Nano 20K", "",
         f"ESP32-S3 {e.get('cpu_mhz', 240)} MHz, 1 lõi, số nguyên khớp bit · ca {e.get('case', '?')} · "
         f"{e.get('n_iter', 64)} vòng · OC-SVM {e.get('n_sv', '?')} SV. FPGA: {src}, OC-SVM {f['n_sv']} SV, 8 làn PE.", ""]
    if e.get("n_sv") and e["n_sv"] != f["n_sv"]:
        L += [f"> **Cảnh báo:** ESP32 dùng mô hình {e['n_sv']} SV, FPGA {f['n_sv']} SV – export lại cho cùng mô hình.", ""]
    hdr = "| Khối | " + " | ".join(f"ESP32 ({m.upper()}) ms" for m in mems) + " | FPGA ms | " + \
        " | ".join(f"Tăng tốc ({m.upper()})" for m in mems) + " |"
    L += [hdr, "|" + "---|" * (2 + 2 * len(mems))]
    met = {"esp32": e, "fpga": f, "fpga_ms": fp, "clk_mhz": clk, "board": board, "rows": []}
    for lab, keys, fk in rows:
        ev = [sum(e["stages"][m].get(k, float("nan")) for k in keys) for m in mems]
        sp = [x / fp[fk] if fp[fk] > 0 else float("nan") for x in ev]
        fmt = lambda x: f"{x:.4f}" if x < 1 else f"{x:.2f}"                    # noqa: E731
        L.append(f"| {lab} | " + " | ".join(fmt(x) for x in ev) + f" | {fmt(fp[fk])} | " +
                 " | ".join(f"**{s:.1f}×**" for s in sp) + " |")
        met["rows"].append({"khoi": lab, "esp32_ms": dict(zip(mems, ev)), "fpga_ms": fp[fk], "speedup": dict(zip(mems, sp))})
    L += ["", "Ghi chú:",
          "- ESP32 chạy 4 khối nối tiếp. Trên FPGA, DERIV chạy song song trong mỗi vòng HS (luồng dữ liệu chung) "
          "và phần đầu của FEAT (cộng dồn 16 ô) chạy song song với vòng cuối; bảng chỉ tính phần FEAT sau vòng cuối.",
          "- Toàn chuỗi ESP32 = đo liền mạch 2 ảnh → cờ (dòng stage=chain), tức trường hợp ESP32 tự làm thay FPGA.",
          "- Toàn chuỗi FPGA = từ lúc ảnh thứ hai ghi xong vào SDRAM tới khi có cờ (T trên UART).",
          f"- Kiểm khớp bit: ESP32 `{e['ket_luan'] or '—'}` · FPGA mô phỏng {'PASS' if f['pass'] else 'chưa thấy PASS'}."]
    od = ROOT / a.out / time.strftime("%Y%m%d_%H%M%S")
    od.mkdir(parents=True, exist_ok=True)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        labs = ["Đạo hàm +\n64 vòng HS", "Trích\nđặc trưng", "OC-SVM", "Toàn chuỗi"]
        esp = [r["esp32_ms"][mems[0]] for r in met["rows"]]
        fpg = [r["fpga_ms"] for r in met["rows"]]
        fig, ax = plt.subplots(figsize=(8, 4.2))
        xs = range(len(labs))
        ax.bar([x - 0.2 for x in xs], esp, 0.4, label=f"ESP32-S3 240 MHz ({mems[0].upper()})", color="#9aa5b1")
        ax.bar([x + 0.2 for x in xs], fpg, 0.4, label=f"FPGA {clk:g} MHz", color="#2a6fdb")
        for x, s in zip(xs, [r["speedup"][mems[0]] for r in met["rows"]]):
            lab = f"{s:,.0f}×".replace(",", " ") if s >= 100 else f"{s:.1f}×".replace(".", ",")
            ax.text(x, max(esp[x], fpg[x]) * 1.3, lab, ha="center", fontsize=10, fontweight="bold")
        ax.set_yscale("log")
        ax.set_ylabel("ms / cặp ảnh (thang log)")
        ax.set_xticks(list(xs), labs)
        ax.legend(frameon=False)
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fig.savefig(od / "speedup.png", dpi=200)
        L += ["", "![speedup](speedup.png)"]
    except Exception as ex:                                                # noqa: BLE001
        print(f"(bỏ qua biểu đồ: {ex})")
    (od / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (od / "metrics.json").write_text(json.dumps(met, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print("\n".join(L))
    print(f"\n→ {od / 'report.md'}")


if __name__ == "__main__":
    main()
