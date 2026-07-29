from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ContextPolicy = Literal["contextweaver", "cognitive", "cognitive_v2", "cognitive_v3"]
ValidationStatus = Literal["valid", "invalid", "degraded"]
ActionStatus = Literal["unknown", "succeeded", "failed"]
EvidenceStatus = Literal["unknown", "supported", "contradicted", "verified"]
AgentCommitment = Literal["candidate", "active", "abandoned"]
ObligationStatus = Literal["pending", "satisfied", "violated"]
ObligationKind = Literal[
    "source_patch",
    "target_reproduction",
    "target_resolution",
    "edge_coverage",
    "regression_check",
    "patch_hygiene",
]
RelationType = Literal[
    "DEPENDS_ON",
    "SUPPORTS",
    "CONTRADICTS",
    "MOTIVATES",
    "REVISES",
]


@dataclass
class StepNode:
    step_id: int
    thought: str
    action: str
    observation: str
    tool_name: str = ""
    tool_call_id: str = ""
    action_event_id: str = ""
    observation_event_id: str = ""
    summary: str = ""
    dependency_summary: str = ""
    parents: list[int] = field(default_factory=list)
    validation: ValidationStatus = "valid"
    cognitive_delta: dict[str, Any] = field(default_factory=dict)
    is_test: bool = False
    test_status: str = ""
    degraded_stages: list[str] = field(default_factory=list)
    action_status: ActionStatus = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ClaimState:
    claim_id: str
    canonical_text: str
    origin_step: int
    evidence_status: EvidenceStatus = "unknown"
    agent_commitment: AgentCommitment = "candidate"
    latest_evidence_step: int | None = None
    latest_revision_step: int | None = None
    evidence_steps: list[int] = field(default_factory=list)
    motivated_action_steps: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VerificationObligation:
    obligation_id: str
    kind: ObligationKind
    text: str
    origin_step: int = 0
    status: ObligationStatus = "pending"
    latest_evidence_step: int | None = None
    evidence: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TypedEdge:
    source_step: int
    target_step: int
    relation: RelationType
    claim_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContextSelection:
    step_id: int
    policy: ContextPolicy
    selected_step_ids: list[int]
    dependency_step_ids: list[int] = field(default_factory=list)
    epistemic_step_ids: list[int] = field(default_factory=list)
    reasons: dict[int, list[str]] = field(default_factory=dict)
    state_card: str = ""
    estimated_tokens: int = 0
    degraded: bool = False
    dropped_step_ids: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["reasons"] = {str(key): value for key, value in self.reasons.items()}
        return data


@dataclass
class SupportCallAudit:
    step_id: int
    stage: str
    attempt: int
    latency_ms: float
    succeeded: bool
    request: dict[str, Any]
    response: dict[str, Any] | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
