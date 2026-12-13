"""Backward-compatible launcher for gateway keys."""

import sys
from pathlib import Path

from inference_gateway.cli.main import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1], ["keys", *sys.argv[1:]])
