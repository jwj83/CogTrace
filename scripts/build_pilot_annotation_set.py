from __future__ import annotations

import argparse
from pathlib import Path

from cog_trace.annotation.pilot import build_pilot_windows, write_windows


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the 40-window CURE pilot annotation set.")
    parser.add_argument("raw_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--contradictions", type=int, default=20)
    parser.add_argument("--repetitions", type=int, default=10)
    parser.add_argument("--controls", type=int, default=10)
    args = parser.parse_args()
    windows = build_pilot_windows(
        args.raw_root,
        contradiction_count=args.contradictions,
        repetition_count=args.repetitions,
        control_count=args.controls,
    )
    write_windows(windows, args.output)
    print(f"Wrote {len(windows)} windows to {args.output}")


if __name__ == "__main__":
    main()
