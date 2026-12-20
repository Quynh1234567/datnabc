#!/usr/bin/env python3
"""Start the backend and serve the Dashboard.

  python run.py                                   # DEMO, synthetic scores
  python run.py --replay path\\fpga_results.csv    # DEMO, replay a 27_demo_monitor.py CSV or a UART log
  python run.py --mode live --port COM5           # LIVE, FPGA on COM5 (115200 8N1)
  python run.py --list-ports                      # show COM ports

Open http://localhost:8000 afterwards.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.model_params import ModelParams, load_vh  # noqa: E402
from app.service import Settings  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["demo", "live"], default="demo")
    ap.add_argument("--port", help="COM port of the Tang Nano 20K (e.g. COM5)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--esp-port", help="LIVE: COM port of the ESP32-S3 for the camera preview (optional)")
    ap.add_argument("--esp-baud", type=int, default=2000000, help="baud of the ESP32 port (current firmware: 2000000)")
    ap.add_argument("--replay", help="DEMO: replay fpga_results.csv or a text log of UART lines")
    ap.add_argument("--replay-rate", type=float, default=None, help="lines/s for replay (default: CSV timing, else 12.5)")
    ap.add_argument("--params-vh", help="ocsvm_params.vh of the bitstream on the board (default: built-in copy)")
    ap.add_argument("--alpha-mem", help="alpha.mem, to verify alpha >= 0 (needed for the f_q range check)")
    ap.add_argument("--clock-mhz", type=float, default=None,
                    help="only used to convert C/T to ms until the board sends its SD line")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--http-port", type=int, default=8000)
    ap.add_argument("--list-ports", action="store_true")
    a = ap.parse_args()

    if a.list_ports:
        from serial.tools import list_ports
        for p in list_ports.comports():
            print(f"{p.device:10s} {p.description}")
        return
    if a.mode == "live" and not a.port:
        ap.error("--mode live needs --port (see --list-ports)")

    params = load_vh(a.params_vh, a.alpha_mem) if a.params_vh else ModelParams()
    settings = Settings(mode=a.mode, port=a.port, baud=a.baud, replay=a.replay, replay_rate=a.replay_rate,
                        clock_mhz=a.clock_mhz, params=params, esp_port=a.esp_port, esp_baud=a.esp_baud)

    import uvicorn
    from app.main import create_app
    print(f"Mode: {a.mode.upper()}" + (f" · {a.port} @ {a.baud}" if a.mode == "live" else "")
          + f" · open http://{a.host}:{a.http_port}")
    uvicorn.run(create_app(settings), host=a.host, port=a.http_port, log_level="info")


if __name__ == "__main__":
    main()
