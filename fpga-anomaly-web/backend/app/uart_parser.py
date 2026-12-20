"""Parser for the text lines the FPGA sends over UART (hs_system_top.v, lines 188–374).

Formats (hex upper case, CR LF at the end; the FPGA format is NOT changed here):
  SD E=eeee W=wwww K=kk
  HS N=nnnn Q=qq C=cccccccc T=tttttttt F=ffffffff A=a S=ssssssss Z=zzzz D=dd R=rrrr L=l[ ZV=<192 hex>]   (L is required)
  L (bitstream with alarm57.v) = the 5/7 alarm decided on the FPGA, 0 or 1. Older bitstreams omit it.

RE_HS, RE_SD and s32() are copied verbatim from kiemke/src/demo1_project/scripts/27_demo_monitor.py
(lines 29–31 and 35–36). Difference: that script used re.search(), which also accepts a line with
extra text before or after the fields. Here a line must match completely (optionally followed by the
ZV= field), so a corrupted line is rejected instead of being half-read.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

from .model_params import ModelParams

# ---- copied from 27_demo_monitor.py -------------------------------------------------------
RE_HS = re.compile(r"HS N=([0-9A-F]{4}) Q=([0-9A-F]{2}) C=([0-9A-F]{8}) T=([0-9A-F]{8}) F=([0-9A-F]{8}) "
                   r"A=([0-9A-F]) S=([0-9A-F]{8}) Z=([0-9A-F]{4}) D=([0-9A-F]{2}) R=([0-9A-F]{4})")
RE_SD = re.compile(r"SD E=([0-9A-F]{4}) W=([0-9A-F]{4}) K=([0-9A-F]{2})")


def s32(v: int) -> int:
    return v - (1 << 32) if v >= 1 << 31 else v
# --------------------------------------------------------------------------------------------

RE_TAIL = re.compile(r"(?: L=([0-9A-F]))?(?: ZV=([0-9A-F]{192}))?")
N_Z = 48


class ParseError(ValueError):
    pass


@dataclass
class SdLine:
    errors: int
    words: int
    clock_mhz: int
    raw_line: str
    timestamp: float = field(default_factory=time.time)
    kind: str = "sd"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "sd", "timestamp": self.timestamp, "errors": self.errors, "words": self.words,
                "clock_mhz": self.clock_mhz, "sdram_ok": self.errors == 0, "raw_line": self.raw_line}


def decode_f(fq_hex: str, flag: int, p: ModelParams) -> dict[str, Any]:
    """Decode the 32-bit F field and say how far the value can be trusted.

    The FPGA keeps f_q in a 48-bit accumulator (ACC_FRAC = 30) but sends only f_out[31:0].
    So F is exact only while -2 <= f_q < 2. What is known for sure:
      * f_q >= -RHO_Q / 2^30 (≈ -1.0001) when every alpha >= 0 (true for the current model);
      * the flag A is computed on the full 48-bit value in the FPGA, so A is never affected.
    Status values:
      exact          A = 1: true f_q < THR_Q < 0, inside the safe range → F is the exact value.
      exact_if_below  A = 0 and F >= THR_Q: F is exact unless the true f_q >= ~3.0, which F alone
                      cannot reveal (a wrap of 2^32 lands back inside the valid range).
      wrapped        F is impossible for this model (below -RHO_Q, or below THR_Q while A = 0):
                      the value overflowed 32 bits; true f_q >= 2. fq is set to None.
      inconsistent   A = 1 but F says f_q >= THR_Q, or below -RHO_Q: F and A disagree for this
                      model (e.g. a line produced by another model/bitstream). fq is set to None.
      unchecked      model bounds unknown (alpha sign not verified); fq given without guarantee.
    """
    raw_u = int(fq_hex, 16)
    raw = s32(raw_u)
    fmin = p.f_min_q
    if fmin is None:
        status = "unchecked"
    elif flag == 1:
        status = "exact" if fmin <= raw < p.thr_q else "inconsistent"
    else:
        status = "exact_if_below" if raw >= p.thr_q else "wrapped"
    fq = raw / p.scale if status in ("exact", "exact_if_below", "unchecked") else None
    return {"fq_hex": fq_hex, "fq_raw_unsigned": raw_u, "fq_raw_signed": raw, "fq": fq, "fq_status": status,
            "fq_valid_below": p.undetected_wrap_from}


def parse_hs(line: str, p: ModelParams, timestamp: float | None = None) -> dict[str, Any]:
    m = RE_HS.match(line)
    if not m:
        raise ParseError("HS fields do not match the expected format")
    rest = line[m.end():]
    zv = None
    mt = RE_TAIL.fullmatch(rest)
    if not mt:
        raise ParseError(f"unexpected text after R= field: {rest[:40]!r}")
    l_hex, zv_hex = mt.groups()
    if zv_hex:
        zv = [s16(int(zv_hex[i * 4:i * 4 + 4], 16)) for i in range(N_Z)]
    if l_hex is None:
        raise ParseError("missing L field: bitstream without the 5/7 filter on the FPGA (alarm57.v)")
    fpga_alarm = int(l_hex, 16)
    if fpga_alarm not in (0, 1):
        raise ParseError(f"L must be 0 or 1, got {l_hex}")
    n, qs, c, tt, f, a, s, z, d, r = m.groups()
    flag = int(a, 16)
    if flag not in (0, 1):
        raise ParseError(f"A must be 0 or 1, got {a}")
    rec: dict[str, Any] = {
        "kind": "hs",
        "timestamp": time.time() if timestamp is None else timestamp,
        "n": int(n, 16),
        "seq": int(qs, 16),
        "cycles": int(c, 16),
        "latency_cycles": int(tt, 16),
        "flag": flag,
        "sat": int(s, 16),
        "zsum": int(z, 16),
        "drop": int(d, 16),
        "rx": int(r, 16),
        "zv": zv,
        "fpga_alarm": fpga_alarm,
        "zv_zsum_match": None if zv is None else (sum(v & 0xFFFF for v in zv) & 0xFFFF) == int(z, 16),
        "raw_line": line,
    }
    rec.update(decode_f(f, flag, p))
    return rec


def parse_sd(line: str, timestamp: float | None = None) -> SdLine:
    m = RE_SD.fullmatch(line)
    if not m:
        raise ParseError("SD fields do not match the expected format")
    return SdLine(errors=int(m.group(1), 16), words=int(m.group(2), 16), clock_mhz=int(m.group(3), 16),
                  raw_line=line, timestamp=time.time() if timestamp is None else timestamp)


def s16(v: int) -> int:
    return v - (1 << 16) if v >= 1 << 15 else v


def parse_line(line: str, p: ModelParams, timestamp: float | None = None):
    """Return a dict for HS, an SdLine for SD, or raise ParseError. CR/LF and spaces at the ends are stripped."""
    line = line.strip("\r\n ")
    if not line:
        raise ParseError("empty line")
    if line.startswith("HS "):
        return parse_hs(line, p, timestamp)
    if line.startswith("SD "):
        return parse_sd(line, timestamp)
    raise ParseError(f"unknown line type: {line[:40]!r}")
