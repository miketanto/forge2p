"""Allow running with: cd python && python -m tools.mtgo_gui"""

import os
import sys

# Ensure forge2p is importable
_src_dir = os.path.join(os.path.dirname(__file__), "../../src")
if _src_dir not in sys.path:
    sys.path.insert(0, os.path.abspath(_src_dir))

import webbrowser
import uvicorn

from tools.mtgo_gui.app import app  # noqa: E402

port = 8080
print(f"Starting Forge MTGO GUI on http://localhost:{port}")
webbrowser.open(f"http://localhost:{port}")
uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
