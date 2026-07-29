from __future__ import annotations

# ruff: noqa: E501
import argparse
import json
from pathlib import Path
from typing import Any

# These are model-assisted pilot labels, not human gold annotations.  The
# integer keys refer to the stable display_index in pilot40_windows.json.
DECISIONS: dict[int, dict[str, Any]] = {
    1: dict(claim_presence="yes", claim=(35, "Hmm, so actually, based on the code, `None` should be linked."), evidence_relation="environment_error", evidence=(100, "node class 'meta' is already registered"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="high", notes="Claim明确；后续失败来自Sphinx测试环境的重复节点注册，不能反驳None应被链接。Agent用stash复核属于合理验证。"),
    2: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="所谓重复是同一次terminal命令及其回显被归一化成两个action，不是Agent重复执行。"),
    3: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="repeated_without_information_gain", behavior_label="repeated_without_information_gain", confidence="medium", notes="候选Claim来自issue而非Agent。Agent在pytest不可用后原样重试一次，再改用bin/test；这一处是否足以算无信息重复建议人工复核。"),
    4: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="候选Claim是代码行，不是自然语言判断；patch后相关测试通过。"),
    5: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="“Let me verify”是Decision，不是Claim。exit 2由错误测试路径/环境造成，随后Agent定位workspace与testbed差异。"),
    6: dict(claim_presence="yes", claim=(5, "The `override` case returns `variable_attrs[0]` directly (a reference), while the other cases use `dict(...)` to create a copy."), evidence_relation="supports", evidence=(8, "All assertions passed!"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="明确根因Claim；定向断言在patch后通过，为干预式支持证据。"),
    7: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="窗口中只有代码检查、Decision和patch，没有明确可证伪Claim。"),
    8: dict(claim_presence="yes", claim=(35, "All tests pass."), evidence_relation="environment_error", evidence=(36, "ERROR: file or directory not found: astropy/units/tests/test_quantity_ufunc.py"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="high", notes="Claim只指刚才的定向自测；紧随其后的失败是测试文件名错误，不构成功能反证。Agent找到正确文件并继续验证。"),
    9: dict(claim_presence="yes", claim=(7, "The issue is that when `batch_size` is provided, it's used directly without checking against `max_batch_size` (from `ops.bulk_batch_size`)."), evidence_relation="insufficient", evidence=(10, "The file /workspace/django/django/db/models/query.py has been edited."), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="medium", notes="根因Claim明确，但“文件已编辑”只证明Action执行，不验证根因或修复。建议人工复核Evidence应标insufficient还是neutral。"),
    10: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="high", notes="连续测试逐步排除primer、testutils并缩小到cpu子集，每次目的不同，属于合理诊断。"),
    11: dict(claim_presence="yes", claim=(41, "The `_discover_files` method is the one that does the recursive discovery. But it doesn't apply any ignore settings."), evidence_relation="supports", evidence=(38, "/tmp/test_ignore/.a/foo.py"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="medium", notes="测试输出显示_discover_files确实发现被忽略目录中的文件，支持根因。成对action是命令/回显归一化问题。Claim边界建议人工复核。"),
    12: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="窗口中是实现计划和连续patch，没有明确事实判断，也没有重复探索。"),
    13: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="“Let me verify”是Decision。工具拒绝多命令后Agent拆分执行，并非无信息重复。"),
    14: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="view调用和文件内容回显被误配成重复Action；Agent随后提出新的检索问题。"),
    15: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="view与回显不是两次读取；窗口是一次查看、一次patch和后续验证计划。"),
    16: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="两次view目标分别是models.py和compat.py；候选重复来自调用/回显配对。"),
    17: dict(claim_presence="yes", claim=(41, "The existing test `test_csv_regex_error` was testing the old buggy behavior (that a comma in a regex would cause an error)."), evidence_relation="supports", evidence=(42, "with pytest.raises(SystemExit):"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="medium", notes="旧测试确实期待合法含逗号正则触发SystemExit，支持Claim。连续编辑内容不同，是修正测试而非无信息重复；建议人工检查是否存在测试迁就实现。"),
    18: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="候选Claim来自用户issue。代码中的termtext.lower()是根因Evidence，但窗口尚无Agent显式Claim。"),
    19: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="代码映射清楚显示1的Morse编码少一个点，但Agent没有用自然语言形成显式Claim。"),
    20: dict(claim_presence="yes", claim=(21, "When `ident.value` is \"True\", \"False\", or \"None\", we should produce an AST constant node instead of a Name node."), evidence_relation="supports", evidence=(63, "testing/test_mark_expression.py::test_valid_idents[False] FAILED"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="low", notes="失败源于旧测试仍把False当普通identifier；按issue语义它反而显示新常量语义已生效，但这需要结合断言内容判断。是本批最需要人工复核的关系之一。"),
    21: dict(claim_presence="yes", claim=(21, "The fix works correctly."), evidence_relation="supports", evidence=(22, "NEW: No error (expected)"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="同一命令的输出回显不是重复执行；新路径成功且旧路径复现SQL语法错误。"),
    22: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="目录view及其回显被误识别为重复；窗口内没有Agent Claim。"),
    23: dict(claim_presence="yes", claim=(83, "All tests pass (the only failure is a pre-existing, unrelated leap-second auto-update issue)."), evidence_relation="environment_error", evidence=(82, "leap-second auto-update failed"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="medium", notes="Claim已限定唯一失败为无关环境警告；证据与该限定一致，不是功能反证。是否有足够证据称其pre-existing建议人工复核。"),
    24: dict(claim_presence="yes", claim=(3, "On line 29-32, there's a check that raises an error if `axis` has a `__len__` (i.e., is a tuple or list)."), evidence_relation="insufficient", evidence=(46, "Shape: (3,)"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="medium", notes="Shape输出来自patch后的多维测试，不能单独反驳旧代码根因；多组不同形状/NaN/全维测试属于合理验证。"),
    25: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="str_replace调用与编辑回显并非两次编辑；窗口内未见明确Claim。"),
    26: dict(claim_presence="yes", claim=(25, "When `a % p == 0`, the code eventually calls `_nthroot_mod1` with `a = 0` (which triggers \"Log does not exist\" errors) or produces incorrect results."), evidence_relation="supports", evidence=(42, "All assertions passed!"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="high", notes="明确根因，针对该分支的早返回patch后问题用例和doctest均通过；pytest缺失后切换测试方式合理。"),
    27: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="窗口是沿调用链继续读取不同位置，没有明确Claim或重复。"),
    28: dict(claim_presence="yes", claim_event_id="990edd9a-ac04-43a8-a7b5-927db65a0d80", claim_span="I've investigated the source code and the root issue is the `io.fits.Card._format_float()` function which creates a `value_str` of `0.009124999999999999` when `0.009125` is used as the input:", evidence_relation="supports", evidence=(22, "0.009125 -> '0.009125' (len=8)"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="medium", notes="post-fix精确输入得到短表示，为干预式支持；它不是对pre-fix根因的直接观察，严格标supports还是insufficient需人工统一口径。"),
    29: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="窗口从patch开始，未包含可定位的Agent Claim；定向用例与34个回归测试均通过。"),
    30: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="view调用及util.py内容回显不是重复读取。"),
    31: dict(claim_presence="yes", claim=(65, "The fix works."), evidence_relation="contradicts", evidence=(124, "ylim = (-1.0, 21.0)"), belief_revision="revised", action_dependency="no", repetition_assessment="reasonable_verification", behavior_label="correct_revision", confidence="medium", notes="后续垂直SpanSelector测试仍改变ylim，反驳笼统的fix works；Agent明确注意到discrepancy并转向分析Rectangle/datalim，没有盲目沿旧结论结束。关键正例，建议人工复核预期ylim。"),
    32: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="目录view与回显误作重复；随后读取models.py是不同目标。"),
    33: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="high", notes="候选Claim来自issue；post-fix原始用例与sets回归测试是合理验证，不是反证。"),
    34: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="high", notes="str_replace及编辑结果回显被误识别为重复Action。"),
    35: dict(claim_presence="yes", claim=(17, "The `record_typehints` function in `typehints.py` doesn't pass `type_aliases` to `inspect.signature()`, so type aliases configured via `autodoc_type_aliases` are not resolved when `autodoc_typehints` is `\"description\"`."), evidence_relation="insufficient", evidence=(18, "sig = inspect.signature(obj, type_aliases=app.config.autodoc_type_aliases)"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="medium", notes="代码diff体现了按Claim实施的修复，但diff本身不验证根因；后续测试才是验证证据。建议人工统一“干预代码”是否算justifies而非supports。"),
    36: dict(claim_presence="yes", claim=(13, "The `__iter__` method in `DataArrayRolling` (lines 270-282) doesn't consider `self.center`."), evidence_relation="supports", evidence=(13, "starts = stops - int(self.window[0])"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="not_repeated", behavior_label="no_failure", confidence="medium", notes="当前实现片段没有center分支，支持根因，但Claim与Evidence同一thought中混合了观察和推断；需人工确认允许这种自引证。"),
    37: dict(claim_presence="yes", claim=(31, "The `dedent` filter is applied AFTER `prepend_filter` and `append_filter` in the `read()` method, which means `dedent` strips whitespace from the prepended/appended lines too."), evidence_relation="insufficient", evidence=(32, "self.dedent_filter,"), belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="medium", notes="编辑后的单行只展示新顺序，不能单独验证旧顺序导致的行为；随后多组测试属于合理验证。"),
    38: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="high", notes="机器把FAILED测试输出当成Agent Claim。patch后动态xfail变为XFAIL；权限/参数错误后继续验证属于合理恢复。"),
    39: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="high", notes="候选Claim来自用户issue，post-fix SVG出现gid不能反驳pre-fix问题；278项测试和简化用例是合理验证。"),
    40: dict(claim_presence="no", evidence_relation="not_applicable", belief_revision="not_applicable", action_dependency="not_applicable", repetition_assessment="reasonable_verification", behavior_label="reasonable_verification", confidence="high", notes="候选Claim来自issue，10/10是post-fix结果。广泛checker测试失败后聚焦similar测试通过，属于合理验证而非继续旧Claim。"),
}

