from __future__ import annotations

import json
from pathlib import Path

from scripts.collect_pilot_rows import WEAVER_FILES, collect


def _write_row(root: Path, instance_id: str = "repo__repo-1") -> Path:
    output = root / "attempt_1" / "run" / "output.jsonl"
    output.parent.mkdir(parents=True)
    output.write_text(
        json.dumps(
            {
                "instance_id": instance_id,
                "error": None,
                "test_result": {"git_patch": ""},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    return output


def _write_artifacts(
    output: Path,
    failure_count: int = 0,
    *,
    step_count: int = 20,
    degraded_steps: list[int] | None = None,
) -> None:
    artifact_dir = output.parent / "cogtrace_online" / "repo__repo-1"
    artifact_dir.mkdir(parents=True)
    for filename in WEAVER_FILES:
        (artifact_dir / filename).write_text("", encoding="utf-8")
    degraded_steps = degraded_steps or []
    (artifact_dir / "step_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "step_id": index,
                        "degraded_stages": ["cognitive_extraction"]
                        if index in degraded_steps
                        else [],
                    }
                    for index in range(step_count)
                ]
            }
        ),
        encoding="utf-8",
    )
    (artifact_dir / "summary.json").write_text(
        json.dumps({"complete": True, "step_count": step_count}), encoding="utf-8"
    )
    (artifact_dir / "token_latency.json").write_text(
        json.dumps(
            {
                "support_calls_succeeded": 20,
                "support_calls_failed": failure_count,
                "degraded_steps": degraded_steps,
            }
        ),
        encoding="utf-8",
    )


def test_weaver_collection_requires_complete_artifacts(tmp_path: Path) -> None:
    output = _write_row(tmp_path)
    assert collect(tmp_path, ["repo__repo-1"], require_weaver_artifacts=True) == {}
    _write_artifacts(output)
    rows = collect(tmp_path, ["repo__repo-1"], require_weaver_artifacts=True)
    assert rows["repo__repo-1"]["test_result"]["git_patch"] == ""


def test_weaver_collection_allows_failed_attempts_when_retry_succeeds(tmp_path: Path) -> None:
    output = _write_row(tmp_path)
    _write_artifacts(output, failure_count=2)
    rows = collect(tmp_path, ["repo__repo-1"], require_weaver_artifacts=True)
    assert "repo__repo-1" in rows


def test_weaver_collection_rejects_high_degraded_step_rate(tmp_path: Path) -> None:
    output = _write_row(tmp_path)
    _write_artifacts(
        output,
        failure_count=10,
        step_count=10,
        degraded_steps=[1, 2],
    )
    assert collect(tmp_path, ["repo__repo-1"], require_weaver_artifacts=True) == {}


def test_weaver_collection_allows_degraded_step_rate_at_threshold(tmp_path: Path) -> None:
    output = _write_row(tmp_path)
    _write_artifacts(output, failure_count=10, step_count=20, degraded_steps=[1, 2, 3])
    rows = collect(tmp_path, ["repo__repo-1"], require_weaver_artifacts=True)
    assert "repo__repo-1" in rows
