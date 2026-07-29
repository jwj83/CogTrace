# Revise What You Believe: CURE for Evidence-Grounded Claim Revision in Long-Horizon Coding Agents

## 1. Fixed research thesis

Long-horizon coding agents often continue acting on a hypothesis after executable evidence has already refuted it. CURE represents explicit coding claims with exact provenance, links them to verified test/diff/tool evidence, detects missed belief revision, and trains agents to recover at those failure states.

Expansion: **CURE = Claim Updating from Refuting Evidence**.

CogTrace remains the state-tracking substrate; CURE is the research method built around evidence-triggered claim revision.

## 2. Claims the paper must establish

1. **Truthfulness:** explicit claims and their provenance can be extracted with low hallucination and calibrated abstention.
2. **Phenomenon:** missed revision after verified contradiction occurs often enough in real coding-agent trajectories to matter.
3. **Predictive value:** revision state predicts ineffective patches and task failure better than raw history or free-form summaries under equal budgets.
4. **Intervention value:** presenting verified refutations or guarding stale-claim actions improves recovery without excessive false blocking.
5. **Training value:** failure-conditioned revision training improves task success and recovery more efficiently than random-state or full-trajectory training.
6. **Invocation efficiency:** a learned update policy retains critical revision opportunities with fewer extractor calls than fixed periodic updates.

## 3. Complete system

```text
OpenHands trajectory
  -> deterministic event recorder
  -> grounded claim extractor
  -> evidence relation verifier
  -> claim state machine
  -> revision-opportunity detector
  -> missed-revision detector
  -> context / guard intervention
  -> failure-state sampler
  -> teacher correction
  -> targeted SFT / DPO / strict OPD
```

### 3.1 Deterministic event layer

Normalize issue, thought, action, observation, test, diff, patch, and finish events. Record files, command, exit code, content hash, and ordering. Tests, diffs, and tool outputs are never optional.

### 3.2 Grounded claim layer

Extract Goal, Constraint, Claim, and Decision only when an exact source span exists. Every semantic node requires event ID, exact span, offsets, and content hash. Otherwise abstain.

### 3.3 Evidence verification

The extractor may propose `supports`, `contradicts`, `satisfies`, `violates`, or `justifies`. Program logic verifies provenance and evidence type before the relation can change state. Environment/setup failures must not refute functional claims.

### 3.4 Claim state machine

```text
candidate -> active -> refuted
                    -> accepted
refuted -> candidate only with new verified supporting evidence
```

### 3.5 Revision opportunity

A revision opportunity occurs when new verified evidence materially supports or contradicts an active/candidate claim, or when a constraint changes status. The system observes whether the next decisions revise, retain, or ignore the affected claim.

### 3.6 Core failure labels

- `missing_belief_revision`
- `continued_after_refutation`
- `unsupported_patch_after_refutation`
- `repeated_action_without_information_gain`
- `premature_finish_with_unresolved_constraint`

### 3.7 CURE Update tool

`CURE.update(event_range)` invokes a frozen grounded extractor and returns provenance-valid state deltas. Deterministic evidence recording remains automatic. The agent learns only when to request expensive semantic updating.

Use a hybrid policy: mandatory task-start/final checks and deterministic test/diff recording; learned optional semantic updates elsewhere.

### 3.8 Context and guard

Pack current goals, unresolved constraints, active claims, relevant refuted claims, verified evidence, and pending decisions under a controlled token budget. Guard stale-claim edits and premature finish, with bounded consecutive blocks.

### 3.9 Failure-conditioned training

At high-confidence missed-revision states, provide the teacher with the state snapshot, exact evidence, student decision, and necessary code context. Ask for claim revision, a new active claim, and the next 1-3 actions. Train in order: targeted SFT, DPO, strict on-policy distillation. APPO-style semantic branching is a later extension.

## 4. Data program

### 4.1 Development set

- Current 40 SWE-bench Verified trajectories.
- Existing Astropy cases remain development/regression only.
- Run the official evaluator and separate agent failure from harness/environment failure.
- Filter generated build artifacts and non-agent repository modifications.

### 4.2 Full research set

- 240 evaluated trajectories across at least 10 repositories.
- Balance successes and failures where possible.
- Repository-level train/validation/test split.
- Verified and Pro used for evaluation; no evaluation instance enters training.
- SWE-Gym/SWE-smith or repository-disjoint tasks used for training.

### 4.3 Gold annotations

- Pilot: 50 windows.
- Main: 200 windows from 40 trajectories.
- Second annotator reviews 40 windows.
- Annotate exact claim span, evidence relation, transition, action dependency, revision opportunity, missed revision, failure labels, and abstention.

## 5. Experiment matrix

### E1. Grounded extraction

Compare rules, free-form LLM extraction, and grounded+abstention extraction. Report claim precision/recall, provenance span F1, relation F1, transition macro-F1, abstention F1, and hallucination rate.

### E2. Phenomenon study

Measure the prevalence, timing, and downstream outcomes of revision opportunities and missed revisions. Control for repository, task difficulty, trajectory length, and model. Report odds ratios or mixed-effects/logistic models with trajectory-clustered confidence intervals.

### E3. Failure prediction

Equal-budget inputs: raw history, free summary, ReBel-style belief summary, action-trajectory features, and CURE revision state. Predict ineffective patch, continued-after-refutation, premature finish, and final failure within 5/10 actions. Report F1, AUPRC, lead time, calibration, and bootstrap CIs.

### E4. Update invocation

