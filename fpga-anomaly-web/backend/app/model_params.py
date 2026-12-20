"""Model constants needed to interpret the UART field F.

Values are read from the FPGA's ocsvm_params.vh when a path is given; the defaults
below are copied from rtl_final/hs_scene_fast/src/ocsvm_params.vh (N_SV = 114).

The PC never re-computes the OC-SVM. These constants are used only to:
  * convert the integer score to a real number (ACC_FRAC = 30 → divide by 2^30),
  * check whether the 32-bit F field can be decoded without ambiguity (see uart_parser.decode_f).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_RHO_Q = 1073834522
DEFAULT_THR_Q = -962899585
DEFAULT_ACC_FRAC = 30
DEFAULT_ACC_W = 48


@dataclass(frozen=True)
class ModelParams:
    rho_q: int = DEFAULT_RHO_Q
    thr_q: int = DEFAULT_THR_Q
    acc_frac: int = DEFAULT_ACC_FRAC
    acc_w: int = DEFAULT_ACC_W
    # Lower bound of f_q holds only if every alpha >= 0 (then f >= -RHO_Q because the RBF
    # LUT value k is unsigned). Verified for the current alpha.mem by tools/check_fq_range.py.
    alpha_nonnegative: bool = True
    source: str = "bản sao ocsvm_params.vh của hs_scene_fast có sẵn trong backend"

    @property
    def scale(self) -> int:
        return 1 << self.acc_frac

    @property
    def thr(self) -> float:
        return self.thr_q / self.scale

    @property
    def f_min_q(self) -> int | None:
        """Smallest possible f_q (integer), or None if it cannot be bounded."""
        return -self.rho_q if self.alpha_nonnegative else None

    @property
    def undetected_wrap_from(self) -> float | None:
        """Real f_q above which a wrapped F can no longer be told apart from a valid one."""
        if self.f_min_q is None:
            return None
        return ((1 << 32) + self.f_min_q) / self.scale


_RE_INT = re.compile(r"localparam\s+integer\s+(\w+)\s*=\s*(-?\d+)")
_RE_SIGNED = re.compile(r"localparam\s+signed\s+\[[^\]]+\]\s+(\w+)\s*=\s*(-?)\s*\d+'sd(\d+)")


def load_vh(path: str | Path, alpha_mem: str | Path | None = None) -> ModelParams:
    """Read RHO_Q, THR_Q, ACC_FRAC, ACC_W from ocsvm_params.vh (same regexes as 16_uart_host_test.py)."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    vals = {m.group(1): int(m.group(2)) for m in _RE_INT.finditer(text)}
    for m in _RE_SIGNED.finditer(text):
        vals[m.group(1)] = -int(m.group(3)) if m.group(2) else int(m.group(3))
    nonneg = True
    if alpha_mem is not None:
        nonneg = min(read_mem_signed(alpha_mem, 16)) >= 0
    return ModelParams(rho_q=vals["RHO_Q"], thr_q=vals["THR_Q"],
                       acc_frac=vals.get("ACC_FRAC", DEFAULT_ACC_FRAC), acc_w=vals.get("ACC_W", DEFAULT_ACC_W),
                       alpha_nonnegative=nonneg, source=str(path))


def read_mem_signed(path: str | Path, width: int) -> list[int]:
    out = []
    for ln in Path(path).read_text().splitlines():
        ln = ln.split("//")[0].strip()
        if ln:
            v = int(ln, 16)
            out.append(v - (1 << width) if v >> (width - 1) else v)
    return out
