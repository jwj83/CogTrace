from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from cog_trace.weaver.client import JsonSupportClient
from cog_trace.weaver.prompts import (
    COGNITIVE_EXTRACTION,
    COGNITIVE_PARENTS,
    COGNITIVE_SUMMARY,
    COGNITIVE_V2_EXTRACTION,
    COGNITIVE_V2_PARENTS,
    COGNITIVE_V2_SUMMARY,
    CONTEXTWEAVER_DEPENDENCY,
    CONTEXTWEAVER_EXTRACTION,
    CONTEXTWEAVER_PARENTS,
)
from cog_trace.weaver.schema import (
    AgentCommitment,
    ClaimState,
    ContextPolicy,
    ContextSelection,
    StepNode,
    TypedEdge,
    VerificationObligation,
)

_TEST_PATTERN = re.compile(
    r"(?:^|\s)(?:"
    r"pytest|tox|unittest|npm\s+test|pnpm\s+test|yarn\s+test|cargo\s+test|"
    # Django's own suite is commonly invoked without pytest on SWE-bench.
    r"(?:python(?:\d+(?:\.\d+)?)?\s+)?(?:\S*/)?manage\.py\s+test|"
    r"python(?:\d+(?:\.\d+)?)?\s+-m\s+django\s+test|"
    r"django-admin(?:\.py)?\s+test|"
    r"(?:python(?:\d+(?:\.\d+)?)?\s+)?\S*runtests\.py"
    r")",
    re.IGNORECASE,
)
_TEST_FAILURE_PATTERN = re.compile(
    r"(?:^|\n)\s*(?:FAILED|FAILURES?|ERRORS?)(?::|\s|\(|$)|"
    r"\.\.\.\s+(?:FAIL|ERROR)\s*(?:\n|$)|"
    r"\b\d+\s+failed\b|"
    r"Traceback \(most recent call last\):",
    re.IGNORECASE,
)
_TEST_SUCCESS_PATTERN = re.compile(
    r"(?:^|\n)\s*OK(?:\s|\(|$)|"
    r"\b\d+\s+passed\b|"
    r"\ball tests passed\b",
    re.IGNORECASE,
)
_ACTION_FAILURE_PATTERN = re.compile(
    r"\[An error occurred during execution\.\]|"
    r"No replacement was performed|"
    r"(?:command|process) (?:failed|exited) with (?:exit )?code [1-9]\d*|"
    r"Process exited with code [1-9]\d*|"
    r"Permission denied|command not found",
    re.IGNORECASE,
)
_MUTATING_ACTION_PATTERN = re.compile(
    r'"command"\s*:\s*"(?:str_replace|insert|create|write|delete)"|'
    r"\b(?:apply_patch|str_replace|write_file|create_file)\b",
    re.IGNORECASE,
)
_ENVIRONMENT_FAILURE_PATTERN = re.compile(
    r"ModuleNotFoundError|No module named|command not found|Permission denied|"
    r"Could not find a version that satisfies|Temporary failure in name resolution|"
    r"ConnectionError|Network is unreachable",
    re.IGNORECASE,
)
_TEST_FILE_PATTERN = re.compile(r'(?:(?:^|[/\\])tests?(?:[/\\])|test_[^/\\]+\.py\b)', re.I)
_SOURCE_FILE_PATTERN = re.compile(r'[/\\][^/\\]+\.(?:py|js|ts|tsx|java|go|rs|rb|php|c|cc|cpp|h)\b', re.I)
_EDGE_CASE_PATTERN = re.compile(r"\b(?:edge|corner|reverse|symmetric|both|case|variant)\b", re.I)
_FOCUSED_TEST_PATTERN = re.compile(
    r"(?:::|\btest_[A-Za-z0-9_]+\b|runtests\.py\s+\S+\.\S+|"
    r"(?:pytest|django-admin(?:\.py)?\s+test)\s+\S+[/.:]\S+)",
    re.I,
)
_SPAN_BOUNDARY = re.compile(r"(?<=[.!?。！？])(?:\s+|(?=\n))|\n+")


def approximate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4) if text else 0


def _spans(prefix: str, text: str, max_chars: int = 1200) -> list[dict[str, Any]]:
    if not text:
        return []
    boundaries = [0, *(match.end() for match in _SPAN_BOUNDARY.finditer(text)), len(text)]
    ranges: list[tuple[int, int]] = []
    for start, end in zip(boundaries, boundaries[1:]):
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        while end - start > max_chars:
            cut = text.rfind(" ", start, start + max_chars + 1)
            if cut <= start:
                cut = start + max_chars
            ranges.append((start, cut))
            start = cut
            while start < end and text[start].isspace():
                start += 1
        if start < end:
            ranges.append((start, end))
    return [
        {
            "span_id": f"{prefix}:s{index}",
            "text": text[start:end],
            "start": start,
            "end": end,
        }
        for index, (start, end) in enumerate(ranges)
    ]


