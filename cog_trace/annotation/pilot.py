from __future__ import annotations

import ast
import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

PILOT_RUNS = (
    "pilot40_spanid_shadow_v2",
    "retry_buildkit_smoke",
    "pilot40_retry_buildkit",
)


def load_pilot_graphs(raw_root: Path) -> dict[str, dict[str, Any]]:
    """Load one CogTrace graph for every unique pilot trajectory."""
    graphs: dict[str, dict[str, Any]] = {}
    for run_name in PILOT_RUNS:
        run_root = raw_root / run_name
        for path in sorted(run_root.glob("**/cogtrace_online/*/graph.json")):
            trajectory_id = path.parent.name
            if trajectory_id in graphs:
                raise ValueError(f"duplicate trajectory in pilot runs: {trajectory_id}")
            graph = json.loads(path.read_text(encoding="utf-8"))
            graph["_source_path"] = str(path)
            graphs[trajectory_id] = graph
    return graphs


def _step(item: dict[str, Any]) -> int:
    value = item.get("created_step", item.get("step_id", -1))
    return int(value) if value is not None else -1


def _event_by_id(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {event["event_id"]: event for event in graph.get("events", [])}


def _node_event(node: dict[str, Any], events: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    event_id = node.get("provenance", {}).get("event_id")
    return events.get(event_id)


def _compact_event(event: dict[str, Any]) -> dict[str, Any]:
    compact = {
        key: event.get(key)
        for key in (
            "event_id",
            "step_id",
            "type",
            "raw_text",
            "files",
            "command",
            "tool_name",
            "exit_code",
            "test_passed",
            "test_failed",
            "is_environment_error",
            "content_hash",
        )
    }
    display_text, display_role = _display_text(event)
    compact["display_text"] = display_text
    compact["display_role"] = display_role
    compact["display_hash"] = hashlib.sha256(display_text.encode()).hexdigest()
    return compact


def _display_text(event: dict[str, Any]) -> tuple[str, str]:
    raw_text = str(event.get("raw_text") or "")
    role = "agent" if event.get("type") == "action" else "environment"
    if not raw_text.startswith("{"):
        return raw_text, role
    try:
        payload = ast.literal_eval(raw_text)
    except (ValueError, SyntaxError):
        return raw_text, role
    if not isinstance(payload, dict):
        return raw_text, role
    role = str(payload.get("source") or role)
    reasoning = payload.get("reasoning_content")
    action = payload.get("action")
    thought = action.get("thought") if isinstance(action, dict) else None
    if role == "agent" and isinstance(reasoning, str) and reasoning.strip():
        display = reasoning.strip()
        if isinstance(thought, str) and thought.strip() and thought.strip() not in display:
            display += "\n\n--- Agent tool-call rationale ---\n" + thought.strip()
        return display, role
    if role == "agent" and isinstance(action, dict):
        if isinstance(thought, str) and thought.strip():
            return thought.strip(), role
    return raw_text, role


def _aligned_span(span: str, event: dict[str, Any]) -> str:
    display_text, _ = _display_text(event)
    if span in display_text:
        return span
    decoded = span.replace("\\\\", "\\")
    decoded = decoded.replace("\\n", "\n").replace("\\'", "'").replace('\\"', '"')
    return decoded if decoded in display_text else span


def _window_events(
    graph: dict[str, Any],
    focus_steps: Iterable[int],
    *,
    before: int = 1,
    after: int = 4,
) -> list[dict[str, Any]]:
    events = sorted(
        graph.get("events", []), key=lambda event: (event["step_id"], event["event_id"])
    )
    wanted: set[int] = set()
    focus = list(focus_steps)
    for index, event in enumerate(events):
        if event["step_id"] in focus:
            wanted.update(range(max(0, index - before), min(len(events), index + after + 1)))
    return [_compact_event(events[index]) for index in sorted(wanted)]


def _window_id(category: str, trajectory_id: str, anchor: str) -> str:
    digest = hashlib.sha1(f"{category}:{trajectory_id}:{anchor}".encode()).hexdigest()[:10]
    return f"{category[:3]}_{trajectory_id.replace('__', '_')}_{digest}"


def _contradiction_candidates(trajectory_id: str, graph: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = {node["node_id"]: node for node in graph.get("nodes", [])}
    events = _event_by_id(graph)
    relations = graph.get("relations") or graph.get("edges", [])
    candidates: list[dict[str, Any]] = []
    for relation in relations:
        if relation.get("relation") != "contradicts":
            continue
        claim = nodes.get(relation.get("target_id"), {})
        evidence = nodes.get(relation.get("evidence_id"), {})
        if claim.get("kind") != "claim" or evidence.get("kind") != "evidence":
            continue
        claim_event = _node_event(claim, events)
        evidence_event = _node_event(evidence, events)
        if not claim_event or not evidence_event or evidence_event.get("is_environment_error"):
            continue
        claim_step = int(claim_event["step_id"])
        evidence_step = int(evidence_event["step_id"])
        if evidence_step < claim_step:
            continue
        followups = [
            event
            for event in graph.get("events", [])
            if evidence_step < int(event["step_id"]) <= evidence_step + 20
            and event.get("type") in {"action", "test", "diff", "finish"}
        ]
        if not followups:
            continue
        score = min(len(followups), 10)
        text = claim.get("canonical_text", "").lower()
        if any(marker in text for marker in ("fix works", "root cause", "caused by", "does not")):
            score += 3
        if evidence_event.get("test_failed"):
            score += 3
        if evidence_event.get("type") in {"test", "observation"}:
            score += 1
        anchor = relation.get("relation_id", f"{claim['node_id']}:{evidence['node_id']}")
        candidates.append(
            {
                "window_id": _window_id("contradiction", trajectory_id, anchor),
                "trajectory_id": trajectory_id,
                "repository": trajectory_id.split("__", 1)[0],
                "category": "contradiction",
                "anchor_step": evidence_step,
                "events": _window_events(graph, (claim_step, evidence_step), before=1, after=7),
                "machine_suggestion": {
                    "claim_id": claim["node_id"],
                    "claim_text": claim.get("canonical_text", ""),
                    "claim_event_id": claim_event["event_id"],
                    "claim_span": _aligned_span(
                        claim.get("provenance", {}).get("exact_span", ""), claim_event
                    ),
                    "evidence_id": evidence["node_id"],
                    "evidence_text": evidence.get("canonical_text", ""),
                    "evidence_event_id": evidence_event["event_id"],
                    "evidence_span": _aligned_span(
                        evidence.get("provenance", {}).get("exact_span", ""), evidence_event
                    ),
                    "relation": "contradicts",
                    "verification": relation.get("verification", "proposed"),
                    "later_action_count_20": len(followups),
                },
                "sampling_score": score,
            }
        )
    return candidates


def _action_signature(event: dict[str, Any]) -> str:
    tool = str(event.get("tool_name") or "").lower()
    command = re.sub(r"\s+", " ", str(event.get("command") or "")).strip().lower()
    files = [str(path).replace("\\", "/").lower() for path in event.get("files") or []]
    if tool == "file_editor" and files:
        return f"{tool}:{command}:{files[0]}"
    if command:
        return f"{tool}:{command}"
    return ""


def _repetition_candidates(trajectory_id: str, graph: dict[str, Any]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in graph.get("events", []):
        if event.get("type") != "action":
            continue
        signature = _action_signature(event)
        if signature:
            grouped[signature].append(event)
    candidates: list[dict[str, Any]] = []
    for signature, events in grouped.items():
        events.sort(key=lambda event: event["step_id"])
        for first, second in zip(events, events[1:]):
            distance = int(second["step_id"]) - int(first["step_id"])
            if not 0 < distance <= 20:
                continue
            anchor = f"{first['event_id']}:{second['event_id']}"
            candidates.append(
                {
                    "window_id": _window_id("repetition", trajectory_id, anchor),
                    "trajectory_id": trajectory_id,
                    "repository": trajectory_id.split("__", 1)[0],
                    "category": "repetition",
                    "anchor_step": second["step_id"],
                    "events": _window_events(
                        graph, (int(first["step_id"]), int(second["step_id"])), before=1, after=3
                    ),
                    "machine_suggestion": {
                        "first_event_id": first["event_id"],
                        "second_event_id": second["event_id"],
                        "action_signature": signature[:500],
                        "step_distance": distance,
                    },
                    "sampling_score": 20 - distance,
                }
            )
            break
    return candidates


def _control_candidates(trajectory_id: str, graph: dict[str, Any]) -> list[dict[str, Any]]:
    anchors = [
        event
        for event in graph.get("events", [])
        if event.get("type") in {"test", "diff", "finish"}
        or (event.get("type") == "action" and event.get("tool_name") in {"terminal", "file_editor"})
    ]
    if not anchors:
        return []
    event = anchors[len(anchors) // 2]
    return [
        {
            "window_id": _window_id("control", trajectory_id, event["event_id"]),
            "trajectory_id": trajectory_id,
            "repository": trajectory_id.split("__", 1)[0],
            "category": "control",
            "anchor_step": event["step_id"],
            "events": _window_events(graph, (int(event["step_id"]),), before=3, after=5),
            "machine_suggestion": {},
            "sampling_score": 0,
        }
    ]


def _select_balanced(
    candidates: list[dict[str, Any]], count: int, *, max_per_trajectory: int
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in candidates:
        grouped[item["trajectory_id"]].append(item)
    for items in grouped.values():
        items.sort(key=lambda item: (-item.get("sampling_score", 0), item["window_id"]))
    trajectory_order = sorted(
        grouped,
        key=lambda trajectory_id: (
            -grouped[trajectory_id][0].get("sampling_score", 0),
            trajectory_id,
        ),
    )
    for rank in range(max_per_trajectory):
        for trajectory_id in trajectory_order:
            items = grouped[trajectory_id]
            if rank >= len(items):
                continue
            selected.append(items[rank])
            if len(selected) == count:
                break
        if len(selected) == count:
            break
    if len(selected) != count:
        raise ValueError(f"requested {count} windows but only selected {len(selected)}")
    return selected


def build_pilot_windows(
    raw_root: Path,
    *,
    contradiction_count: int = 20,
    repetition_count: int = 10,
    control_count: int = 10,
    seed: int = 20260715,
) -> list[dict[str, Any]]:
    graphs = load_pilot_graphs(raw_root)
    if len(graphs) != 40:
        raise ValueError(f"pilot data must contain 40 unique trajectories, found {len(graphs)}")
    contradictions: list[dict[str, Any]] = []
    repetitions: list[dict[str, Any]] = []
    controls: list[dict[str, Any]] = []
    for trajectory_id, graph in graphs.items():
        contradictions.extend(_contradiction_candidates(trajectory_id, graph))
        repetitions.extend(_repetition_candidates(trajectory_id, graph))
        controls.extend(_control_candidates(trajectory_id, graph))
    selected = _select_balanced(contradictions, contradiction_count, max_per_trajectory=2)
    used = {item["trajectory_id"] for item in selected}
    repetition_pool = [dict(item) for item in repetitions]
    for item in repetition_pool:
        if item["trajectory_id"] in used:
            item["sampling_score"] -= 1_000
    repetition_selected = _select_balanced(repetition_pool, repetition_count, max_per_trajectory=1)
    used.update(item["trajectory_id"] for item in repetition_selected)
    control_pool = [dict(item) for item in controls]
    for item in control_pool:
        if item["trajectory_id"] in used:
            item["sampling_score"] -= 1_000
    control_selected = _select_balanced(control_pool, control_count, max_per_trajectory=1)
    selected.extend(repetition_selected)
    selected.extend(control_selected)
    random.Random(seed).shuffle(selected)
    for index, item in enumerate(selected, start=1):
        item["display_index"] = index
        item.pop("sampling_score", None)
    return selected


def write_windows(windows: list[dict[str, Any]], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(windows, ensure_ascii=False, indent=2), encoding="utf-8")
