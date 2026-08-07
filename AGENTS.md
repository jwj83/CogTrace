# CogTrace working agreement

## Project thesis

CogTrace studies long-horizon coding agents through an evidence-grounded cognitive
state graph. The same state has two primary consumers:

1. a context compiler that selects raw evidence and compact state under a fixed
   model-input budget; and
2. an evaluation/attribution layer that detects when diagnosis, action, or
   verification becomes stale or unnecessarily repeated.

The current paper-sized problem is **post-convergence inertia**: after an agent has
enough evidence for a decision or for finishing, it may continue exploring or
re-verifying. OPD, credit assignment, and learned policies are downstream work and
must not displace the evidence and online-effect gates.

## Read before changing research logic

- `docs/PROJECT_STATE.md` is the current source of truth.
- `docs/RESEARCH_EXECUTION_PLAN.md` is the restart and experiment order.
- `docs/experiment_protocol.md` contains the frozen large-scale protocol.
- `docs/annotation_guidelines.md` defines human evidence labels.
- `docs/CONTEXTWEAVER_PILOT.md` defines the three-condition pilot.
- `docs/pilot40_post_convergence_audit.md` records qualitative motivation only;
  it is not a prevalence estimate.

Older CURE/CogTrace plans are historical design records when they disagree with
`PROJECT_STATE.md`.

## Evidence rules

- Never turn a planned run, artifact count, model-assisted prelabel, or anecdotal
  case into a measured result.
- Claims and relations must point to exact trajectory spans and content hashes.
- Missing semantic extraction must fail open; it must not block agent tools.
- Compare raw, ordinary-summary, ContextWeaver, and Cognitive Weaver conditions
  under the same model, task set, rollout count, and total input cap.
- Keep repository splits disjoint and report missing/invalid runs explicitly.
- Do not start OPD/training until all gates in `README.md` pass.
- Never commit API keys, `.env`, runtime LLM configs, benchmark checkouts, or raw
  server artifacts.

## Local verification

```bash
python -m pip install -e '.[dev,eval]'
python -m pytest -q
python -m ruff check cog_trace scripts tests
```

Online SWE-bench runs additionally require Linux, a working Docker daemon, the
pinned benchmark checkout created by `scripts/autodl_bootstrap.sh`, and local
OpenAI-compatible agent/extractor configuration.

## Artifact discipline

Write new runs below an ignored data/artifact root and retain the exact config,
selected instance IDs, source commit, output rows, official evaluator output, and
CogTrace sidecars. Archive and checksum each completed batch before releasing a
rented host. Do not mix legacy V1 artifacts with grounded CogTrace-B results.
