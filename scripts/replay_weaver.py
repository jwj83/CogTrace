from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from cog_trace.weaver import OpenAIJsonSupportClient, PendingAction, StepAssembler
from cog_trace.weaver.manager import WeaverManager


def text_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(text_content(item) for item in value)
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return str(value["text"])
        if "content" in value:
            return text_content(value["content"])
    return ""


def load_instance(path: Path, instance_id: str) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            item = json.loads(line)
            if item.get("instance_id") == instance_id:
                return item
    raise ValueError(f"instance not found in {path}: {instance_id}")


def replay(
    trajectory: dict[str, Any],
    manager: WeaverManager,
    *,
    limit_steps: int | None = None,
) -> None:
    assembler = StepAssembler()
    for event in trajectory.get("history", []):
        kind = event.get("kind")
        if kind == "MessageEvent" and event.get("source") == "user":
            if not manager.issue_text:
                manager.issue_text = text_content(event.get("llm_message", {}))
        elif kind == "ActionEvent":
            tool_call_id = str(event.get("tool_call_id") or "")
            reasoning = str(event.get("reasoning_content") or "")
            thought = text_content(event.get("thought", []))
            assembler.add_action(
                PendingAction(
                    thought="\n".join(part for part in (reasoning, thought) if part),
                    action=json.dumps(
                        {
                            "tool": event.get("tool_name", ""),
                            "arguments": event.get("action") or {},
                        },
                        ensure_ascii=False,
                    ),
                    tool_name=str(event.get("tool_name") or ""),
                    tool_call_id=tool_call_id,
                    action_event_id=str(event.get("id") or ""),
                )
            )
        elif kind == "ObservationEvent":
            node = assembler.add_observation(
                tool_call_id=str(event.get("tool_call_id") or ""),
                observation=text_content(event.get("observation", {})),
                observation_event_id=str(event.get("id") or ""),
            )
            if node is not None:
                manager.process_step(node)
                manager.select_context(node.step_id)
                if limit_steps is not None and len(manager.nodes) >= limit_steps:
                    return


def save(manager: WeaverManager, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "step_graph.json").write_text(
        json.dumps(manager.graph_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    for name, items in (
        ("support_calls.jsonl", [item.to_dict() for item in manager.client.audits]),
        (
            "context_selections.jsonl",
            [item.to_dict() for item in manager.context_selections],
        ),
        ("state_snapshots.jsonl", manager.snapshots),
    ):
        (output_dir / name).write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
            encoding="utf-8",
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay an OpenHands trajectory as StepNodes")
    parser.add_argument("output_jsonl", type=Path)
    parser.add_argument("instance_id")
    parser.add_argument("llm_config", type=Path)
    parser.add_argument(
        "--policy",
        choices=["contextweaver", "cognitive", "cognitive_v2", "cognitive_v3"],
        required=True,
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-parents", type=int, default=3)
    parser.add_argument("--ancestry-size", type=int, default=5)
    parser.add_argument("--limit-steps", type=int)
    args = parser.parse_args()

    config = json.loads(args.llm_config.read_text(encoding="utf-8"))
    model = str(config["model"])
    if model.startswith("openai/"):
        model = model.removeprefix("openai/")
    client = OpenAIJsonSupportClient(
        base_url=str(config["base_url"]),
        model=model,
        api_key=str(config.get("api_key") or ""),
        timeout_seconds=float(config.get("timeout") or 600),
        max_retries=2,
        max_tokens=min(int(config.get("max_output_tokens") or 2048), 2048),
    )
    manager = WeaverManager(
        policy=args.policy,
        client=client,
        max_parents=args.max_parents,
        ancestry_size=args.ancestry_size,
    )
    replay(
        load_instance(args.output_jsonl, args.instance_id),
        manager,
        limit_steps=args.limit_steps,
    )
    save(manager, args.output_dir)
    print(
        json.dumps(
            {
                "policy": args.policy,
                "steps": len(manager.nodes),
                "edges": len(manager.edges),
                "claims": len(manager.claims),
                "degraded_steps": [
                    node.step_id for node in manager.nodes.values() if node.validation == "degraded"
                ],
                "output_dir": str(args.output_dir),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