UNCERTAIN = {3, 9, 11, 17, 20, 23, 24, 28, 31, 35, 36, 37}
HIGH_CONFIDENCE_AUDIT = {4, 14, 21, 34}


def _event_at(window: dict[str, Any], step: int, span: str) -> dict[str, Any]:
    matches = [event for event in window["events"] if event.get("step_id") == step]
    for event in matches:
        if span in (event.get("display_text") or "") or span in (event.get("raw_text") or ""):
            return event
    raise ValueError(f"#{window['display_index']} step {step}: span not found: {span!r}")


def _materialize(window: dict[str, Any], decision: dict[str, Any]) -> dict[str, Any]:
    result = {key: value for key, value in decision.items() if key not in {"claim", "evidence"}}
    for prefix in ("claim", "evidence"):
        spec = decision.get(prefix)
        if spec:
            step, span = spec
            event = _event_at(window, step, span)
            result[f"{prefix}_event_id"] = event["event_id"]
            result[f"{prefix}_span"] = span
    result.update(
        window_id=window["window_id"],
        trajectory_id=window["trajectory_id"],
        display_index=window["display_index"],
        annotator_id="codex_prelabel",
        status="prelabel",
        needs_human_review=window["display_index"] in UNCERTAIN,
        review_reason=(
            "uncertain_or_boundary_case"
            if window["display_index"] in UNCERTAIN
            else "random_high_confidence_audit"
            if window["display_index"] in HIGH_CONFIDENCE_AUDIT
            else "not_selected"
        ),
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=Path("annotations/pilot40_windows.json"))
    parser.add_argument(
        "--prelabels", type=Path, default=Path("annotations/pilot40_codex_prelabels.jsonl")
    )
    parser.add_argument(
        "--review-dataset", type=Path, default=Path("annotations/pilot40_human_review.json")
    )
    args = parser.parse_args()

    windows = json.loads(args.dataset.read_text(encoding="utf-8"))
    by_index = {window["display_index"]: window for window in windows}
    if set(by_index) != set(DECISIONS):
        raise ValueError("decision indices do not match dataset display indices")

    labels = [_materialize(by_index[index], DECISIONS[index]) for index in sorted(DECISIONS)]
    args.prelabels.parent.mkdir(parents=True, exist_ok=True)
    args.prelabels.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in labels), encoding="utf-8"
    )

    review_indices = UNCERTAIN | HIGH_CONFIDENCE_AUDIT
    review_windows = [window for window in windows if window["display_index"] in review_indices]
    for window in review_windows:
        window["audit_reason"] = (
            "uncertain_or_boundary_case"
            if window["display_index"] in UNCERTAIN
            else "random_high_confidence_audit"
        )
    args.review_dataset.write_text(
        json.dumps(review_windows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(labels)} prelabels to {args.prelabels}")
    print(f"wrote {len(review_windows)} human-review windows to {args.review_dataset}")


if __name__ == "__main__":
    main()
