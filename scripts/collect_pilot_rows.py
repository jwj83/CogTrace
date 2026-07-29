from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

WEAVER_FILES = {
    "step_graph.json",
    "support_calls.jsonl",
    "context_selections.jsonl",
    "state_snapshots.jsonl",
    "token_latency.json",
    "summary.json",
}
MAX_DEGRADED_STAGE_RATE = 0.05
SUPPORT_STAGES_PER_STEP = 3


def requested(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def valid_weaver_artifacts(output_path: Path, instance_id: str) -> bool:
    artifact_dir = output_path.parent / "cogtrace_online" / instance_id
    if not artifact_dir.is_dir():
        return False
    if any(not (artifact_dir / name).is_file() for name in WEAVER_FILES):
        return False
    try:
        summary = json.loads((artifact_dir / "summary.json").read_text(encoding="utf-8"))
        usage = json.loads((artifact_dir / "token_latency.json").read_text(encoding="utf-8"))
        graph = json.loads((artifact_dir / "step_graph.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not summary.get("complete") or int(summary.get("step_count", 0)) <= 0:
        return False
    # Failed request attempts are diagnostic only: the support client retries
    # malformed/transient responses, so a later successful attempt still
    # produces the requested stage output. Gate on stages that exhausted all
    # retries and used a fallback (recorded as degraded steps), not retries.
    succeeded = int(usage.get("support_calls_succeeded", 0))
    if succeeded <= 0:
        return False
    step_count = int(summary.get("step_count", 0))
    nodes = graph.get("nodes", []) if isinstance(graph, dict) else []
    degraded_stage_count = sum(
        len(node.get("degraded_stages", []))
        for node in nodes
        if isinstance(node, dict) and isinstance(node.get("degraded_stages", []), list)
    )
    # Compatibility fallback for older artifacts that recorded only degraded
    # step ids. Each such step represents at least one exhausted support stage.
    if degraded_stage_count == 0:
        degraded_stage_count = len(
            {
                int(step) for step in usage.get("degraded_steps", [])
                if isinstance(step, (int, float)) or str(step).isdigit()
            }
        )
    total_stages = step_count * SUPPORT_STAGES_PER_STEP
    return degraded_stage_count / total_stages <= MAX_DEGRADED_STAGE_RATE


def valid_row(row: dict) -> bool:
    result = row.get("test_result")
    return row.get("error") is None and isinstance(result, dict) and "git_patch" in result


def collect(
    root: Path,
    instance_ids: list[str],
    *,
    require_weaver_artifacts: bool = False,
) -> dict[str, dict]:
    wanted = set(instance_ids)
    rows: dict[str, dict] = {}
    for path in glob.glob(str(root / "**" / "output.jsonl"), recursive=True):
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    row = json.loads(line)
                    instance_id = row.get("instance_id")
                    if instance_id not in wanted or not valid_row(row):
                        continue
                    if require_weaver_artifacts and not valid_weaver_artifacts(
                        Path(path), instance_id
                    ):
                        continue
                    if instance_id in wanted:
                        rows[instance_id] = row
        except (OSError, json.JSONDecodeError):
            continue
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_root", type=Path)
    parser.add_argument("selection", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--require-weaver-artifacts", action="store_true")
    parser.add_argument("--allow-missing", action="store_true")
    args = parser.parse_args()

    instance_ids = requested(args.selection)
    rows = collect(
        args.source_root,
        instance_ids,
        require_weaver_artifacts=args.require_weaver_artifacts,
    )
    missing = [instance_id for instance_id in instance_ids if instance_id not in rows]
    if missing and not args.allow_missing:
        raise SystemExit("missing instances: " + ", ".join(missing))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(
            json.dumps(rows[item], ensure_ascii=False) + "\n"
            for item in instance_ids
            if item in rows
        ),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {"rows": len(rows), "missing": missing, "output": str(args.output)}
        )
    )


if __name__ == "__main__":
    main()
