# CogTrace independent execution plan

Updated: 2026-08-07

This plan is designed so the project can be resumed on another Mac plus a Linux
Docker host without relying on the old chat history. Git stores code and durable
documentation; the checksummed server archive stores experiment state; secrets and
runtime model configs must be recreated locally.

## Resource boundary

### Mac workstation

The Mac can clone, edit, test, annotate, audit JSON/JSONL, prepare configs, and
analyze evaluator outputs. Install Python 3.11+, Git, and development dependencies.
Apple Silicon is fine for these tasks.

### Online experiment host

Full SWE-bench/OpenHands execution should use Ubuntu 22.04 with a working Docker
daemon. Recommended capacity is 16 CPU cores, 32 GB RAM, and 300 GB disk. A GPU is
optional when both agent and extractor are API-hosted; Docker/CPU/RAM/disk and API
rate limits are the main constraints.

The company API is usable only if its endpoint supports the model behavior required
by the OpenHands configuration (OpenAI-compatible requests, tool use, and a suitable
context limit). Verify this with a one-instance smoke run rather than assuming model
names or limits are interchangeable.

## Phase 0 — restore and prove reproducibility

1. Clone `https://github.com/jwj83/CogTrace.git` and check out
   `agent/cognitive-weaver-backup`.
2. Copy the backup archive to a fresh Linux host and verify its SHA-256.
3. Follow the sibling `RESTORE_SERVER.md`; extract below `/srv/cure`.
4. Run `scripts/autodl_bootstrap.sh` to recreate the pinned benchmark checkout and
   dependencies. Do not restore old Docker caches or virtual environments.
5. Create new secret/config files from `.env.example`, rotate the old key, then run:

```bash
cd /srv/cure/repo
python -m pytest -q
docker info
git status --short
```

Exit criterion: tests pass, Docker can run a task image, and the restored manifest
and artifact counts match the archive record.

## Phase 1 — turn the backup into an evidence inventory

For every requested instance and condition, create one consolidated row containing:

- instance ID, repository split, condition, model/config hash, and source commit;
- whether OpenHands produced a valid output row and patch;
- whether all required Weaver sidecars pass `collect_pilot_rows.py` gates;
- degraded-stage rate and missing/corrupt files;
- official SWE-bench evaluator result;
- steps, input/output tokens, wall time, support calls, and patch path.

Report requested, valid, evaluated, resolved, missing, and degraded counts separately.
Never use “94 sidecar groups” as shorthand for “94 successful runs.”

Exit criterion: a machine-readable inventory explains every preserved run and can
reproduce its aggregate counts from raw files.

## Phase 2 — pass the human-grounded extraction gate

1. Freeze the Claim/Decision/relation rules in `annotation_guidelines.md`.
2. Complete 50 gold windows: 25 positive Claim/Decision windows, 15 abstention
   controls, and 10 revision/evidence-relation windows.
3. Have a second annotator review 20 windows and adjudicate disagreements.
4. Evaluate rule, free-summary/extractor, and Span-ID + abstention variants.
5. Report precision/recall/F1, provenance exact match/span F1, relation macro-F1,
   abstention F1, hallucination rate, and agreement.

Exit criterion: grounded claim precision >= 0.90 and hallucination <= 0.05. If it
fails, repair extraction and annotation definitions before any larger online run.

## Phase 3 — fixed paired pilot

Use the frozen 20-instance selection in `configs/experiments/` and compare:

1. baseline OpenHands;
2. ordinary ContextWeaver; and
3. Cognitive Weaver with evidence-grounded state.

Hold the task set, model, temperature, rollout count, maximum iterations, and total
input cap fixed. Cognitive state consumes part of the cap; it is not extra context.
Use the completion gate in `CONTEXTWEAVER_PILOT.md`, official SWE-bench evaluation,
and paired per-instance analysis.

Primary measurements are official resolution, steps/tokens/wall time,
decision-to-action latency, verification-to-finish latency, post-convergence
redundant actions, intervention precision, and false-intervention rate. Include
paired differences and bootstrap 95% confidence intervals; treat this as a pilot,
not a definitive resolve-rate claim.

Exit criterion: artifacts and official evaluation are complete for all three
conditions, and the audit identifies whether the state representation changes the
target failure without hidden budget advantages.

## Phase 4 — confirmatory collection

Only after Phases 2–3 pass, execute the frozen protocol: repository-disjoint tasks,
the planned Verified/Pro sample, repeated rollouts, strongest ordinary-summary
baseline, and preregistered gates. Preserve and checksum batches as they finish.

Gate B: failure-prediction macro-AUPRC improves by >= 0.05.

Gate C: online resolution improves by >= 3 percentage points, or key failures fall
by >= 20% with <= 1 point resolve-rate regression.

## Phase 5 — learned policies only after evidence

OPD, learned invocation, and failure-conditioned distillation are follow-up work.
Start them only after the representation, predictor, and online gates pass. Until
then the paper should center evidence-grounded context compilation and auditable
post-convergence failure analysis.

## Git and machine handoff

Before switching computers:

```bash
git status
git add <intentional files>
git commit -m "Describe the completed unit of work"
git push
```

On the other computer:

```bash
git fetch --all --prune
git switch agent/cognitive-weaver-backup
git pull --ff-only
python -m pytest -q
```

Do not Git-sync raw runs, credentials, virtual environments, Docker state, or the
146 MB server archive. Move the archive separately, retain its checksum, and keep at
least two physical copies until the restored inventory is verified.
