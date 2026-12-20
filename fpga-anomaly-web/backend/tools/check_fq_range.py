#!/usr/bin/env python3
"""Check how far the 32-bit UART field F can carry f_q for a given model.

  python tools/check_fq_range.py --vh ..\\..\\fpga\\src\\ocsvm_params.vh --alpha ..\\..\\fpga\\src\\alpha.mem --lut ..\\..\\fpga\\src\\exp_lut.mem

f_q = sum_i alpha_i * k_i - RHO_Q, with k_i = exp LUT value (unsigned, 0 when out of range).
If every alpha_i >= 0, then f_q >= -RHO_Q (all k = 0). The upper bound sum(alpha) * max(LUT) - RHO_Q
is reached only if the input is close to every support vector at once, so it is a hard bound, not a
typical value. The FPGA sends f_out[31:0], so F is exact only for -2^31 <= f_q < 2^31 (|f| < 2.0).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.model_params import load_vh, read_mem_signed  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vh", required=True)
    ap.add_argument("--alpha", required=True)
    ap.add_argument("--lut", required=True)
    a = ap.parse_args()
    p = load_vh(a.vh, a.alpha)
    alpha = read_mem_signed(a.alpha, 16)
    lut = [int(x.split("//")[0], 16) for x in Path(a.lut).read_text().splitlines() if x.split("//")[0].strip()]
    s = p.scale
    pos = sum(x for x in alpha if x > 0)
    neg = sum(x for x in alpha if x < 0)
    fmin = neg * max(lut) - p.rho_q
    fmax = pos * max(lut) - p.rho_q
    print(f"N_SV={len(alpha)}  alpha min={min(alpha)} max={max(alpha)}  (Q1.14)  LUT max={max(lut)} (Q0.16)")
    print(f"RHO_Q={p.rho_q} ({p.rho_q / s:.6f})  THR_Q={p.thr_q} ({p.thr:.6f})")
    print(f"hard bounds of f_q: [{fmin / s:.6f}, {fmax / s:.6f}]")
    print(f"lower bound inside the 32-bit range: {fmin >= -(1 << 31)}")
    print(f"upper bound inside the 32-bit range: {fmax < (1 << 31)}")
    if p.undetected_wrap_from is not None:
        print(f"a wrapped F is detected for true f_q in [2.0, {p.undetected_wrap_from:.5f}); "
              f"above {p.undetected_wrap_from:.5f} it cannot be detected from F alone")


if __name__ == "__main__":
    main()
