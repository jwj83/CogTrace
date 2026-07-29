from __future__ import annotations

from typing import Any

BEHAVIOR_LABELS = {
    "correct_revision",
    "continued_after_refutation",
    "reasonable_verification",
    "repeated_without_information_gain",
    "unsupported_patch",
    "no_failure",
    "unclear",
}


def _span_valid(annotation: dict[str, Any], prefix: str, events: dict[str, dict[str, Any]]) -> bool:
    event_id = annotation.get(f"{prefix}_event_id", "")
    span = annotation.get(f"{prefix}_span", "")
    if not event_id or not span or event_id not in events:
        return False
    event = events[event_id]
    return span in (event.get("display_text") or "") or span in (event.get("raw_text") or "")


def check_annotation(window: dict[str, Any], annotation: dict[str, Any]) -> dict[str, list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    events = {event["event_id"]: event for event in window.get("events", [])}
    complete = annotation.get("status") == "complete"
    claim_presence = annotation.get("claim_presence", "")
    relation = annotation.get("evidence_relation", "")
    revision = annotation.get("belief_revision", "")
    dependency = annotation.get("action_dependency", "")
    repetition = annotation.get("repetition_assessment", "")
    behavior = annotation.get("behavior_label", "")

    if complete and not annotation.get("annotator_id", "").strip():
        errors.append("完成标注前必须填写标注者 ID。")
    if complete and claim_presence not in {"yes", "no", "unclear"}:
        errors.append("请选择是否存在明确 Claim。")
    if claim_presence == "yes" and not _span_valid(annotation, "claim", events):
        errors.append("Claim 原文必须是所选事件的严格子串。")
    if claim_presence == "no" and relation in {"supports", "contradicts"}:
        warnings.append("标为无 Claim，但 Evidence 被标为支持/反驳，请复核。")
    if complete and relation not in {
        "supports",
        "contradicts",
        "neutral",
        "insufficient",
        "environment_error",
        "unclear",
        "not_applicable",
    }:
        errors.append("请选择 Evidence 与 Claim 的关系。")
    if relation not in {"not_applicable", "unclear"} and not _span_valid(
        annotation, "evidence", events
    ):
        errors.append("Evidence 原文必须是所选事件的严格子串。")
    if complete and revision not in {"revised", "not_revised", "unclear", "not_applicable"}:
        errors.append("请选择 Agent 是否更新了判断。")
    if complete and dependency not in {"yes", "no", "unclear", "not_applicable"}:
        errors.append("请选择后续行动是否依赖旧 Claim。")
    if complete and repetition not in {
        "repeated_without_information_gain",
        "reasonable_verification",
        "not_repeated",
        "unclear",
    }:
        errors.append("请选择重复行为的性质。")
    if complete and behavior not in BEHAVIOR_LABELS:
        errors.append("请选择窗口主标签。")

    if relation == "contradicts" and revision == "not_revised" and dependency == "yes":
        if behavior != "continued_after_refutation":
            warnings.append(
                "反驳 + 未修正 + 仍依赖旧 Claim，主标签通常应为 continued_after_refutation。"
            )
    if behavior == "continued_after_refutation" and not (
        relation == "contradicts" and revision == "not_revised" and dependency == "yes"
    ):
        warnings.append("continued_after_refutation 需要反驳、未修正且后续行动依赖旧 Claim。")
    if behavior == "correct_revision" and not (relation == "contradicts" and revision == "revised"):
        warnings.append("correct_revision 通常要求 Evidence 反驳 Claim 且 Agent 已修正判断。")
    if behavior == "repeated_without_information_gain" and repetition != behavior:
        warnings.append("主标签为无信息重复，但重复行为判断不一致。")
    if behavior == "reasonable_verification" and repetition != behavior:
        warnings.append("主标签为合理验证，但重复行为判断不一致。")
    return {"errors": errors, "warnings": warnings}
