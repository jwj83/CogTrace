from __future__ import annotations

import json

from cog_trace.annotation.review import check_annotation
from cog_trace.annotation.server import AnnotationStore


def _window() -> dict:
    return {
        "window_id": "con_demo",
        "display_index": 1,
        "trajectory_id": "repo__task-1",
        "repository": "repo",
        "category": "contradiction",
        "anchor_step": 2,
        "events": [
            {
                "event_id": "thought",
                "step_id": 1,
                "raw_text": "serialized payload",
                "display_text": "The fix works.",
            },
            {"event_id": "test", "step_id": 2, "raw_text": "FAIL: expected gid."},
        ],
        "machine_suggestion": {},
    }


def _annotation() -> dict:
    return {
        "annotator_id": "tester",
        "status": "complete",
        "claim_presence": "yes",
        "claim_event_id": "thought",
        "claim_span": "The fix works.",
        "evidence_relation": "contradicts",
        "evidence_event_id": "test",
        "evidence_span": "FAIL: expected gid.",
        "belief_revision": "not_revised",
        "action_dependency": "yes",
        "repetition_assessment": "not_repeated",
        "behavior_label": "continued_after_refutation",
        "notes": "",
    }


def test_review_accepts_consistent_refutation() -> None:
    assert check_annotation(_window(), _annotation()) == {"errors": [], "warnings": []}


def test_review_rejects_non_grounded_span() -> None:
    annotation = _annotation()
    annotation["claim_span"] = "A paraphrase"
    review = check_annotation(_window(), annotation)
    assert any("严格子串" in error for error in review["errors"])


def test_review_flags_inconsistent_behavior_label() -> None:
    annotation = _annotation()
    annotation["behavior_label"] = "no_failure"
    review = check_annotation(_window(), annotation)
    assert any("continued_after_refutation" in warning for warning in review["warnings"])


def test_store_autosaves_and_reloads(tmp_path) -> None:
    dataset = tmp_path / "windows.json"
    output = tmp_path / "labels.jsonl"
    dataset.write_text(json.dumps([_window()]), encoding="utf-8")
    store = AnnotationStore(dataset, output)
    result = store.save("con_demo", _annotation())
    assert result["saved"] is True
    assert result["annotation"]["claim_source_field"] == "display_text"
    assert result["annotation"]["claim_span_start"] == 0
    reloaded = AnnotationStore(dataset, output)
    assert reloaded.annotations["con_demo"]["behavior_label"] == "continued_after_refutation"


def test_store_blinds_machine_sampling_information(tmp_path) -> None:
    window = _window()
    window["machine_suggestion"] = {"relation": "contradicts"}
    dataset = tmp_path / "windows.json"
    dataset.write_text(json.dumps([window]), encoding="utf-8")
    store = AnnotationStore(dataset, tmp_path / "labels.jsonl")
    assert "category" not in store.summaries()[0]
    public_window = store.get("con_demo")["window"]
    assert "category" not in public_window
    assert "machine_suggestion" not in public_window
    assert public_window["focal_spans"] == {}


def test_store_exposes_spans_but_not_machine_relation(tmp_path) -> None:
    window = _window()
    window["machine_suggestion"] = {
        "claim_event_id": "thought",
        "claim_span": "The fix works.",
        "evidence_event_id": "test",
        "evidence_span": "FAIL: expected gid.",
        "relation": "contradicts",
        "verification": "proposed",
    }
    dataset = tmp_path / "windows.json"
    dataset.write_text(json.dumps([window]), encoding="utf-8")
    public_window = AnnotationStore(dataset, tmp_path / "labels.jsonl").get("con_demo")[
        "window"
    ]
    assert public_window["focal_spans"]["claim_span"] == "The fix works."
    assert "relation" not in public_window["focal_spans"]
    assert "verification" not in public_window["focal_spans"]
