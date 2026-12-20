"""Parser, signed decode and f_q range checks.

Fixture lines: REPORT_SD / REPORT_HS are the example lines printed in the thesis report (section 2.5.4);
they are used only as format fixtures, not as measured results.
"""
import pytest

from app.model_params import ModelParams
from app.uart_parser import ParseError, SdLine, decode_f, parse_line, s32

P = ModelParams()                      # RHO_Q / THR_Q of the current hs_scene_fast model
REPORT_SD = "SD E=0000 W=0800 K=3F\r\n"
REPORT_HS = "HS N=0001 Q=02 C=002F903E T=002F91B8 F=8B8BD9A2 A=1 S=00000000 Z=380D D=00 R=0002 L=0\r\n"


def hx32(v: int) -> str:
    return f"{v & 0xFFFFFFFF:08X}"


def hs_line(f_int: int, a: int, z: str = "0000", zv: str | None = None) -> str:
    base = f"HS N=0005 Q=0A C=00000010 T=00000020 F={hx32(f_int)} A={a} S=00000003 Z={z} D=01 R=000B L=0"
    return base + (f" ZV={zv}" if zv is not None else "") + "\r\n"


# ---------------------------------------------------------------- SD
def test_sd_line():
    r = parse_line(REPORT_SD, P, timestamp=1.0)
    assert isinstance(r, SdLine)
    assert (r.errors, r.words, r.clock_mhz) == (0, 0x800, 63)
    assert r.to_dict()["sdram_ok"] is True
    assert r.raw_line == "SD E=0000 W=0800 K=3F"


def test_sd_line_with_errors():
    r = parse_line("SD E=0012 W=0800 K=36\r\n", P)
    assert r.errors == 0x12 and r.clock_mhz == 54 and r.to_dict()["sdram_ok"] is False


# ---------------------------------------------------------------- HS without ZV
def test_hs_fields_from_report_line():
    r = parse_line(REPORT_HS, P, timestamp=2.0)
    assert r["n"] == 1 and r["seq"] == 2
    assert r["cycles"] == 0x002F903E == 3117118
    assert r["latency_cycles"] == 0x002F91B8
    assert r["flag"] == 1 and r["sat"] == 0 and r["zsum"] == 0x380D and r["drop"] == 0 and r["rx"] == 2
    assert r["fq_hex"] == "8B8BD9A2"
    assert r["fq_raw_signed"] == -1953769054
    assert r["zv"] is None and r["raw_line"] == REPORT_HS.strip()


def test_report_hs_line_is_inconsistent_with_current_model():
    # F = -1.8196 is below -RHO_Q/2^30 = -1.0001, the smallest value the current model can produce,
    # so this example line cannot come from the current bitstream as an un-wrapped value.
    r = parse_line(REPORT_HS, P)
    assert r["fq_status"] == "inconsistent" and r["fq"] is None


def test_hs_normal_value():
    f = int(0.5 * 2 ** 30)
    r = parse_line(hs_line(f, 0), P)
    assert r["fq_status"] == "exact_if_below" and r["fq"] == pytest.approx(0.5)


# ---------------------------------------------------------------- HS with ZV
def test_hs_with_zv():
    z = [(-1) ** i * (i * 37) for i in range(48)]
    zv = "".join(f"{v & 0xFFFF:04X}" for v in z)
    zsum = sum(v & 0xFFFF for v in z) & 0xFFFF
    f = int(-0.95 * 2 ** 30)
    r = parse_line(hs_line(f, 1, z=f"{zsum:04X}", zv=zv), P)
    assert r["zv"] == z
    assert r["zv_zsum_match"] is True
    assert r["fq_status"] == "exact" and r["fq"] == pytest.approx(-0.95, abs=1e-9)
    assert len(r["raw_line"]) == 283 - 2          # 283 characters on the wire incl. CR LF (279 + " L=x", hs_system_top.v with alarm57)


def test_hs_with_zv_mismatch_flagged_not_rejected():
    zv = "0001" * 48
    r = parse_line(hs_line(0, 0, z="0000", zv=zv), P)
    assert r["zv_zsum_match"] is False


def test_zv_wrong_length_rejected():
    with pytest.raises(ParseError):
        parse_line(hs_line(0, 0, zv="0" * 191), P)


