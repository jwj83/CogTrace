from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from cog_trace.annotation.review import check_annotation


def main() -> None:
    parser = argparse.ArgumentParser(description="Review CURE pilot labels for conflicts.")
    parser.add_argument("--dataset", type=Path, default=Path("annotations/pilot40_windows.json"))
    parser.add_argument("--labels", type=Path, default=Path("annotations/pilot40_labels.jsonl"))
    args = parser.parse_args()
    windows = {
        item["window_id"]: item
        for item in json.loads(args.dataset.read_text(encoding="utf-8"))
    }
    labels = []
    if args.labels.exists():
        labels = [
            json.loads(line)
            for line in args.labels.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    completed = [item for item in labels if item.get("status") == "complete"]
    behavior = Counter(item.get("behavior_label", "missing") for item in completed)
    relation = Counter(item.get("evidence_relation", "missing") for item in completed)
    conflicts = []
    for item in labels:
        window = windows.get(item.get("window_id"))
        if not window:
            conflicts.append((item.get("window_id"), ["标签引用了未知窗口。"], []))
            continue
        review = check_annotation(window, item)
        if review["errors"] or review["warnings"]:
            conflicts.append((item["window_id"], review["errors"], review["warnings"]))
    print(f"Completed: {len(completed)}/{len(windows)}")
    print(f"Behavior labels: {dict(behavior)}")
    print(f"Evidence relations: {dict(relation)}")
    print(f"Windows requiring review: {len(conflicts)}")
    for window_id, errors, warnings in conflicts:
        print(f"\n{window_id}")
        for message in errors:
            print(f"  ERROR: {message}")
        for message in warnings:
            print(f"  WARN: {message}")


if __name__ == "__main__":
    main()

