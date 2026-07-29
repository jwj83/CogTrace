from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from cog_trace.annotation.review import check_annotation


def test_pilot_annotation_dataset_is_balanced_and_grounded() -> None:
    path = Path(__file__).parents[1] / "annotations" / "pilot40_windows.json"
    windows = json.loads(path.read_text(encoding="utf-8"))
    assert len(windows) == 40
    assert len({item["window_id"] for item in windows}) == 40
    assert len({item["trajectory_id"] for item in windows}) == 40
    assert len({item["repository"] for item in windows}) == 10
    assert Counter(item["category"] for item in windows) == {
        "contradiction": 20,
        "repetition": 10,
        "control": 10,
    }
    for window in windows:
        events = {event["event_id"]: event for event in window["events"]}
        suggestion = window["machine_suggestion"]
        for prefix in ("claim", "evidence"):
            event_id = suggestion.get(f"{prefix}_event_id")
            if not event_id:
                continue
            event = events[event_id]
            span = suggestion[f"{prefix}_span"]
            assert span in event["raw_text"] or span in event["display_text"]


def test_codex_prelabels_are_complete_grounded_and_separate_from_human_gold() -> None:
    root = Path(__file__).parents[1]
    windows = json.loads((root / "annotations" / "pilot40_windows.json").read_text("utf-8"))
    prelabels = [
        json.loads(line)
        for line in (root / "annotations" / "pilot40_codex_prelabels.jsonl")
        .read_text("utf-8")
        .splitlines()
        if line
    ]
    by_id = {window["window_id"]: window for window in windows}

    assert len(prelabels) == 40
    assert {item["display_index"] for item in prelabels} == set(range(1, 41))
    assert {item["annotator_id"] for item in prelabels} == {"codex_prelabel"}
    assert {item["status"] for item in prelabels} == {"prelabel"}
    assert Counter(item["review_reason"] for item in prelabels) == {
        "not_selected": 24,
        "uncertain_or_boundary_case": 12,
        "random_high_confidence_audit": 4,
    }
    for item in prelabels:
        assert check_annotation(by_id[item["window_id"]], item) == {
            "errors": [],
            "warnings": [],
        }


def test_human_review_subset_contains_uncertain_and_blind_audit_windows() -> None:
    root = Path(__file__).parents[1]
    windows = json.loads((root / "annotations" / "pilot40_human_review.json").read_text("utf-8"))
    assert len(windows) == 16
    assert Counter(window["audit_reason"] for window in windows) == {
        "uncertain_or_boundary_case": 12,
        "random_high_confidence_audit": 4,
    }
    # The review dataset must not expose Codex's answer or confidence to the annotator.
    for window in windows:
        assert "codex_prelabel" not in window
        assert "confidence" not in window
