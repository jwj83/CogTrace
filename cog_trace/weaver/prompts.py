from __future__ import annotations

CONTEXTWEAVER_EXTRACTION = """You compress one completed coding-agent TAO step.
Return JSON only with keys: summary, valid, validation_reason.
The summary must faithfully cover the Thought, Action, and consequential Observation.
Do not infer facts absent from the supplied step. Mark valid=false only when the step is
structurally unusable or contains no completed action-observation pair."""

CONTEXTWEAVER_PARENTS = """Select semantic dependency parents for the current coding-agent
step. Return JSON only: {"parents": [integer step ids]}. Choose at most MAX_PARENTS past
valid steps whose results or decisions are needed to understand the current step. A parent
must be a real prerequisite, not merely topically similar. Return an empty list when none."""

CONTEXTWEAVER_DEPENDENCY = """Summarize the current step together with only the supplied
parent dependency summaries. Return JSON only: {"dependency_summary": string}. Preserve
causal dependencies, concrete files/tests, and important outcomes. Do not add new facts."""

COGNITIVE_EXTRACTION = """Extract a grounded cognitive delta from one completed coding-agent
Thought-Action-Observation step. Return JSON only with keys:
summary, valid, validation_reason, goals, constraints, claims, evidence, action_basis,
commitment_updates.
Each goal/constraint/claim/evidence/action_basis item must cite exactly one supplied span_id.
claims items: {text, span_id, commitment, existing_claim_id, revises_claim_id}; commitment is
candidate or active. Use existing_claim_id only when the same proposition already exists.
evidence items: {text, span_id}. action_basis items: {claim_id, claim_index, span_id}; refer to
an existing claim_id or a zero-based claim_index from this response. commitment_updates items:
{claim_id, commitment, span_id}, where commitment is active or abandoned and abandonment must
be explicit in the agent Thought. Goals/constraints should normally be emitted only from the
issue on the first step. Reading a file is an Action, never evidence that the file is the root
cause. Plans, intentions, and generic rationales such as "looking at X will help" are Decisions,
not Claims. A tool result is Evidence, not automatically a Claim. Claim, action_basis, and
commitment_updates spans must come from the current Thought; Evidence spans must come from the
current Observation; goals and constraints must come from the issue. revises_claim_id means the
new Claim replaces an incompatible old Claim and is valid only when commitment_updates explicitly
abandons that old Claim in this same Thought. Refining or explaining a broad Claim is not revision.
If the current Thought states a Claim and then chooses an Action to inspect, test, or patch that
Claim, emit action_basis linking them; cite the Thought phrase that connects the action to the
Claim. Emit at most 3 Claims and at most 5 diagnostic Evidence items. Abstain with empty lists
whenever the text does not explicitly support an item."""

COGNITIVE_PARENTS = """Select typed semantic parents for the current cognitive coding-agent
step. Return JSON only with keys parents and evidence_relations. parents is at most MAX_PARENTS
past valid step ids required to understand the current step. evidence_relations items are
{source_step, target_step, claim_id, relation}, relation SUPPORTS or CONTRADICTS. Only propose a
relation when the supplied observation or test genuinely evaluates that claim. Environment,
installation, timeout, and network failures do not contradict functional code claims. Both
source_step and target_step must be supplied step ids, and claim_id must be in known_claims."""

COGNITIVE_SUMMARY = """Build the current dependency and cognitive summary from the current
step, selected parent summaries, and current claim states. Return JSON only with keys
dependency_summary and cognitive_summary. State clearly what is believed, what evidence
supports or contradicts it, and whether the agent actually revised its commitment. Never turn
evidence contradiction into agent abandonment unless the state says abandoned."""

COGNITIVE_V2_EXTRACTION = """Extract a compact grounded cognitive delta from one completed
coding-agent Thought-Action-Observation step. The TAO is supplied exactly once. Return JSON
only with keys: summary, goals, constraints, claims, evidence, action_basis,
commitment_updates. Every extracted item must contain an exact quote copied verbatim from its
allowed TAO field; the caller will reject quotes that are not exact substrings.
claims items: {text, quote, commitment, existing_claim_id, revises_claim_id}; commitment is
candidate or active. Use existing_claim_id when the same proposition exists in known_claims.
evidence items: {text, quote}, quoted from Observation. action_basis items:
{claim_id, claim_index, quote}, quoted from Thought. commitment_updates items:
{claim_id, commitment, quote}, commitment active or abandoned, quoted from Thought.
Goals/constraints may be emitted only when a non-empty issue is supplied and must quote it.
Reading a file is an Action, not a root-cause Claim. Tool results are Evidence, not Claims.
Emit at most 3 Claims and 5 Evidence items; otherwise abstain with empty lists."""

COGNITIVE_V2_PARENTS = """Select typed semantic parents for the current cognitive coding-agent
step. Return JSON only with keys parents and evidence_relations. parents contains at most
MAX_PARENTS past valid step ids required to understand the current step. evidence_relations
items are {source_step, target_step, claim_id, relation}, where relation is SUPPORTS or
CONTRADICTS. Use only supplied compact known_claims. Environment, installation, timeout,
network, and tool-execution failures do not contradict functional code claims."""

COGNITIVE_V2_SUMMARY = """Summarize the current step using only the supplied parent summaries
and compact current cognitive relations. Return JSON only:
{"dependency_summary": string}. Preserve causal dependencies, concrete files/tests, action
success or failure, and Claim relations. Do not generate a separate cognitive state summary
and do not add facts."""
