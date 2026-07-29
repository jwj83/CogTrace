from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cog_trace.weaver.assembler import PendingAction, StepAssembler
from cog_trace.weaver.manager import WeaverManager
from cog_trace.weaver.schema import StepNode, SupportCallAudit


@dataclass
class ScriptedClient:
    responses: list[dict[str, Any] | BaseException]
    audits: list[SupportCallAudit] = field(default_factory=list)
    stages: list[str] = field(default_factory=list)
    payloads: list[dict[str, Any]] = field(default_factory=list)

    def call_json(
        self,
        *,
        step_id: int,
        stage: str,
        system_prompt: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        del step_id, system_prompt
        self.stages.append(stage)
        self.payloads.append(payload)
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def tao(step_id: int, *, thought: str = "t", action: str = "a", observation: str = "o") -> StepNode:
    return StepNode(
        step_id=step_id,
        thought=thought,
        action=action,
        observation=observation,
        tool_name="terminal",
        tool_call_id=f"call-{step_id}",
        action_event_id=f"action-{step_id}",
        observation_event_id=f"observation-{step_id}",
    )


def test_contextweaver_builds_three_stage_dag_and_bounded_bfs() -> None:
    responses: list[dict[str, Any]] = []
    for step in range(7):
        responses.extend(
            [
                {"summary": f"summary-{step}", "valid": True},
                {"parents": [step - 1, step, 999] if step else []},
                {"dependency_summary": f"dependency-{step}"},
            ]
        )
    client = ScriptedClient(responses)
    manager = WeaverManager(policy="contextweaver", client=client, max_parents=3, ancestry_size=5)
    for step in range(7):
        manager.process_step(tao(step))

    assert len(client.stages) == 21
    assert all(parent < node.step_id for node in manager.nodes.values() for parent in node.parents)
    assert all(len(node.parents) <= 3 for node in manager.nodes.values())
    assert manager.dependency_closure(6) == [6, 5, 4, 3, 2]
    assert len(manager.select_context(6).selected_step_ids) == 5


def test_cognitive_contradiction_does_not_abandon_active_claim() -> None:
    client = ScriptedClient(
        [
            {
                "summary": "The agent attributes the bug to parser normalization.",
                "valid": True,
                "goals": [],
                "constraints": [],
                "claims": [
                    {
                        "text": "Parser normalization drops the suffix.",
                        "span_id": "step0:thought:s0",
                        "commitment": "active",
                    }
                ],
                "evidence": [],
                "action_basis": [{"claim_index": 0, "span_id": "step0:thought:s0"}],
                "commitment_updates": [],
            },
            {"parents": [], "evidence_relations": []},
            {
                "dependency_summary": "Investigate parser normalization.",
                "cognitive_summary": "Claim c0_0 is active.",
            },
            {
                "summary": "A direct execution preserves the suffix.",
                "valid": True,
                "goals": [],
                "constraints": [],
                "claims": [],
                "evidence": [
                    {
                        "text": "parse returns 5.2.dev",
                        "span_id": "step1:observation:s0",
                    }
                ],
                "action_basis": [],
                "commitment_updates": [],
            },
            {
                "parents": [0],
                "evidence_relations": [
                    {
                        "source_step": 1,
                        "target_step": 0,
                        "claim_id": "c0_0",
                        "relation": "CONTRADICTS",
                    }
                ],
            },
            {
                "dependency_summary": "The parser claim is contradicted.",
                "cognitive_summary": "Evidence is contradicted but commitment is active.",
            },
        ]
    )
    manager = WeaverManager(policy="cognitive", client=client, ancestry_size=5)
    manager.process_step(
        tao(
            0,
            thought="Parser normalization drops the suffix.",
            action="python -c 'inspect parser'",
            observation="parser implementation shown",
        )
    )
    manager.process_step(
        tao(
            1,
            thought="Let's test the parser directly.",
            action="python -c 'print(parse(\"5.2.dev\"))'",
            observation="5.2.dev",
        )
    )

    claim = manager.claims["c0_0"]
    assert claim.evidence_status == "contradicted"
    assert claim.agent_commitment == "active"
    assert any(edge.relation == "MOTIVATES" for edge in manager.edges)
    selection = manager.select_context(1)
    assert 0 in selection.epistemic_step_ids
    assert 1 in selection.epistemic_step_ids
    assert "evidence=contradicted; commitment=active" in selection.state_card


def test_explicit_abandonment_creates_revision() -> None:
    client = ScriptedClient(
        [
            {
                "summary": "claim",
                "valid": True,
                "goals": [],
                "constraints": [],
                "claims": [
                    {
                        "text": "A is the cause.",
                        "span_id": "step0:thought:s0",
                        "commitment": "active",
                    }
                ],
                "evidence": [],
                "action_basis": [],
                "commitment_updates": [],
            },
            {"parents": [], "evidence_relations": []},
            {"dependency_summary": "claim", "cognitive_summary": "active"},
            {
                "summary": "abandon claim",
                "valid": True,
                "goals": [],
                "constraints": [],
                "claims": [],
                "evidence": [],
                "action_basis": [],
                "commitment_updates": [
                    {
                        "claim_id": "c0_0",
                        "commitment": "abandoned",
                        "span_id": "step1:thought:s0",
                    }
                ],
            },
            {"parents": [0], "evidence_relations": []},
            {"dependency_summary": "revised", "cognitive_summary": "abandoned"},
        ]
    )
    manager = WeaverManager(policy="cognitive", client=client)
    manager.process_step(tao(0, thought="A is the cause."))
    manager.process_step(tao(1, thought="A is not the cause; abandon it."))

    assert manager.claims["c0_0"].agent_commitment == "abandoned"
    assert any(edge.relation == "REVISES" for edge in manager.edges)


def test_support_failure_marks_step_degraded_and_fails_open() -> None:
    client = ScriptedClient(
        [
            RuntimeError("endpoint unavailable"),
            {"parents": []},
            {"dependency_summary": "fallback"},
        ]
    )
    manager = WeaverManager(policy="contextweaver", client=client)
    node = manager.process_step(tao(0, action="pwd", observation="/workspace"))

    assert node.validation == "degraded"
    assert node.degraded_stages == ["node_extraction"]
    assert node.summary.startswith("Action: pwd")


def test_cognitive_v2_preserves_failed_edit_as_unresolved_context() -> None:
    client = ScriptedClient(
        [
            {
                "summary": "The intended source edit failed.",
                "valid": False,
                "goals": [],
                "constraints": [],
                "claims": [],
                "evidence": [],
                "action_basis": [],
                "commitment_updates": [],
            },
            {"parents": [], "evidence_relations": []},
            {"dependency_summary": "The edit did not apply.", "cognitive_summary": ""},
        ]
    )
    manager = WeaverManager(policy="cognitive_v2", client=client)
    node = manager.process_step(
        StepNode(
            step_id=0,
            thought="Apply the fix.",
            action='{"command":"str_replace","path":"query.py"}',
            observation=("[An error occurred during execution.] No replacement was performed."),
            tool_name="file_editor",
        )
    )

    assert node.validation == "valid"
    assert node.action_status == "failed"
    selection = manager.select_context(0)
    assert selection.selected_step_ids == [0]
    assert "unresolved_failed_action" in selection.reasons[0]
    assert "UNRESOLVED_FAILED_ACTION step=0" in selection.state_card


def test_cognitive_v2_passing_test_does_not_verify_unapplied_fix() -> None:
    client = ScriptedClient(
        [
            {
                "summary": "Proposed fix.",
                "valid": True,
                "goals": [],
                "constraints": [],
                "claims": [
                    {
                        "text": "Calling get_initial_alias fixes raw delete.",
                        "quote": "Calling get_initial_alias fixes raw delete.",
                        "commitment": "active",
                    }
                ],
                "evidence": [],
                "action_basis": [],
                "commitment_updates": [],
            },
            {"parents": [], "evidence_relations": []},
            {"dependency_summary": "Proposed fix.", "cognitive_summary": ""},
            {
                "summary": "Baseline tests pass.",
                "valid": True,
                "goals": [],
                "constraints": [],
                "claims": [],
                "evidence": [],
                "action_basis": [],
                "commitment_updates": [],
            },
            {
                "parents": [0],
                "evidence_relations": [
                    {
                        "source_step": 1,
                        "target_step": 0,
                        "claim_id": "c0_0",
                        "relation": "SUPPORTS",
                    }
                ],
            },
            {"dependency_summary": "Tests pass.", "cognitive_summary": ""},
        ]
    )
    manager = WeaverManager(
        policy="cognitive_v2",
        client=client,
        issue_text="Fix raw deletion without breaking other deletion paths.",
    )
    manager.process_step(tao(0, thought="Calling get_initial_alias fixes raw delete."))
    manager.process_step(
        tao(
            1,
            action="python tests/runtests.py queries",
            observation="Ran 42 tests\nOK\nProcess exited with code 0",
        )
    )

    assert manager.claims["c0_0"].evidence_status == "supported"
    first_extraction = client.payloads[0]
    second_extraction = client.payloads[3]
    assert "source_spans" not in first_extraction
    assert first_extraction["step"]["thought"] == ("Calling get_initial_alias fixes raw delete.")
    assert first_extraction["issue"].startswith("Fix raw deletion")
    assert second_extraction["issue"] == ""
    assert len(second_extraction["known_claims"]) == 1
    assert "evidence_steps" not in second_extraction["known_claims"][0]
    assert "claim_states" not in client.payloads[2]


def test_django_test_commands_are_recorded_as_test_evidence() -> None:
    client = ScriptedClient(
        [
            {"summary": "Django query tests pass.", "valid": True},
            {"parents": []},
            {"dependency_summary": "The focused Django tests pass."},
        ]
    )
    manager = WeaverManager(policy="contextweaver", client=client)
    node = manager.process_step(
        tao(
            0,
            action=("PYTHONPATH=/workspace/django django-admin test queries.test_qs_combinators"),
            observation="Ran 42 tests in 1.2s\nOK\nProcess exited with code 0",
        )
    )

    assert node.is_test is True
    assert node.test_status == "passed"


def test_cognitive_v3_tracks_verification_completeness() -> None:
    def support_triplet(summary: str) -> list[dict]:
        return [
            {
                "summary": summary,
                "goals": [],
                "constraints": [],
                "claims": [],
                "evidence": [],
                "action_basis": [],
                "commitment_updates": [],
            },
            {"parents": [], "evidence_relations": []},
            {"dependency_summary": summary},
        ]

    client = ScriptedClient(
        [
            *support_triplet("Focused reproduction fails."),
            *support_triplet("Applied source fix."),
            *support_triplet("Reverse edge case and regressions pass."),
        ]
    )
    manager = WeaverManager(
        policy="cognitive_v3",
        client=client,
        issue_text=(
            "Fix the reported behavior. Make the minimal source-code change needed. "
            "Do not edit tests unless the issue explicitly requires it."
        ),
    )
    manager.process_step(
        tao(
            0,
            action="python tests/runtests.py app.tests.test_exact_reproduction",
            observation="FAILED (failures=1)\nProcess exited with code 1",
        )
    )
    assert manager.obligations["target_reproduction"].status == "satisfied"
    assert manager.obligations["source_patch"].status == "pending"
    assert "Final diff contains" in (manager.verification_guard_text() or "")

    manager.process_step(
        StepNode(
            step_id=1,
            thought="Apply the source fix.",
            action='{"command":"str_replace","path":"/workspace/pkg/query.py"}',
            observation="The file was edited successfully.",
            tool_name="file_editor",
        )
    )
    manager.process_step(
        tao(
            2,
            thought="Run the reverse edge case and regression checks.",
            action="python tests/runtests.py app.tests.test_exact_reproduction app.tests.test_reverse_case",
            observation="Ran 8 tests\nOK\nProcess exited with code 0",
        )
    )

    assert all(item.status == "satisfied" for item in manager.obligations.values())
    assert manager.verification_guard_text() is None
    assert "<VERIFICATION_STATE>" in manager.state_card()
    assert manager.graph_dict()["verification_obligations"]


def test_python_module_django_test_command_is_detected() -> None:
    client = ScriptedClient(
        [
            {"summary": "Django test invocation fails to import its module.", "valid": True},
            {"parents": []},
            {"dependency_summary": "The attempted Django test did not run."},
        ]
    )
    manager = WeaverManager(policy="contextweaver", client=client)
    node = manager.process_step(
        tao(
            0,
            action="python -m django test queries.test_qs_combinators",
            observation="ModuleNotFoundError: No module named 'queries'\nFAILED (errors=1)",
        )
    )

    assert node.is_test is True
    assert node.test_status == "failed"


def test_test_name_containing_error_does_not_override_ok_summary() -> None:
    client = ScriptedClient(
        [
            {"summary": "All focused tests pass.", "valid": True},
            {"parents": []},
            {"dependency_summary": "The focused regression suite passes."},
        ]
    )
    manager = WeaverManager(policy="contextweaver", client=client)
    node = manager.process_step(
        tao(
            0,
            action="python tests/runtests.py queries.test_qs_combinators",
            observation=(
                "test_unsupported_ordering_raises_db_error ... ok\n"
                "Ran 26 tests in 0.020s\nOK (skipped=2)"
            ),
        )
    )

    assert node.is_test is True
    assert node.test_status == "passed"


def test_truncated_test_setup_output_is_unknown_not_passed() -> None:
    client = ScriptedClient(
        [
            {"summary": "The captured output ends during test setup.", "valid": True},
            {"parents": []},
            {"dependency_summary": "The final test outcome was not captured."},
        ]
    )
    manager = WeaverManager(policy="contextweaver", client=client)
    node = manager.process_step(
        tao(
            0,
            action="python tests/runtests.py queries.test_qs_combinators",
            observation="Applying admin.0001_initial... OK\nSystem check identified no issues.",
        )
    )

    assert node.is_test is True
    assert node.test_status == "unknown"


def test_step_assembler_pairs_once_by_tool_call_id() -> None:
    assembler = StepAssembler()
    assembler.add_action(
        PendingAction(
            thought="inspect the parser",
            action="sed -n '1,80p' parser.py",
            tool_name="terminal",
            tool_call_id="call-1",
            action_event_id="action-1",
        )
    )
    node = assembler.add_observation(
        tool_call_id="call-1",
        observation="source text",
        observation_event_id="observation-1",
    )

    assert node is not None
    assert node.step_id == 0
    assert node.action_event_id == "action-1"
    assert node.observation_event_id == "observation-1"
    assert (
        assembler.add_observation(
            tool_call_id="call-1",
            observation="duplicate",
            observation_event_id="observation-2",
        )
        is None
    )
