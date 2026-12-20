import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# alarm clips written by the tests go to a temporary folder, never to backend/recordings
os.environ["FPGA_WEB_REC_DIR"] = tempfile.mkdtemp(prefix="fpga_web_rec_")
