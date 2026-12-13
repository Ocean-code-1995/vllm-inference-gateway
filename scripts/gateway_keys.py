"""Compatibility entry point for repository Make targets."""

import sys
from pathlib import Path
from inference_gateway.cli.main import main

if __name__ == "__main__":
    sys.argv.insert(1, "keys")
    main(Path(__file__).resolve().parents[1])
