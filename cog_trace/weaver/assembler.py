from __future__ import annotations

from dataclasses import dataclass

from cog_trace.weaver.schema import StepNode


@dataclass(frozen=True)
class PendingAction:
    thought: str
    action: str
    tool_name: str
    tool_call_id: str
    action_event_id: str


class StepAssembler:
    """Pair OpenHands actions and observations into one immutable TAO node."""

    def __init__(self) -> None:
        self._pending: dict[str, PendingAction] = {}
        self._completed_tool_calls: set[str] = set()
        self._next_step_id = 0

    def add_action(self, action: PendingAction) -> None:
        if not action.tool_call_id or action.tool_call_id in self._completed_tool_calls:
            return
        self._pending.setdefault(action.tool_call_id, action)

    def add_observation(
        self,
        *,
        tool_call_id: str,
        observation: str,
        observation_event_id: str,
    ) -> StepNode | None:
        if tool_call_id in self._completed_tool_calls:
            return None
        action = self._pending.pop(tool_call_id, None)
        if action is None:
            return None
        node = StepNode(
            step_id=self._next_step_id,
            thought=action.thought,
            action=action.action,
            observation=observation,
            tool_name=action.tool_name,
            tool_call_id=tool_call_id,
            action_event_id=action.action_event_id,
            observation_event_id=observation_event_id,
        )
        self._next_step_id += 1
        self._completed_tool_calls.add(tool_call_id)
        return node
