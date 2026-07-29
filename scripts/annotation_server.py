from __future__ import annotations

import argparse
from pathlib import Path

from cog_trace.annotation.server import run_server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local CURE annotation UI.")
    parser.add_argument("--dataset", type=Path, default=Path("annotations/pilot40_windows.json"))
    parser.add_argument("--output", type=Path, default=Path("annotations/pilot40_labels.jsonl"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    run_server(args.dataset, args.output, args.host, args.port)


if __name__ == "__main__":
    main()
