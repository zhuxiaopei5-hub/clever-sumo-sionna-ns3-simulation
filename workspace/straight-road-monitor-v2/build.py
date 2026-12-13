#!/usr/bin/env python3
"""Build this application with the configured matching ns-3 SDK."""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from build_network import build_target
if __name__ == "__main__":
    build_target(HERE)
