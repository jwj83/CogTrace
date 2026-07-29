#!/usr/bin/env python3
"""Recover a finished SWE-bench row from its durable event checkpoint.

This is for the narrow case where the Agent reached Finish and its event/CogTrace
artifacts are durable, but the evaluator process died before appending EvalOutput.
The recovery is explicitly marked in ``test_result`` for later auditing.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _instruction(events: list[dict[str, Any]]) -> str:
    for event in events:
        if event.get("source") != "user":
            continue
        message = event.get("llm_message") or {}
        parts = message.get("content") or []
        texts = [part.get("text", "") for part in parts if isinstance(part, dict)]
        text = "".join(texts).strip()
        if text:
            return text
    raise ValueError("checkpoint has no user instruction")


def _combined_metrics(events: list[dict[str, Any]]) -> dict[str, Any]:
    stats = None
    for event in reversed(events):
        if event.get("key") == "stats" and isinstance(event.get("value"), dict):
            stats = event["value"]
            break
    if stats is None:
        raise ValueError("checkpoint has no final stats event")

    usage_metrics = (stats.get("usage_to_metrics") or {}).values()
    token_keys = (
        "prompt_tokens",
        "completion_tokens",
        "cache_read_tokens",
        "cache_write_tokens",
        "reasoning_tokens",
    )
    accumulated = {key: 0 for key in token_keys}
    accumulated.update(
        {"model": "default", "context_window": 0, "per_turn_token": 0, "response_id": ""}
    )
    costs: list[Any] = []
    latencies: list[Any] = []
    token_usages: list[Any] = []
    total_cost = 0.0
    max_budget = None
    for metrics in usage_metrics:
        if not isinstance(metrics, dict):
            continue
        total_cost += float(metrics.get("accumulated_cost") or 0.0)
        if metrics.get("max_budget_per_task") is not None:
            max_budget = metrics["max_budget_per_task"]
        tokens = metrics.get("accumulated_token_usage") or {}
        for key in token_keys:
            accumulated[key] += int(tokens.get(key) or 0)
        accumulated["context_window"] = max(
            accumulated["context_window"], int(tokens.get("context_window") or 0)
        )
        costs.extend(metrics.get("costs") or [])
        latencies.extend(metrics.get("response_latencies") or [])
        token_usages.extend(metrics.get("token_usages") or [])
    return {
        "model_name": "default",
        "accumulated_cost": total_cost,
        "max_budget_per_task": max_budget,
        "accumulated_token_usage": accumulated,
        "costs": costs,
        "response_latencies": latencies,
        "token_usages": token_usages,
    }


def _atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
                stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--instance-id", required=True)
    parser.add_argument("--git-patch", type=Path, required=True)
    args = parser.parse_args()

    rows = _load_jsonl(args.output)
    if any(row.get("instance_id") == args.instance_id for row in rows):
        print(f"already present: {args.instance_id}")
        return
    if not rows:
        raise ValueError("output must contain a metadata template row")

    events = _load_jsonl(args.checkpoint)
    row = {
        "instance_id": args.instance_id,
        "attempt": 1,
        "test_result": {
            "git_patch": args.git_patch.read_text(encoding="utf-8"),
            "cogtrace_online": True,
            "cogtrace_mode": "shadow",
            "recovered_from_event_checkpoint": True,
        },
        "instruction": _instruction(events),
        "metadata": copy.deepcopy(rows[0].get("metadata")),
        "history": events,
        "metrics": _combined_metrics(events),
        "error": None,
        "instance": None,
        "runtime_runs": None,
    }

    updated = [*rows, row]
    if len({item.get("instance_id") for item in updated}) != len(updated):
        raise ValueError("recovery would create a duplicate instance_id")
    _atomic_jsonl(args.output, updated)

    critic_output = args.output.with_name("output.critic_attempt_1.jsonl")
    if critic_output.exists():
        critic_rows = _load_jsonl(critic_output)
        if not any(item.get("instance_id") == args.instance_id for item in critic_rows):
            _atomic_jsonl(critic_output, [*critic_rows, row])

    audit = args.output.parent / f"recovery_{args.instance_id.replace('__', '_')}.json"
    audit.write_text(
        json.dumps(
            {
                "instance_id": args.instance_id,
                "checkpoint": str(args.checkpoint),
                "git_patch_bytes": len(row["test_result"]["git_patch"].encode()),
                "history_events": len(events),
                "reason": "evaluator exited after Agent Finish during CogTrace drain",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"recovered {args.instance_id}: events={len(events)}")


if __name__ == "__main__":
    main()