Compare never, every K events/tokens, fixed event triggers, free agent tool calls, learned gate, and hindsight oracle. Report critical-update recall, precision, state staleness, extractor calls/tokens/latency, and downstream performance.

### E5. Online intervention

Compare raw, summary, CURE context, and CURE context+guard. Report official resolve rate, revision recovery, critical failures, steps, total tokens, extractor overhead, guard precision, and false-block rate.

### E6. Training

Compare base, full-trajectory SFT, random-state teacher correction, outcome-only training, failure-conditioned SFT/DPO, and strict OPD. Report held-out Pro resolve rate, teacher-token efficiency, recovery rate, and short-coding regression.

### E7. Ablations

- no provenance requirement
- no abstention
- unverified relations may update state
- no explicit refuted state
- no learned invocation
- no context intervention
- no guard
- random versus revision-opportunity failure sampling

## 6. Closest-work positioning

- SALT merges shared/divergent action steps across rollout groups; CURE models within-trajectory claim-evidence revision.
- ReBel supervises environment-belief consistency; CURE grounds explicit coding hypotheses in exact spans and executable evidence.
- SWE-MeM learns memory compression; CURE learns when to update verifiable epistemic state.
- APPO selects high-impact token branch points; CURE selects semantically verified revision opportunities.

Fixed delta:

> Unlike ReBel, which supervises consistency between task-specific environment beliefs and subsequent observations, CURE grounds explicit coding hypotheses in exact trajectory spans and executable test/diff evidence, identifies when agents continue acting after verified refutation, and trains recovery specifically at these missed-revision states.

## 7. AAAI-27 sprint

Official deadlines: abstract July 21, 2026; paper July 28; supplementary material/code July 31.

### July 12-14: data integrity

- Finish and deduplicate the 40-trajectory pilot.
- Run official evaluators.
- Produce a manifest with valid, agent-failed, resolved, harness-failed, and contaminated labels.
- Select 50 annotation windows.

Deliverable: clean trajectory manifest, evaluator table, 50-window annotation package.

### July 14-16: truthfulness gate

- Finalize annotation guidelines.
- Annotate 50 windows.
- Run rules/free/grounded extractors with one frozen API model.
- Audit all unsupported claims and relation errors.

Gate A: grounded extraction must materially lower hallucination and achieve usable claim/relation precision. If not, stop online intervention and repair extraction.

### July 16-18: CURE-State and phenomenon

- Build claim/evidence timelines for all valid pilot trajectories.
- Detect revision opportunities and missed revisions.
- Manually audit every detected missed revision in the pilot.
- Produce prevalence and case-study figures.

Deliverable: RQ1/RQ2 tables and two end-to-end case studies.

### July 17-20: invocation and prediction

- Implement `CURE.update` and the hybrid trigger API.
- Build never/periodic/event/free-agent/learned-gate inputs.
- Train a lightweight gate or perform SFT/DPO on call/skip labels.
- Run equal-budget offline failure prediction and next-action replay.

Gate B: CURE state must outperform the strongest baseline on at least one core failure with no major overall degradation; learned invocation must not collapse to always/never call.

### July 20-21: abstract freeze

- Register the paper by July 21.
- Freeze title, thesis, three contributions, datasets, and main table structure.
- Do not claim training gains that have not been measured.

### July 20-24: online intervention

- Run a held-out online set under raw, summary, CURE context, and CURE context+guard.
- Use paired tasks and identical model/tool/budget settings.
- Continuously evaluate patches rather than waiting for all inference to finish.

Gate C: require either a credible resolve-rate gain or a substantial critical-failure reduction without meaningful resolve-rate loss.

### July 22-25: targeted correction

- Sample high-confidence revision failures.
- Generate teacher corrections without gold patches or hidden tests.
- Run targeted SFT or DPO if compute is available.
- Evaluate recovery offline first, then on a small held-out online set.

Strict OPD and APPO-style optimization are stretch goals, not prerequisites for the paper claim.

### July 24-27: writing and verification

- Complete method, related work, data, experiments, limitations, and ethics.
- Generate main tables and figures directly from frozen result files.
- Run leakage, statistical, and reproducibility audits.
- Prepare appendix with annotation guidelines, prompts, schemas, and failure cases.

### July 28-31: submission and artifact

- Submit full paper July 28.
- Freeze code and supplementary artifact by July 31.
- Preserve exact configs, model endpoints, instance manifests, seeds, and evaluator versions.

## 8. Daily operating rules

1. No new feature without a corresponding paper claim or ablation.
2. Never mix harness failures with agent failures.
3. Never call a generated patch “resolved” before official evaluation.
4. Preserve raw trajectories and immutable manifests.
5. Keep Extractor, Agent, and Teacher identities/configs explicit.
6. Write results into one frozen experiment registry daily.
7. Every evening update: completed instances, valid samples, failed infrastructure, annotation count, experiment table status, and next-day blockers.

## 9. AAAI minimum coherent paper

The minimum defensible paper contains:

1. a verified empirical finding that missed belief revision is a meaningful coding-agent failure mode;
2. a provenance-grounded representation and extractor with measured truthfulness;
3. a CURE intervention or training method that improves recovery or reduces those failures;
4. comparisons against raw history, summaries/memory, and belief/trajectory baselines;
5. official coding-task evaluation and honest compute/cost reporting.

Context management, learned invocation, Guard, SFT/DPO, OPD, and APPO are modules around this core. The paper must not become a list of unfinished modules.
