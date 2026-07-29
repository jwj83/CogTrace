from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--instance", required=True)
    args = parser.parse_args()

    candidates = list(args.root.rglob(f"cogtrace_online/{args.instance}"))
    if len(candidates) != 1:
        raise SystemExit(f"expected one artifact directory, found {len(candidates)}")
    artifact = candidates[0]
    summary = json.loads((artifact / "summary.json").read_text(encoding="utf-8"))
    graph = json.loads((artifact / "step_graph.json").read_text(encoding="utf-8"))
    if summary.get("context_policy") != "cognitive_v2" or not summary.get("complete"):
        raise SystemExit("incomplete cognitive_v2 summary")
    step_count = int(summary.get("step_count") or 0)
    if step_count < 1 or len(graph.get("nodes", [])) != step_count:
        raise SystemExit("step graph is incomplete")

    audits = [
        json.loads(line)
        for line in (artifact / "support_calls.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    successes: dict[tuple[int, str], dict] = {}
    request_chars: dict[str, int] = {}
    prompt_tokens: dict[str, int] = {}
    for audit in audits:
        stage = str(audit["stage"])
        if audit.get("succeeded"):
            successes[(int(audit["step_id"]), stage)] = audit
        request_chars[stage] = request_chars.get(stage, 0) + len(
            json.dumps(audit.get("request") or {}, ensure_ascii=False)
        )
        usage = audit.get("usage") or {}
        prompt_tokens[stage] = prompt_tokens.get(stage, 0) + int(
            usage.get("prompt_tokens") or 0
        )

    expected_stages = {
        "cognitive_extraction",
        "typed_parent_selection",
        "cognitive_summarization",
    }
    missing = [
        (step, stage)
        for step in range(step_count)
        for stage in expected_stages
        if (step, stage) not in successes
    ]
    if len(missing) / (step_count * 3) > 0.05:
        raise SystemExit(f"too many degraded support stages: {len(missing)}")

    nonempty_issue_calls = 0
    for (_, stage), audit in successes.items():
        request = audit.get("request") or {}
        if stage == "cognitive_extraction":
            if "source_spans" in request:
                raise SystemExit("v2 extraction duplicated TAO as source_spans")
            if len(request.get("known_claims") or []) > 8:
                raise SystemExit("v2 extraction exceeded compact Claim limit")
            nonempty_issue_calls += bool(request.get("issue"))
        elif stage == "typed_parent_selection":
            if len(request.get("known_claims") or []) > 8:
                raise SystemExit("v2 parent selection exceeded compact Claim limit")
        elif stage == "cognitive_summarization":
            if "claim_states" in request or "cognitive_summary" in request:
                raise SystemExit("v2 summarization still carries redundant cognitive state")
    if nonempty_issue_calls > 1:
        raise SystemExit("issue was repeated after the first extraction")

    print(
        json.dumps(
            {
                "artifact": str(artifact),
                "step_count": step_count,
                "missing_support_stages": len(missing),
                "request_chars": request_chars,
                "prompt_tokens": prompt_tokens,
                "nonempty_issue_calls": nonempty_issue_calls,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
