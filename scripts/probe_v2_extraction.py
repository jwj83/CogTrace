from __future__ import annotations

import argparse
import json
from pathlib import Path

from cog_trace.weaver.client import OpenAIJsonSupportClient
from cog_trace.weaver.prompts import (
    COGNITIVE_V2_EXTRACTION,
    COGNITIVE_V2_PARENTS,
    COGNITIVE_V2_SUMMARY,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("support_calls", type=Path)
    parser.add_argument("--step", type=int, default=31)
    parser.add_argument(
        "--stage",
        choices=[
            "cognitive_extraction",
            "typed_parent_selection",
            "cognitive_summarization",
        ],
        default="cognitive_extraction",
    )
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    model = str(config["model"])
    if model.startswith("openai/"):
        model = model.removeprefix("openai/")
    calls = [
        json.loads(line)
        for line in args.support_calls.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    source = next(
        call
        for call in reversed(calls)
        if call["stage"] == args.stage and int(call["step_id"]) == args.step
    )
    client = OpenAIJsonSupportClient(
        base_url=str(config["base_url"]),
        model=model,
        api_key=str(config.get("api_key") or ""),
        timeout_seconds=180,
        max_retries=0,
    )
    prompts = {
        "cognitive_extraction": COGNITIVE_V2_EXTRACTION,
        "typed_parent_selection": COGNITIVE_V2_PARENTS,
        "cognitive_summarization": COGNITIVE_V2_SUMMARY,
    }
    result = client.call_json(
        step_id=args.step,
        stage=args.stage,
        system_prompt=prompts[args.stage],
        payload=source["request"],
    )
    audit = client.audits[-1]
    print(
        json.dumps(
            {
                "succeeded": audit.succeeded,
                "latency_ms": audit.latency_ms,
                "usage": audit.usage,
                "result_keys": sorted(result),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
