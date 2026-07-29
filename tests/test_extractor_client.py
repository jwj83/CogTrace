from __future__ import annotations

import json
import time

import pytest

from cog_trace.core.schema import NormalizedEvent
from cog_trace.extraction.client import (
    OpenAICompatibleGroundedExtractor,
    parse_extraction_response,
)
from cog_trace.extraction.spans import segment_events


def _event(text: str = "The parser may be wrong. Inspect parser.py.") -> NormalizedEvent:
    return NormalizedEvent(event_id="e1", step_id=1, type="thought", raw_text=text)


def test_span_selection_resolves_exact_provenance_deterministically() -> None:
    event = _event()
    spans = segment_events([event])
    response = json.dumps(
        {
            "nodes": [
                {
                    "node_id": "c1",
                    "kind": "claim",
                    "canonical_text": "The parser may be wrong.",
                    "source_span_ids": ["e1:s0"],
                    "confidence": 0.01,
                    "status": "accepted",
                }
            ],
            "relations": [],
            "abstained_kinds": [],
        }
    )
    batch = parse_extraction_response(response, {event.event_id: event}, spans=spans)
    node = batch.nodes[0]
    assert node.provenance.exact_span == "The parser may be wrong."
    assert node.provenance.span_start == 0
    assert node.status == "candidate"
    assert node.confidence == 1.0
    assert node.metadata["source_span_ids"] == ["e1:s0"]


def test_unknown_span_is_rejected_without_failing_batch() -> None:
    event = _event()
    response = json.dumps(
        {
            "nodes": [
                {
                    "node_id": "bad",
                    "kind": "claim",
                    "canonical_text": "invented",
                    "source_span_ids": ["e1:s999"],
                },
                {
                    "node_id": "good",
                    "kind": "decision",
                    "canonical_text": "Inspect parser.py.",
                    "source_span_ids": ["e1:s1"],
                },
            ]
        }
    )
    batch = parse_extraction_response(response, {event.event_id: event})
    assert [node.node_id for node in batch.nodes] == ["good"]
    assert "unknown source span" in batch.validation_errors[0]


def test_multiple_spans_require_atomic_node() -> None:
    event = _event()
    response = json.dumps(
        {
            "nodes": [
                {
                    "node_id": "c1",
                    "kind": "claim",
                    "canonical_text": "combined",
                    "source_span_ids": ["e1:s0", "e1:s1"],
                }
            ]
        }
    )
    batch = parse_extraction_response(response, {event.event_id: event})
    assert not batch.nodes
    assert "exactly one" in batch.validation_errors[0]


def test_relation_to_existing_claim_remains_proposed() -> None:
    event = NormalizedEvent(
        event_id="e2", step_id=2, type="test", raw_text="The parser preserves the suffix."
    )
    response = json.dumps(
        {
            "nodes": [
                {
                    "node_id": "ev2",
                    "kind": "evidence",
                    "canonical_text": event.raw_text,
                    "source_span_ids": ["e2:s0"],
                }
            ],
            "relations": [
                {
                    "evidence_id": "ev2",
                    "target_id": "prior_claim",
                    "relation": "contradicts",
                    "verification": "verified",
                }
            ],
        }
    )
    batch = parse_extraction_response(response, {event.event_id: event}, {"prior_claim"})
    assert batch.relations[0].verification == "proposed"


def test_relation_with_non_evidence_source_is_rejected() -> None:
    event = _event("The parser is wrong. Inspect parser.py.")
    response = json.dumps(
        {
            "nodes": [
                {
                    "node_id": "c1",
                    "kind": "claim",
                    "canonical_text": "The parser is wrong.",
                    "source_span_ids": ["e1:s0"],
                },
                {
                    "node_id": "d1",
                    "kind": "decision",
                    "canonical_text": "Inspect parser.py.",
                    "source_span_ids": ["e1:s1"],
                },
            ],
            "relations": [
                {
                    "evidence_id": "c1",
                    "target_id": "d1",
                    "relation": "justifies",
                }
            ],
        }
    )
    batch = parse_extraction_response(response, {event.event_id: event})
    assert batch.relations == []
    assert "relation source must be an evidence node" in batch.validation_errors[-1]


def test_inspection_sentence_can_be_selected_as_decision_not_root_claim() -> None:
    event = _event("Inspect parser.py.")
    response = json.dumps(
        {
            "nodes": [
                {
                    "node_id": "d1",
                    "kind": "decision",
                    "canonical_text": "Inspect parser.py.",
                    "source_span_ids": ["e1:s0"],
                }
            ],
            "abstained_kinds": ["claim"],
        }
    )
    batch = parse_extraction_response(response, {event.event_id: event})
    assert batch.nodes[0].kind == "decision"
    assert "claim" in batch.abstained_kinds


def test_missing_extractor_fails_open_for_semantic_guards() -> None:
    from cog_trace.runtime.manager import CogTraceManager

    manager = CogTraceManager()
    result = manager.process_event(
        NormalizedEvent(
            event_id="edit",
            step_id=1,
            type="action",
            raw_text="write parser.py",
            files=("parser.py",),
            command="write",
            tool_name="file_editor",
        )
    )
    assert result.guard_decision is None


def test_extractor_exception_fails_open() -> None:
    from cog_trace.runtime.manager import CogTraceManager

    class BrokenExtractor:
        def extract(self, events):
            raise TimeoutError("extractor unavailable")

    manager = CogTraceManager(extractor=BrokenExtractor())
    manager.extraction_policy.max_buffer_events = 1
    result = manager.process_event(
        NormalizedEvent(event_id="e1", step_id=1, type="thought", raw_text="claim")
    )
    assert result.extraction_requested is True
    assert result.nodes_added == []
    assert manager.extraction_audits[0]["error_type"] == "TimeoutError"


def test_extractor_timeout_is_absolute_for_stalled_chunked_read(monkeypatch) -> None:
    class StalledResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            time.sleep(0.25)
            return b"{}"

    monkeypatch.setattr(
        "cog_trace.extraction.client.urllib.request.urlopen",
        lambda *args, **kwargs: StalledResponse(),
    )
    extractor = OpenAICompatibleGroundedExtractor(
        base_url="https://example.invalid",
        model="test",
        timeout_seconds=0.02,
    )
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="absolute timeout"):
        extractor.extract([_event()])
    assert time.monotonic() - started < 0.15
