# ContextWeaver vs Cognitive Weaver Pilot

This pilot compares the same OpenHands agent under three context policies on a
pre-registered 20-instance SWE-bench Verified challenge set:

1. `baseline`: reuse the existing shadow trajectories with no injected state;
2. `contextweaver`: TAO StepNodes, dependency parents, and a dependency DAG;
3. `cognitive`: the same StepNodes and support-call budget plus grounded
   Claim/Evidence/Action-Basis fields and typed cognitive edges.

All online conditions use DeepSeek V4 Flash, temperature 0, a 524,288-token
model limit, at most 500 agent iterations, at most three parents, and at most
five full TAO nodes in a context view. Cognitive Weaver does not block tools in
this pilot. The optional ACP CLI bundle is omitted from Pilot Agent images
because the default OpenHands agent does not use it; terminal, file editor,
finish, and all benchmark dependencies are unchanged.

## Cognitive state

Claims keep two independent axes:

- evidence: `unknown | supported | contradicted | verified`;
- agent commitment: `candidate | active | abandoned`.

A contradiction changes evidence status only. It does not imply that the agent
has abandoned the claim. The typed overlay contains `DEPENDS_ON`, `SUPPORTS`,
`CONTRADICTS`, `MOTIVATES`, and `REVISES` edges.

## Run

Run the two-condition smoke test first:

```bash
cd /srv/cure/repo
bash scripts/start_contextweaver_smoke.sh django__django-11490
```

After its artifacts and patch have been audited, launch the fixed 20-instance
pilot:

```bash
bash scripts/start_contextweaver_pilot.sh
```

The original 460-instance queue remains paused while the pilot is active.

## Artifacts and completion gate

Every successful Weaver instance must have an error-free `output.jsonl` row
with a `git_patch` field and all of:

- `step_graph.json`;
- `support_calls.jsonl`;
- `context_selections.jsonl`;
- `state_snapshots.jsonl`;
- `token_latency.json`;
- `summary.json`.

It is retried once in a separate attempt directory if any artifact is missing,
any StepNode is degraded, or raw support-call failures exceed 5%. Evaluation
uses consolidated rows that pass this gate.

The launcher first uses the localhost reverse-proxy registry cache when the
SSH tunnel is healthy; otherwise it falls back to `docker.1ms.run` for Docker
Hub and `ghcr.nju.edu.cn` for GHCR. After both policies finish a batch, task
images are pulled and tagged with their canonical Docker Hub name for the
official evaluator. Delaying this pull prevents it from competing with online
agents for network bandwidth.
Cleanup runs only after baseline, ContextWeaver, and Cognitive Weaver have all
been evaluated for a batch, no container references the image, and its age is
at least one hour. Trajectory directories are never deleted by cleanup.