@dataclass
class WeaverManager:
    policy: ContextPolicy
    client: JsonSupportClient
    max_parents: int = 3
    ancestry_size: int = 5
    issue_text: str = ""
    nodes: dict[int, StepNode] = field(default_factory=dict)
    edges: list[TypedEdge] = field(default_factory=list)
    claims: dict[str, ClaimState] = field(default_factory=dict)
    goals: list[str] = field(default_factory=list)
    constraints: list[dict[str, Any]] = field(default_factory=list)
    snapshots: list[dict[str, Any]] = field(default_factory=list)
    context_selections: list[ContextSelection] = field(default_factory=list)
    latest_test_step: int | None = None
    obligations: dict[str, VerificationObligation] = field(default_factory=dict)
    issue_contract_seeded: bool = False

    def __post_init__(self) -> None:
        if self.policy not in {"contextweaver", "cognitive", "cognitive_v2", "cognitive_v3"}:
            raise ValueError("policy must be contextweaver, cognitive, cognitive_v2, or cognitive_v3")
        if self.max_parents < 1:
            raise ValueError("max_parents must be positive")
        if self.ancestry_size < 1:
            raise ValueError("ancestry_size must be positive")

    def process_step(self, node: StepNode) -> StepNode:
        if node.step_id in self.nodes:
            return self.nodes[node.step_id]
        if node.step_id < 0:
            raise ValueError("step_id must be non-negative")
        if self.policy == "cognitive_v3":
            self._seed_verification_contract()
        node.is_test = bool(_TEST_PATTERN.search(node.action)) or "test" in node.tool_name.lower()
        node.action_status = self._infer_action_status(node)
        if node.is_test:
            node.test_status = self._infer_test_status(node.observation)
            self.latest_test_step = node.step_id
        if self.policy == "contextweaver":
            self._process_contextweaver(node)
        else:
            self._process_cognitive(node)
        if self.policy == "cognitive_v3":
            self._update_verification_obligations(node)
        self.nodes[node.step_id] = node
        self._snapshot(node.step_id)
        return node

    def _process_contextweaver(self, node: StepNode) -> None:
        extraction = self._call_or_fallback(
            node,
            "node_extraction",
            CONTEXTWEAVER_EXTRACTION,
            {"step": self._step_payload(node)},
            {"summary": self._fallback_summary(node), "valid": True},
        )
        node.summary = str(extraction.get("summary") or self._fallback_summary(node))
        if extraction.get("valid") is False:
            node.validation = "invalid"
        parents = self._call_or_fallback(
            node,
            "parent_selection",
            CONTEXTWEAVER_PARENTS.replace("MAX_PARENTS", str(self.max_parents)),
            {
                "current": {"step_id": node.step_id, "summary": node.summary},
                "history": self._history_index(),
                "max_parents": self.max_parents,
            },
            {"parents": self._fallback_parents(node.step_id)},
        )
        node.parents = self._validate_parents(node.step_id, parents.get("parents", []))
        self._add_dependency_edges(node)
        dependency = self._call_or_fallback(
            node,
            "dependency_summarization",
            CONTEXTWEAVER_DEPENDENCY,
            {
                "current_summary": node.summary,
                "parents": self._parent_summaries(node.parents),
            },
            {"dependency_summary": node.summary},
        )
        node.dependency_summary = str(dependency.get("dependency_summary") or node.summary)

    def _process_cognitive(self, node: StepNode) -> None:
        if self.policy in {"cognitive_v2", "cognitive_v3"}:
            self._process_cognitive_v2(node)
            return
        span_list = [
            *_spans("issue", self.issue_text),
            *_spans(f"step{node.step_id}:thought", node.thought),
            *_spans(f"step{node.step_id}:action", node.action),
            *_spans(f"step{node.step_id}:observation", node.observation),
        ]
        extraction = self._call_or_fallback(
            node,
            "cognitive_extraction",
            COGNITIVE_EXTRACTION,
            {
                "step": self._step_payload(node),
                "source_spans": span_list,
                "known_claims": [claim.to_dict() for claim in self.claims.values()],
            },
            {
                "summary": self._fallback_summary(node),
                "valid": True,
                "goals": [],
                "constraints": [],
                "claims": [],
                "evidence": [],
                "action_basis": [],
                "commitment_updates": [],
            },
        )
        node.summary = str(extraction.get("summary") or self._fallback_summary(node))
        # In v2 a structurally assembled TAO remains usable even when its tool
        # action fails. A failed edit is important evidence, not an invalid node.
        if extraction.get("valid") is False and self.policy != "cognitive_v2":
            node.validation = "invalid"
        delta = self._ingest_cognitive_delta(node, extraction, span_list)
        node.cognitive_delta = delta
        parent_result = self._call_or_fallback(
            node,
            "typed_parent_selection",
            COGNITIVE_PARENTS.replace("MAX_PARENTS", str(self.max_parents)),
            {
                "current": {"step_id": node.step_id, "summary": node.summary},
                "history": self._history_index(),
                "known_claims": [claim.to_dict() for claim in self.claims.values()],
                "current_cognitive_delta": delta,
                "max_parents": self.max_parents,
            },
            {"parents": self._fallback_parents(node.step_id), "evidence_relations": []},
        )
        node.parents = self._validate_parents(node.step_id, parent_result.get("parents", []))
        self._add_dependency_edges(node)
        self._ingest_evidence_relations(node, parent_result.get("evidence_relations", []))
        summary = self._call_or_fallback(
            node,
            "cognitive_summarization",
            COGNITIVE_SUMMARY,
            {
                "current_summary": node.summary,
                "parents": self._parent_summaries(node.parents),
                "claim_states": [claim.to_dict() for claim in self.claims.values()],
                "cognitive_delta": node.cognitive_delta,
            },
            {"dependency_summary": node.summary, "cognitive_summary": self.state_card()},
        )
        node.dependency_summary = str(summary.get("dependency_summary") or node.summary)
        node.cognitive_delta["cognitive_summary"] = str(
            summary.get("cognitive_summary") or self.state_card()
        )

    def _process_cognitive_v2(self, node: StepNode) -> None:
        include_issue = not self.nodes
        extraction = self._call_or_fallback(
            node,
            "cognitive_extraction",
            COGNITIVE_V2_EXTRACTION,
            {
                "step": self._step_payload(node),
                "issue": self.issue_text if include_issue else "",
                "known_claims": self._compact_relevant_claims(node),
            },
            {
                "summary": self._fallback_summary(node),
                "goals": [],
                "constraints": [],
                "claims": [],
                "evidence": [],
                "action_basis": [],
                "commitment_updates": [],
            },
        )
        node.summary = str(extraction.get("summary") or self._fallback_summary(node))
        grounded, quote_spans = self._ground_v2_quotes(
            node, extraction, include_issue=include_issue
        )
        delta = self._ingest_cognitive_delta(node, grounded, quote_spans)
        node.cognitive_delta = delta
        compact_delta = self._compact_delta(delta)
        parent_result = self._call_or_fallback(
            node,
            "typed_parent_selection",
            COGNITIVE_V2_PARENTS.replace("MAX_PARENTS", str(self.max_parents)),
            {
                "current": {"step_id": node.step_id, "summary": node.summary},
                "history": self._history_index(),
                "known_claims": self._compact_relevant_claims(node),
                "current_cognitive_delta": compact_delta,
                "max_parents": self.max_parents,
            },
            {"parents": self._fallback_parents(node.step_id), "evidence_relations": []},
        )
        node.parents = self._validate_parents(node.step_id, parent_result.get("parents", []))
        self._add_dependency_edges(node)
        relations = parent_result.get("evidence_relations", [])
        self._ingest_evidence_relations(node, relations)
        summary = self._call_or_fallback(
            node,
            "cognitive_summarization",
            COGNITIVE_V2_SUMMARY,
            {
                "current_summary": node.summary,
                "parents": self._parent_summaries(node.parents),
                "current_cognitive_delta": compact_delta,
                "evidence_relations": relations,
                "action_status": node.action_status,
            },
            {"dependency_summary": node.summary},
        )
        node.dependency_summary = str(summary.get("dependency_summary") or node.summary)

    def _seed_verification_contract(self) -> None:
        if self.issue_contract_seeded:
            return
        self.issue_contract_seeded = True
        self.goals.append("Resolve the reported behavior with a minimal, executable source-code patch.")
        deterministic = [
            "The final patch must contain a non-test source-code change.",
            "The reported behavior must be reproduced and shown to change from failing to passing.",
            "Relevant regression tests and important edge cases must be checked before finish.",
        ]
        if "do not edit tests" in self.issue_text.lower():
            deterministic.append("Do not edit tests unless the issue explicitly requires it.")
        self.constraints.extend(
            {"text": text, "status": "unresolved", "origin_step": 0}
            for text in deterministic
        )
        specs = [
            ("source_patch", "Final diff contains an applied non-test source-code change."),
            ("target_reproduction", "Reproduce the issue with a focused failing command or test."),
            ("target_resolution", "Run the same focused reproduction after the patch and observe it pass."),
            ("edge_coverage", "Check a boundary, reverse, or symmetric case implied by the fix."),
            ("regression_check", "Run relevant regression tests after the source patch."),
            ("patch_hygiene", "Do not finish with a test-only patch or an unapplied/empty source edit."),
        ]
        self.obligations = {
            kind: VerificationObligation(obligation_id=f"v_{kind}", kind=kind, text=text)
            for kind, text in specs
        }

    def _update_verification_obligations(self, node: StepNode) -> None:
        source_mutation = (
            node.action_status == "succeeded"
            and self._is_mutating_action(node)
            and bool(_SOURCE_FILE_PATTERN.search(node.action))
            and not bool(_TEST_FILE_PATTERN.search(node.action))
        )
        test_mutation = (
            node.action_status == "succeeded"
            and self._is_mutating_action(node)
            and bool(_TEST_FILE_PATTERN.search(node.action))
        )
        if source_mutation:
            self._satisfy_obligation("source_patch", node, "A source edit executed successfully.")
            self._satisfy_obligation("patch_hygiene", node, "A non-test source edit is present.")
        if test_mutation and self.obligations["source_patch"].status != "satisfied":
            item = self.obligations["patch_hygiene"]
            item.status = "violated"
            item.latest_evidence_step = node.step_id
            item.evidence = "A test file was edited before any successful source edit."
        if node.is_test and node.test_status == "failed" and not self._is_environment_failure(node.step_id, node):
            self._satisfy_obligation("target_reproduction", node, "A focused test command produced a functional failure.")
        if node.is_test and node.test_status == "passed" and self._has_source_mutation_before(node.step_id):
            self._satisfy_obligation("regression_check", node, "Tests passed after a successful source edit.")
            had_failed_reproduction = any(
                step.step_id < node.step_id
                and step.is_test
                and step.test_status == "failed"
                and not self._is_environment_failure(step.step_id, step)
                for step in self.nodes.values()
            )
            if had_failed_reproduction:
                self._satisfy_obligation("target_resolution", node, "A post-patch test passed after an earlier functional failure.")
            elif _FOCUSED_TEST_PATTERN.search(node.action):
                # An agent may implement before writing/running the exact
                # reproduction. A focused post-patch test is still useful
                # target evidence, although weaker than an observed fail-to-pass.
                self._satisfy_obligation("target_reproduction", node, "A focused issue-specific test was executed after the patch.")
                self._satisfy_obligation("target_resolution", node, "The focused issue-specific test passed after the source edit.")
            discussed_edge_case = _EDGE_CASE_PATTERN.search(f"{node.thought} {node.action}") or any(
                step.step_id < node.step_id
                and _EDGE_CASE_PATTERN.search(f"{step.thought} {step.action}")
                for step in self.nodes.values()
            )
            if discussed_edge_case:
                self._satisfy_obligation("edge_coverage", node, "An explicitly identified edge/reverse case passed.")
        self._sync_constraint_statuses()

    def _has_source_mutation_before(self, step_id: int) -> bool:
        return any(
            step.step_id < step_id
            and step.action_status == "succeeded"
            and self._is_mutating_action(step)
            and bool(_SOURCE_FILE_PATTERN.search(step.action))
            and not bool(_TEST_FILE_PATTERN.search(step.action))
            for step in self.nodes.values()
        )

    def _satisfy_obligation(self, kind: str, node: StepNode, evidence: str) -> None:
        item = self.obligations[kind]
        item.status = "satisfied"
        item.latest_evidence_step = node.step_id
        item.evidence = evidence

    def _sync_constraint_statuses(self) -> None:
        source_ok = self.obligations["source_patch"].status == "satisfied"
        target_ok = self.obligations["target_resolution"].status == "satisfied"
        validation_ok = all(
            self.obligations[kind].status == "satisfied"
            for kind in ("edge_coverage", "regression_check")
        )
        hygiene_ok = self.obligations["patch_hygiene"].status == "satisfied"
        checks = [source_ok, target_ok, validation_ok, hygiene_ok]
        for index, constraint in enumerate(self.constraints[: len(checks)]):
            constraint["status"] = "satisfied" if checks[index] else "unresolved"

    def _compact_relevant_claims(self, node: StepNode, limit: int = 8) -> list[dict[str, Any]]:
        current_tokens = set(
            re.findall(r"[A-Za-z_][A-Za-z0-9_.-]+", f"{node.thought} {node.action}".lower())
        )

        def score(claim: ClaimState) -> tuple[int, int]:
            claim_tokens = set(
                re.findall(r"[A-Za-z_][A-Za-z0-9_.-]+", claim.canonical_text.lower())
            )
            overlap = len(current_tokens & claim_tokens)
            priority = overlap * 10
            if claim.agent_commitment == "active":
                priority += 4
            if claim.evidence_status == "contradicted":
                priority += 5
            latest = max(
                claim.origin_step,
                claim.latest_evidence_step or -1,
                claim.latest_revision_step or -1,
                *(claim.motivated_action_steps or [-1]),
            )
            return priority, latest

        ranked = sorted(self.claims.values(), key=score, reverse=True)[:limit]
        return [
            {
                "claim_id": claim.claim_id,
                "text": claim.canonical_text[:240],
                "evidence_status": claim.evidence_status,
                "commitment": claim.agent_commitment,
                "latest_step": max(
                    claim.origin_step,
                    claim.latest_evidence_step or -1,
                    claim.latest_revision_step or -1,
                ),
            }
            for claim in ranked
        ]

    @staticmethod
    def _compact_delta(delta: dict[str, Any]) -> dict[str, Any]:
        return {
            "claims": [
                {
                    "claim_id": item.get("claim_id"),
                    "text": str(item.get("text") or "")[:240],
                    "commitment": item.get("commitment"),
                }
                for item in delta.get("claims", [])
            ],
            "evidence": [str(item.get("text") or "")[:320] for item in delta.get("evidence", [])],
            "action_basis_claim_ids": [
                item.get("claim_id") for item in delta.get("action_basis", [])
            ],
            "commitment_updates": [
                {"claim_id": item.get("claim_id"), "commitment": item.get("commitment")}
                for item in delta.get("commitment_updates", [])
            ],
        }

    def _ground_v2_quotes(
        self,
        node: StepNode,
        extraction: dict[str, Any],
        *,
        include_issue: bool,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        grounded = {key: value for key, value in extraction.items()}
        spans: list[dict[str, Any]] = []
        sources = {
            "goals": ("issue", self.issue_text if include_issue else ""),
            "constraints": ("issue", self.issue_text if include_issue else ""),
            "claims": (f"step{node.step_id}:thought", node.thought),
            "evidence": (f"step{node.step_id}:observation", node.observation),
            "action_basis": (f"step{node.step_id}:thought", node.thought),
            "commitment_updates": (f"step{node.step_id}:thought", node.thought),
        }
        for group, (prefix, source) in sources.items():
            accepted: list[dict[str, Any]] = []
            raw_items = extraction.get(group, [])
            if not isinstance(raw_items, list):
                grounded[group] = accepted
                continue
            for index, raw in enumerate(raw_items):
                if not isinstance(raw, dict):
                    continue
                quote = str(raw.get("quote") or "")
                start = source.find(quote) if quote else -1
                if start < 0:
                    continue
                span_id = f"{prefix}:q{index}"
                spans.append(
                    {
                        "span_id": span_id,
                        "text": quote,
                        "start": start,
                        "end": start + len(quote),
                    }
                )
                accepted.append({**raw, "span_id": span_id})
            grounded[group] = accepted
        return grounded, spans

    def _call_or_fallback(
        self,
        node: StepNode,
        stage: str,
        prompt: str,
        payload: dict[str, Any],
        fallback: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            return self.client.call_json(
                step_id=node.step_id,
                stage=stage,
                system_prompt=prompt,
                payload=payload,
            )
        except BaseException:
            node.validation = "degraded"
            node.degraded_stages.append(stage)
            return fallback

    def _ingest_cognitive_delta(
        self,
        node: StepNode,
        extraction: dict[str, Any],
        spans: list[dict[str, Any]],
    ) -> dict[str, Any]:
        valid_spans = {str(span["span_id"]): span for span in spans}
        delta: dict[str, Any] = {
            "goals": [],
            "constraints": [],
            "claims": [],
            "evidence": [],
            "action_basis": [],
            "commitment_updates": [],
        }
        for item in extraction.get("goals", []):
            if self._valid_grounded_item(item, valid_spans, ("issue:",)):
                text = str(item.get("text", "")).strip()
                if text and text not in self.goals:
                    self.goals.append(text)
                    delta["goals"].append(dict(item))
        for item in extraction.get("constraints", []):
            if self._valid_grounded_item(item, valid_spans, ("issue:",)):
                text = str(item.get("text", "")).strip()
                if text and all(entry["text"] != text for entry in self.constraints):
                    entry = {"text": text, "status": "unresolved", "origin_step": node.step_id}
                    self.constraints.append(entry)
                    delta["constraints"].append({**dict(item), **entry})

        local_claim_ids: list[str] = []
        for index, item in enumerate(extraction.get("claims", [])):
            if not self._valid_grounded_item(item, valid_spans, (f"step{node.step_id}:thought:",)):
                continue
            existing_id = str(item.get("existing_claim_id") or "")
            claim_id = existing_id if existing_id in self.claims else f"c{node.step_id}_{index}"
            commitment = str(item.get("commitment") or "candidate")
            if commitment not in {"candidate", "active"}:
                commitment = "candidate"
            if claim_id not in self.claims:
                self.claims[claim_id] = ClaimState(
                    claim_id=claim_id,
                    canonical_text=str(item.get("text") or "").strip(),
                    origin_step=node.step_id,
                    agent_commitment=commitment,  # type: ignore[arg-type]
                )
            elif commitment == "active":
                self._set_commitment(self.claims[claim_id], "active", node.step_id)
            local_claim_ids.append(claim_id)
            delta["claims"].append({**dict(item), "claim_id": claim_id})

        for item in extraction.get("evidence", []):
            if self._valid_grounded_item(item, valid_spans, (f"step{node.step_id}:observation:",)):
                delta["evidence"].append(dict(item))

        for item in extraction.get("action_basis", []):
            if not self._valid_grounded_item(item, valid_spans, (f"step{node.step_id}:thought:",)):
                continue
            claim_id = str(item.get("claim_id") or "")
            if claim_id not in self.claims:
                try:
                    claim_id = local_claim_ids[int(item.get("claim_index"))]
                except (IndexError, TypeError, ValueError):
                    continue
            claim = self.claims[claim_id]
            self._set_commitment(claim, "active", node.step_id)
            if node.step_id not in claim.motivated_action_steps:
                claim.motivated_action_steps.append(node.step_id)
            self.edges.append(
                TypedEdge(
                    source_step=claim.origin_step,
                    target_step=node.step_id,
                    relation="MOTIVATES",
                    claim_id=claim_id,
                )
            )
            delta["action_basis"].append({**dict(item), "claim_id": claim_id})

        for item in extraction.get("commitment_updates", []):
            if not self._valid_grounded_item(item, valid_spans, (f"step{node.step_id}:thought:",)):
                continue
            claim_id = str(item.get("claim_id") or "")
            commitment = str(item.get("commitment") or "")
            if claim_id not in self.claims or commitment not in {"active", "abandoned"}:
                continue
            old = self.claims[claim_id].agent_commitment
            self._set_commitment(
                self.claims[claim_id],
                commitment,
                node.step_id,  # type: ignore[arg-type]
            )
            if old != commitment:
                self.edges.append(
                    TypedEdge(
                        source_step=self.claims[claim_id].origin_step,
                        target_step=node.step_id,
                        relation="REVISES",
                        claim_id=claim_id,
                        metadata={"from": old, "to": commitment},
                    )
                )
            delta["commitment_updates"].append(dict(item))
        for item in delta["claims"]:
            replacement_id = str(item.get("claim_id") or "")
            revises_id = str(item.get("revises_claim_id") or "")
            if (
                replacement_id in self.claims
                and revises_id in self.claims
                and revises_id != replacement_id
                and self.claims[revises_id].agent_commitment == "abandoned"
                and self.claims[revises_id].latest_revision_step == node.step_id
            ):
                existing_revision = next(
                    (
                        edge
                        for edge in self.edges
                        if edge.relation == "REVISES"
                        and edge.claim_id == revises_id
                        and edge.target_step == node.step_id
                    ),
                    None,
                )
                if existing_revision is not None:
                    existing_revision.metadata["replacement_claim_id"] = replacement_id
                else:
                    self.edges.append(
                        TypedEdge(
                            source_step=self.claims[revises_id].origin_step,
                            target_step=node.step_id,
                            relation="REVISES",
                            claim_id=revises_id,
                            metadata={"replacement_claim_id": replacement_id},
                        )
                    )
        return delta

    @staticmethod
    def _valid_grounded_item(
        item: Any,
        valid_spans: dict[str, dict[str, Any]],
        allowed_prefixes: tuple[str, ...],
    ) -> bool:
        if not isinstance(item, dict):
            return False
        span_id = str(item.get("span_id") or "")
        has_content = (
            bool(
                str(
                    item.get("text") or item.get("claim_id") or item.get("claim_index") or ""
                ).strip()
            )
            or item.get("claim_index") == 0
        )
        return has_content and span_id in valid_spans and span_id.startswith(allowed_prefixes)

    def _ingest_evidence_relations(self, node: StepNode, relations: Any) -> None:
        if not isinstance(relations, list):
            return
        known_steps = set(self.nodes) | {node.step_id}
        for item in relations:
            if not isinstance(item, dict):
                continue
            claim_id = str(item.get("claim_id") or "")
            relation = str(item.get("relation") or "").upper()
            try:
                source_step = int(item.get("source_step"))
                target_step = int(item.get("target_step"))
            except (TypeError, ValueError):
                continue
            if (
                claim_id not in self.claims
                or relation not in {"SUPPORTS", "CONTRADICTS"}
                or source_step not in known_steps
                or target_step not in known_steps
            ):
                continue
            claim = self.claims[claim_id]
            if (
                self.policy in {"cognitive_v2", "cognitive_v3"}
                and relation == "CONTRADICTS"
                and self._is_environment_failure(source_step, node)
            ):
                continue
            if relation == "SUPPORTS":
                claim.evidence_status = (
                    "verified" if self._is_verified_test_source(source_step, node) else "supported"
                )
            else:
                claim.evidence_status = "contradicted"
            claim.latest_evidence_step = source_step
            if source_step not in claim.evidence_steps:
                claim.evidence_steps.append(source_step)
            self.edges.append(
                TypedEdge(
                    source_step=source_step,
                    target_step=target_step,
                    relation=relation,  # type: ignore[arg-type]
                    claim_id=claim_id,
                )
            )

    def _is_verified_test_source(self, source_step: int, current: StepNode) -> bool:
        source = current if source_step == current.step_id else self.nodes.get(source_step)
        passed = bool(source and source.is_test and source.test_status == "passed")
        if not passed or self.policy not in {"cognitive_v2", "cognitive_v3"}:
            return passed
        if self.policy == "cognitive_v3":
            return bool(
                self.obligations
                and self.obligations["target_resolution"].status == "satisfied"
            )
        # Passing baseline tests cannot verify a proposed code change that was
        # never successfully applied.  Require a prior successful mutation.
        return any(
            step.step_id < source_step
            and step.action_status == "succeeded"
            and self._is_mutating_action(step)
            for step in self.nodes.values()
        )

    def _is_environment_failure(self, source_step: int, current: StepNode) -> bool:
        source = current if source_step == current.step_id else self.nodes.get(source_step)
        return bool(source and _ENVIRONMENT_FAILURE_PATTERN.search(source.observation))

    @staticmethod
    def _set_commitment(claim: ClaimState, commitment: AgentCommitment, step_id: int) -> None:
        if claim.agent_commitment != commitment:
            claim.agent_commitment = commitment
            claim.latest_revision_step = step_id

    def _add_dependency_edges(self, node: StepNode) -> None:
        for parent in node.parents:
            self.edges.append(
                TypedEdge(
                    source_step=parent,
                    target_step=node.step_id,
                    relation="DEPENDS_ON",
                )
            )

    def _validate_parents(self, current_step: int, raw: Any) -> list[int]:
        if not isinstance(raw, list):
            return []
        result: list[int] = []
        for value in raw:
            try:
                step_id = int(value)
            except (TypeError, ValueError):
                continue
            if (
                step_id >= current_step
                or step_id not in self.nodes
                or self.nodes[step_id].validation == "invalid"
                or step_id in result
            ):
                continue
            result.append(step_id)
            if len(result) >= self.max_parents:
                break
        return result

    def _fallback_parents(self, current_step: int) -> list[int]:
        candidates = [step for step in self.nodes if step < current_step]
        return candidates[-1:] if candidates else []

    def _history_index(self) -> list[dict[str, Any]]:
        return [
            {
                "step_id": node.step_id,
                "summary": node.summary,
                "dependency_summary": node.dependency_summary,
                "valid": node.validation == "valid",
            }
            for node in self.nodes.values()
        ]

    def _parent_summaries(self, parent_ids: list[int]) -> list[dict[str, Any]]:
        return [
            {
                "step_id": step_id,
                "summary": self.nodes[step_id].summary,
                "dependency_summary": self.nodes[step_id].dependency_summary,
            }
            for step_id in parent_ids
        ]

    @staticmethod
    def _step_payload(node: StepNode) -> dict[str, Any]:
        return {
            "step_id": node.step_id,
            "thought": node.thought,
            "action": node.action,
            "observation": node.observation,
            "tool_name": node.tool_name,
            "is_test": node.is_test,
            "test_status": node.test_status,
            "action_status": node.action_status,
        }

    @staticmethod
    def _fallback_summary(node: StepNode) -> str:
        action = node.action.strip().replace("\n", " ")[:240]
        observation = node.observation.strip().replace("\n", " ")[:360]
        return f"Action: {action}; Result: {observation}".strip()

    @staticmethod
    def _infer_test_status(observation: str) -> str:
        if _TEST_FAILURE_PATTERN.search(observation):
            return "failed"
        if _TEST_SUCCESS_PATTERN.search(observation):
            return "passed"
        return "unknown"

    @staticmethod
    def _is_mutating_action(node: StepNode) -> bool:
        return bool(
            "file" in node.tool_name.lower() and _MUTATING_ACTION_PATTERN.search(node.action)
        )

    @classmethod
    def _infer_action_status(cls, node: StepNode) -> str:
        if _ACTION_FAILURE_PATTERN.search(node.observation):
            return "failed"
        if cls._is_mutating_action(node):
            return "succeeded"
        return "unknown"

    def dependency_closure(self, start_step: int | None = None) -> list[int]:
        if not self.nodes:
            return []
        start = max(self.nodes) if start_step is None else start_step
        if start not in self.nodes:
            return []
        selected: list[int] = []
        queue_: deque[int] = deque([start])
        while queue_ and len(selected) < self.ancestry_size:
            current = queue_.popleft()
            if current in selected:
                continue
            selected.append(current)
            queue_.extend(self.nodes[current].parents)
        return selected

    def select_context(self, current_step: int | None = None) -> ContextSelection:
        dependency = self.dependency_closure(current_step)
        reasons: dict[int, list[str]] = {}
        for step in dependency:
            reasons.setdefault(step, []).append("dependency_closure")
        epistemic: list[int] = []
        if self.policy in {"cognitive", "cognitive_v2", "cognitive_v3"}:

            def add(step: int | None, reason: str) -> None:
                if step is None or step not in self.nodes:
                    return
                if step not in epistemic:
                    epistemic.append(step)
                reasons.setdefault(step, []).append(reason)

            claims_by_recency = sorted(
                self.claims.values(),
                key=lambda item: max(
                    item.origin_step,
                    item.latest_evidence_step or -1,
                    item.latest_revision_step or -1,
                    *(item.motivated_action_steps or [-1]),
                ),
                reverse=True,
            )
            if self.policy in {"cognitive_v2", "cognitive_v3"}:
                # Preserve the newest failed tool result until a later successful
                # mutation supersedes it. This prevents "intended edit" from being
                # mistaken for "applied edit" after its Observation is compressed.
                latest_successful_edit = max(
                    (
                        step.step_id
                        for step in self.nodes.values()
                        if step.action_status == "succeeded" and self._is_mutating_action(step)
                    ),
                    default=-1,
                )
                failed_steps = sorted(
                    (
                        step.step_id
                        for step in self.nodes.values()
                        if step.action_status == "failed" and step.step_id > latest_successful_edit
                    ),
                    reverse=True,
                )
                if failed_steps:
                    add(failed_steps[0], "unresolved_failed_action")
                if dependency:
                    add(dependency[0], "current_step")
            for claim in claims_by_recency:
                if claim.agent_commitment == "active" and claim.evidence_status == "contradicted":
                    add(claim.origin_step, "active_contradicted_origin")
                    add(claim.latest_evidence_step, "active_contradicted_evidence")
                    for step in reversed(claim.motivated_action_steps):
                        add(step, "continued_motivation")
            for claim in claims_by_recency:
                if claim.agent_commitment == "active":
                    add(claim.origin_step, "active_claim_origin")
                    add(claim.latest_evidence_step, "active_claim_evidence")
            for claim in sorted(
                self.claims.values(),
                key=lambda item: item.latest_revision_step or -1,
                reverse=True,
            ):
                add(claim.latest_revision_step, "recent_revision")
            for constraint in self.constraints:
                if constraint["status"] == "unresolved":
                    add(constraint["origin_step"], "unresolved_constraint")
            if self.policy == "cognitive_v3":
                for obligation in self.obligations.values():
                    if obligation.status != "satisfied":
                        add(obligation.origin_step, f"verification_{obligation.status}")
                        add(obligation.latest_evidence_step, "verification_evidence")
        ordered = []
        for step in [*epistemic, *dependency, *sorted(self.nodes, reverse=True)]:
            if step not in ordered:
                ordered.append(step)
            if len(ordered) >= self.ancestry_size:
                break
        selection = ContextSelection(
            step_id=max(self.nodes) if self.nodes else -1,
            policy=self.policy,
            selected_step_ids=ordered,
            dependency_step_ids=dependency,
            epistemic_step_ids=epistemic,
            reasons=reasons,
            state_card=self.state_card()
            if self.policy in {"cognitive", "cognitive_v2", "cognitive_v3"}
            else "",
            degraded=any(self.nodes[step].validation == "degraded" for step in ordered),
        )
        selection.estimated_tokens = sum(
            approximate_tokens(self.render_step(self.nodes[step])) for step in ordered
        ) + approximate_tokens(selection.state_card)
        self.context_selections.append(selection)
        return selection

    def state_card(self) -> str:
        if self.policy not in {"cognitive", "cognitive_v2", "cognitive_v3"}:
            return ""
        lines = ["<COGNITIVE_STATE>"]
        if self.goals:
            goal_limit = 1 if self.policy in {"cognitive_v2", "cognitive_v3"} else 3
            lines.append("GOAL: " + " | ".join(self.goals[:goal_limit]))
        unresolved = [item["text"] for item in self.constraints if item["status"] == "unresolved"]
        if unresolved:
            constraint_limit = 4 if self.policy == "cognitive_v3" else (3 if self.policy == "cognitive_v2" else 5)
            lines.append("UNRESOLVED_CONSTRAINTS: " + " | ".join(unresolved[:constraint_limit]))
        if self.policy == "cognitive_v3":
            lines.append("<VERIFICATION_STATE>")
            for item in self.obligations.values():
                lines.append(
                    f"{item.kind}: {item.status} - {item.text}"
                    + (f" Evidence: {item.evidence}" if item.evidence else "")
                )
            lines.append(
                "FINISH_RULE: Do not finish while source_patch, target_resolution, "
                "edge_coverage, regression_check, or patch_hygiene is pending/violated."
            )
            lines.append("</VERIFICATION_STATE>")
        if self.policy in {"cognitive_v2", "cognitive_v3"}:
            latest_successful_edit = max(
                (
                    step.step_id
                    for step in self.nodes.values()
                    if step.action_status == "succeeded" and self._is_mutating_action(step)
                ),
                default=-1,
            )
            failed = sorted(
                (
                    step
                    for step in self.nodes.values()
                    if step.action_status == "failed" and step.step_id > latest_successful_edit
                ),
                key=lambda step: step.step_id,
                reverse=True,
            )
            if failed:
                lines.append(
                    f"UNRESOLVED_FAILED_ACTION step={failed[0].step_id}: {failed[0].action[:240]}"
                )
            ordered_claims = sorted(
                self.claims.values(),
                key=lambda claim: (
                    claim.agent_commitment == "active" and claim.evidence_status == "contradicted",
                    claim.latest_evidence_step or claim.origin_step,
                ),
                reverse=True,
            )[:8]
        else:
            ordered_claims = list(self.claims.values())
        for claim in ordered_claims:
            lines.append(
                f"CLAIM {claim.claim_id}: {claim.canonical_text} "
                f"[evidence={claim.evidence_status}; commitment={claim.agent_commitment}; "
                f"origin={claim.origin_step}; latest_evidence={claim.latest_evidence_step}]"
            )
        lines.append("</COGNITIVE_STATE>")
        return "\n".join(lines)

    def verification_guard_text(self) -> str | None:
        if self.policy != "cognitive_v3":
            return None
        active_conflicts = [
            claim
            for claim in self.claims.values()
            if claim.agent_commitment == "active" and claim.evidence_status == "contradicted"
        ]
        blockers = [
            item
            for item in self.obligations.values()
            if item.kind
            in {
                "source_patch",
                "target_reproduction",
                "target_resolution",
                "edge_coverage",
                "regression_check",
                "patch_hygiene",
            }
            and item.status != "satisfied"
        ]
        if not blockers and not active_conflicts:
            return None
        lines = [
            "Cognitive Weaver verification gate: the task is not ready to finish.",
            "Resolve these concrete obligations, then finish again:",
        ]
        lines.extend(f"- [{item.status}] {item.text}" for item in blockers)
        if active_conflicts:
            lines.append("- Revise or abandon active claims contradicted by evidence: " + ", ".join(c.claim_id for c in active_conflicts[:4]))
        lines.append(
            "Use the issue's exact behavior for a focused fail-to-pass check; inspect git diff "
            "and ensure the final patch changes source code rather than only tests."
        )
        return "\n".join(lines)

    @staticmethod
    def render_step(node: StepNode, full_observation: bool = True) -> str:
        observation = node.observation if full_observation else "[Observation omitted by Weaver]"
        return (
            f"[Step {node.step_id}]\nThought: {node.thought}\n"
            f"Action: {node.action}\nObservation: {observation}"
        )

    def _snapshot(self, step_id: int) -> None:
        self.snapshots.append(
            {
                "step_id": step_id,
                "policy": self.policy,
                "claims": [claim.to_dict() for claim in self.claims.values()],
                "goals": list(self.goals),
                "constraints": list(self.constraints),
                "verification_obligations": [
                    item.to_dict() for item in self.obligations.values()
                ],
                "latest_test_step": self.latest_test_step,
            }
        )

    def graph_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "cognitive-weaver-pilot-v2",
            "policy": self.policy,
            "max_parents": self.max_parents,
            "ancestry_size": self.ancestry_size,
            "nodes": [node.to_dict() for node in self.nodes.values()],
            "edges": [edge.to_dict() for edge in self.edges],
            "claims": [claim.to_dict() for claim in self.claims.values()],
            "goals": self.goals,
            "constraints": self.constraints,
            "verification_obligations": [
                item.to_dict() for item in self.obligations.values()
            ],
        }
