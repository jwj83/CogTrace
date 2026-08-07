# CogTrace project state

Updated: 2026-08-07

## Current research claim

The defensible project is not “a memory system that already improves SWE-bench.”
It is an auditable method and evaluation program for compiling long trajectories
into an evidence-grounded state graph, then using that graph for two linked tasks:

1. **context selection**: preserve decision-relevant raw evidence and compact state
   under a fixed context budget; and
2. **failure attribution/intervention**: identify unsupported belief persistence,
   repeated exploration, delayed action, and delayed finish.

The most concrete paper hypothesis is that explicit Claim–Evidence–Decision–Action
state can reduce **post-convergence inertia** without lowering resolve rate. The
Pilot-40 audit supplies motivating cases, not a population-level frequency claim.

## What is implemented and verified

- Grounded event/node/relation/snapshot/guard/credit schemas.
- Exact-span and content-hash provenance checks.
- Verified-evidence state transitions with abstention-safe behavior.
- Structural extraction triggers rather than an LLM call at every step.
- OpenAI-compatible extractor client and deterministic fail-open behavior.
- OpenHands observer/controller, rolling condenser, ContextWeaver, and Cognitive
  Weaver integration paths.
- Context profiles and state-budget ablations.
- Annotation window builder, local annotation UI, review tooling, repository split,
  replay/evaluation contracts, and three-condition pilot orchestration.
- On 2026-08-07, the checked-in code passed `python -m pytest -q`: **50 passed**.

The GitHub branch `agent/cognitive-weaver-backup` at commit `f0fc27d` contains the
post-server integration work and is the code source of truth.

## Durable experiment assets

The complete server migration is stored outside Git at:

```text
G:\CogTrace-backups\20260729-server\CogTrace-server-20260729-1130.tar.zst
```

- SHA-256: `AEF78EEEE935F18505E78AB8FDFAD1E3AA77EAF3C2057E7E64E241975B6E41D6`
- archive size: 146,997,252 bytes
- source data recorded by the manifest: 49 MiB repository, 1.7 GiB runs,
  34 MiB logs, and 128 KiB checkpoints
- recorded sidecars: 94 Step Graphs, 94 context selections, 94 state snapshots,
  94 support-call groups, and 56 patch files
- included: dirty server tree, Git bundle, `/srv/cure/runs`, logs, checkpoints,
  evaluator output, and forensic manifests
- excluded by design: credentials, runtime LLM configs, Docker images/cache,
  virtual environments, and the reproducible benchmark checkout

Those counts prove preservation, not run validity or treatment effectiveness. The
current Windows `artifacts` junction points to `G:\CogTraceData\artifacts` and is
only a partial working copy (for example, it currently exposes two complete Weaver
sidecar groups). Use the migration archive for a complete audit.

## What is partial

- `annotations/pilot40_windows.json` and model-assisted prelabels/review material
  exist, but the committed/local labels do not constitute 50 completed human-gold
  windows with independent review.
- The 94 preserved sidecar groups have not yet been consolidated into a published
  validity table with official task outcomes and condition assignments.
- ContextWeaver/Cognitive Weaver launchers and completion gates exist, but there is
  no validated paired table showing that either condition beats baseline.
- The qualitative post-convergence examples are useful case studies; formal
  prevalence and detector accuracy remain unmeasured.

## What is not yet established

- Grounded extraction precision >= 0.90 and hallucination <= 0.05 on human gold.
- Failure-prediction macro-AUPRC improvement >= 0.05 over the strongest baseline.
- A paired online gain of 3 resolve-rate points, or a 20% reduction in key failures
  with no more than 1 point of resolve-rate regression.
- The planned 240-trajectory corpus, 200 labels, confirmatory 80 Verified +
  80 Pro tasks with two rollouts, or any OPD/training result.

Therefore no paper, README, resume, or presentation should state that CogTrace has
already improved SWE-bench resolution.

## Immediate decision

Do not collect more trajectories first. Restore and inventory the preserved runs,
finish the human-gold extraction gate, and run the fixed 20-instance paired pilot.
Scale only if those checks pass. This sequence is detailed in
`RESEARCH_EXECUTION_PLAN.md`.