# ---------------------------------------------------------------- signed decode of F
@pytest.mark.parametrize("u,v", [(0x00000000, 0), (0x7FFFFFFF, 2 ** 31 - 1), (0x80000000, -2 ** 31),
                                 (0xFFFFFFFF, -1), (0xC69B517F, -962899585)])
def test_s32(u, v):
    assert s32(u) == v


def test_threshold_bits():
    assert hx32(P.thr_q) == "C69B517F"


def test_decode_exact_anomaly():
    d = decode_f(hx32(P.thr_q - 1), 1, P)
    assert d["fq_status"] == "exact" and d["fq_raw_signed"] == P.thr_q - 1


def test_decode_boundary_at_threshold():
    # A = 0 at exactly THR_Q is consistent (FPGA rule is f < THR_Q)
    assert decode_f(hx32(P.thr_q), 0, P)["fq_status"] == "exact_if_below"
    assert decode_f(hx32(P.thr_q), 1, P)["fq_status"] == "inconsistent"


def test_decode_minimum_value():
    assert decode_f(hx32(-P.rho_q), 1, P)["fq_status"] == "exact"
    assert decode_f(hx32(-P.rho_q - 1), 1, P)["fq_status"] == "inconsistent"


def test_decode_detects_wrap():
    true_f = int(2.5 * 2 ** 30)                     # true f_q = 2.5 → only low 32 bits are sent
    d = decode_f(hx32(true_f), 0, P)
    assert d["fq_raw_signed"] == true_f - 2 ** 32    # looks like -1.5
    assert d["fq_status"] == "wrapped" and d["fq"] is None


def test_decode_wrap_between_thr_and_minimum():
    raw = P.thr_q - 10                               # below THR_Q but A = 0 → must be wrapped (true ≈ 3.1)
    assert decode_f(hx32(raw), 0, P)["fq_status"] == "wrapped"


def test_undetectable_wrap_limit_is_reported():
    assert P.undetected_wrap_from == pytest.approx(4 - P.rho_q / 2 ** 30)
    true_f = int(3.5 * 2 ** 30)                      # beyond the limit: F alone cannot tell
    d = decode_f(hx32(true_f), 0, P)
    assert d["fq_status"] == "exact_if_below" and d["fq_valid_below"] == pytest.approx(2.99991, abs=1e-4)


def test_unchecked_when_alpha_sign_unknown():
    p = ModelParams(alpha_nonnegative=False)
    d = decode_f(hx32(int(-1.5 * 2 ** 30)), 1, p)
    assert d["fq_status"] == "unchecked" and d["fq"] == pytest.approx(-1.5)


# ---------------------------------------------------------------- malformed lines
@pytest.mark.parametrize("line", [
    "",
    "\r\n",
    "hello",
    "HS N=0001 Q=02 C=002F903E T=002F91B8 F=8b8bd9a2 A=1 S=00000000 Z=380D D=00 R=0002",    # lower-case hex
    "HS N=0001 Q=02 C=002F903E T=002F91B8 F=8B8BD9A2 A=1 S=00000000 Z=380D D=00",           # missing R
    "HS N=0001 Q=02 C=002F903E T=002F91B8 F=8B8BD9A2 A=2 S=00000000 Z=380D D=00 R=0002",    # A not 0/1
    "HS N=0001 Q=02 C=002F903E T=002F91B8 F=8B8BD9A2 A=1 S=00000000 Z=380D D=00 R=0002 X",  # trailing junk
    "HS N=0001 Q=02 C=002F903E T=002F91B8 F=8B8BD9A2 A=1 S=00000000 Z=380D D=00 R=0002",    # no L (old bitstream)
    "S N=0001 Q=02 C=002F903E T=002F91B8 F=8B8BD9A2 A=1 S=00000000 Z=380D D=00 R=0002",     # cut at start
    "HS N=0001 Q=02 C=002F903E T=002F9",                                                    # cut at end
    "SD E=0000 W=0800",
    "SD E=0000 W=0800 K=3F extra",
    "\x00\xffHS N=0001",
])
def test_malformed_rejected(line):
    with pytest.raises(ParseError):
        parse_line(line, P)
