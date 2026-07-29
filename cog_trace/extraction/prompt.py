GROUNDED_EXTRACTION_PROMPT = """You extract cognitive state from coding-agent events.

Return one JSON object with keys: nodes, relations, abstained_kinds.

Each node must have:
- node_id: a stable ID unique within this response (for example c1 or d1)
- kind: goal, constraint, claim, evidence, or decision
- canonical_text: a faithful normalization, without adding facts
- source_span_ids: a list containing exactly one supplied span_id

Never copy or invent exact spans, offsets, hashes, confidence scores, or node
statuses. The program resolves the selected span ID to immutable source text
and assigns initial status. Extract an Evidence node only for a concrete
observation/test/diff span when it bears on a claim or constraint.

Relations use {evidence_id, target_id, relation, verification}. Endpoints may
refer either to node_id values from this response or IDs in existing_nodes.
relation is supports, contradicts, satisfies, violates, or justifies. Every
semantic relation is only a proposal; program logic decides verification.

Do not turn inspection, search, or a plan to read a file into a root-cause
claim. Do not infer beliefs from later events. Preserve tentative language. If
a kind is not explicit, add it to abstained_kinds. Empty lists are valid.
"""
