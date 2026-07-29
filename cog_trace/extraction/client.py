from __future__ import annotations

import json
import os
import queue
import threading
import urllib.request
from dataclasses import dataclass

from cog_trace.core.schema import (
    EvidenceRelation,
    GroundedNode,
    NormalizedEvent,
    Provenance,
)
from cog_trace.extraction.base import ExtractionBatch
from cog_trace.extraction.prompt import GROUNDED_EXTRACTION_PROMPT
from cog_trace.extraction.spans import SourceSpan, segment_events

_DEFAULT_STATUSES = {
    "goal": "active",
    "constraint": "unresolved",
    "claim": "candidate",
    "evidence": "observed",
    "decision": "planned",
    "action": "executed",
}

@dataclass
class OpenAICompatibleGroundedExtractor:
    base_url: str
    model: str
    api_key: str = ""
    timeout_seconds: float = 120

    def extract(
        self,
        events: list[NormalizedEvent],
        existing_nodes: list[GroundedNode] | None = None,
    ) -> ExtractionBatch:
        existing_nodes = existing_nodes or []
        spans = segment_events(events)
        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": GROUNDED_EXTRACTION_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "events": [
                                {
                                    "event_id": event.event_id,
                                    "step_id": event.step_id,
                                    "type": event.type,
                                    "files": list(event.files),
                                    "command": event.command,
                                    "exit_code": event.exit_code,
                                }
                                for event in events
                            ],
                            "source_spans": [span.to_dict() for span in spans.values()],
                            "existing_nodes": [
                                {
                                    "node_id": node.node_id,
                                    "kind": node.kind,
                                    "canonical_text": node.canonical_text,
                                    "status": node.status,
                                }
                                for node in existing_nodes
                                if node.kind in {"goal", "constraint", "claim", "evidence"}
                            ],
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
        }
        request = urllib.request.Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
            method="POST",
        )
        # ``urlopen(timeout=...)`` only limits each individual socket operation.
        # A chunked endpoint can keep a response alive indefinitely by yielding
        # occasional partial chunks. Run the blocking read in a daemon thread and
        # enforce a wall-clock deadline around the complete request. A timed-out
        # reader is intentionally abandoned; daemon status ensures it cannot hold
        # the benchmark process open during finalization.
        completed: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

        def read_response() -> None:
            try:
                with urllib.request.urlopen(
                    request, timeout=self.timeout_seconds
                ) as response:
                    completed.put((True, response.read()))
            except BaseException as exc:
                completed.put((False, exc))

        reader = threading.Thread(
            target=read_response,
            name="cogtrace-extractor-http",
            daemon=True,
        )
        reader.start()
        reader.join(self.timeout_seconds)
        if reader.is_alive():
            raise TimeoutError(
                f"grounded extractor exceeded absolute timeout "
                f"({self.timeout_seconds}s)"
            )
        succeeded, value = completed.get_nowait()
        if not succeeded:
            assert isinstance(value, BaseException)
            raise value
        assert isinstance(value, bytes)
        body = json.loads(value.decode("utf-8"))
        content = body["choices"][0]["message"]["content"]
        return parse_extraction_response(
            content,
            {event.event_id: event for event in events},
            {node.node_id for node in existing_nodes},
            spans,
            {node.node_id: node.kind for node in existing_nodes},
        )


def parse_extraction_response(
    content: str,
    events: dict[str, NormalizedEvent],
    existing_node_ids: set[str] | None = None,
    spans: dict[str, SourceSpan] | None = None,
    existing_node_kinds: dict[str, str] | None = None,
) -> ExtractionBatch:
    data = json.loads(content)
    existing_node_ids = existing_node_ids or set()
    spans = spans or segment_events(list(events.values()))
    nodes: list[GroundedNode] = []
    node_ids: set[str] = set()
    validation_errors: list[str] = []
    for index, item in enumerate(data.get("nodes", [])):
        try:
            source_span_ids = item["source_span_ids"]
            if not isinstance(source_span_ids, list) or len(source_span_ids) != 1:
                raise ValueError("source_span_ids must select exactly one supplied span")
            span_id = str(source_span_ids[0])
            span = spans.get(span_id)
            if span is None:
                raise ValueError("referenced an unknown source span")
            event_id = span.event_id
            exact_span = span.text
            event = events.get(event_id)
            if event is None:
                raise ValueError("referenced an event outside its input batch")
            provenance = Provenance(
                event_id=event_id,
                exact_span=exact_span,
                span_start=span.start,
                span_end=span.end,
                content_hash=event.content_hash,
            )
            provenance.validate(event)
            kind = str(item["kind"]).lower()
            if kind not in _DEFAULT_STATUSES:
                raise ValueError(f"unsupported node kind: {kind}")
            node = GroundedNode(
                kind=kind,
                canonical_text=str(item["canonical_text"]),
                provenance=provenance,
                status=_DEFAULT_STATUSES[kind],
                confidence=1.0,
                node_id=str(item.get("node_id", "")),
                metadata={
                    **dict(item.get("metadata", {})),
                    "source_span_ids": [span_id],
                    "modality": item.get("modality"),
                },
            )
            if not node.node_id:
                node.node_id = f"candidate_{index}"
            if node.node_id in node_ids:
                raise ValueError("returned a duplicate node_id")
        except (KeyError, TypeError, ValueError) as exc:
            validation_errors.append(f"node[{index}] rejected: {exc}")
            continue
        node_ids.add(node.node_id)
        nodes.append(node)

    node_kind_by_id = dict(existing_node_kinds or {})
    node_kind_by_id.update({node.node_id: node.kind for node in nodes})

    relations = []
    for index, item in enumerate(data.get("relations", [])):
        try:
            valid_ids = node_ids | existing_node_ids
            if item["evidence_id"] not in valid_ids or item["target_id"] not in valid_ids:
                raise ValueError("must reference accepted new or existing nodes")
            if node_kind_by_id.get(item["evidence_id"]) != "evidence":
                raise ValueError("relation source must be an evidence node")
            relations.append(
                EvidenceRelation(
                    evidence_id=item["evidence_id"],
                    target_id=item["target_id"],
                    relation=item["relation"],
                    verification="proposed",
                    verifier_type="semantic",
                    step_id=max(events[event_id].step_id for event_id in events),
                    metadata={
                        **dict(item.get("metadata", {})),
                        "model_proposed_verification": item.get("verification", "proposed"),
                    },
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            validation_errors.append(f"relation[{index}] rejected: {exc}")
    return ExtractionBatch(
        nodes=nodes,
        relations=relations,
        abstained_kinds=list(data.get("abstained_kinds", [])),
        validation_errors=validation_errors,
        raw_response=content,
    )


def extractor_from_env() -> OpenAICompatibleGroundedExtractor | None:
    base_url = os.getenv("COGTRACE_EXTRACTOR_BASE_URL", "").strip()
    model = os.getenv("COGTRACE_EXTRACTOR_MODEL", "").strip()
    if not base_url or not model:
        return None
    return OpenAICompatibleGroundedExtractor(
        base_url=base_url,
        model=model,
        api_key=os.getenv("COGTRACE_EXTRACTOR_API_KEY", ""),
        timeout_seconds=float(os.getenv("COGTRACE_EXTRACTOR_TIMEOUT", "120")),
    )
