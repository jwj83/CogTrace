# CogTrace Adaptive State Tool: Literature Search and AAAI-27 Scope

Search date: 2026-07-12. Search window: 2022-2026.

Queries:

1. `LLM agents learn when to call tools memory retrieval adaptive tool use reinforcement learning`
2. `coding agents process reward credit assignment long horizon trajectory training SWE-bench`
3. `APPO LLM agent policy optimization agentic reinforcement learning`
4. `adaptive retrieval memory tool invocation LLM agent Self-RAG Toolformer reinforcement learning`

Search services used: arXiv, Semantic Scholar, OpenAlex, OpenReview, Crossref, and DBLP. Raw service output is retained in `tool_call_search.txt`, `coding_credit_search.txt`, `appo_search_utf8.txt`, and `adaptive_tool_search.txt`.

Search errors encountered:

- OpenAlex returned `504 Server Error: Gateway Timeout` for several semantic searches.
- OpenReview returned repeated `429 Too Many Requests` responses.
- The first Windows CLI run raised `UnicodeEncodeError: 'gbk' codec can't encode character`; it was rerun with UTF-8 enabled.

## High-relevance results

### Adaptive tool and memory invocation

| Paper | Year | Source | Why it matters |
|---|---:|---|---|
| [Toolformer: Language Models Can Teach Themselves to Use Tools](https://arxiv.org/abs/2302.04761) | 2023 | arXiv | Self-supervised learning of which API to call, when, arguments, and result integration. |
| [Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection](https://arxiv.org/abs/2310.11511) | 2023 | arXiv | Learns on-demand retrieval and reflection rather than always retrieving. |
| [Adaptive-RAG: Learning to Adapt Retrieval-Augmented LLMs through Question Complexity](https://arxiv.org/abs/2403.14403) | 2024 | arXiv | Uses a learned router to choose retrieval strategy based on complexity. |
| [Retrieval Models Aren't Tool-Savvy](https://arxiv.org/abs/2503.01763) | 2025 | arXiv | Shows that selecting/retrieving tools is itself a nontrivial capability. |
| [Distilling Feedback into Memory-as-a-Tool](https://arxiv.org/abs/2601.05960) | 2026 | arXiv | Treats memory as an explicit callable tool and distills feedback into its use. |
| [SWE-MeM: Learning Adaptive Memory Management for Long-Horizon Coding Agents](https://arxiv.org/abs/2606.28434) | 2026 | arXiv | Closest collision: agents decide when, what, and how to compress; trained with memory-aware GRPO. |

### Coding agents and training

| Paper | Year | Source | Why it matters |
|---|---:|---|---|
| [Training Software Engineering Agents and Verifiers with SWE-Gym](https://arxiv.org/abs/2412.21139) | 2024 | arXiv | Training environment, trajectories, verifiers, and open-weight SWE-agent gains. |
| [Agent Lightning: Train ANY AI Agents with Reinforcement Learning](https://arxiv.org/abs/2508.03680) | 2025 | arXiv | Decouples agent execution from training and decomposes trajectories into training transitions. |
| [SALT: Step-level Advantage Assignment for Long-horizon Agents via Trajectory Graph](https://arxiv.org/abs/2510.20022) | 2025 | arXiv | Closest graph-credit work: trajectory graph for finer-grained advantage assignment. |
| [Rewarding Beliefs, Not Actions](https://arxiv.org/abs/2605.20061) | 2026 | arXiv | Closest belief-credit work: structured belief states and belief-consistency supervision. |
| [Intrinsic Credit Assignment for Long Horizon Interaction](https://arxiv.org/abs/2602.12342) | 2026 | arXiv | Rewards changes in the agent's probability assigned to target solutions. |
| [APPO: Agentic Procedural Policy Optimization](https://arxiv.org/abs/2606.12384) | 2026 | arXiv | Selects fine-grained branch points and applies procedure-level advantage scaling. |

### Context management and distillation

| Paper | Year | Source | Why it matters |
|---|---:|---|---|
| [MemGPT: Towards LLMs as Operating Systems](https://arxiv.org/abs/2310.08560) | 2023 | arXiv | Explicit memory tiers and context movement as agent actions. |
| [Generalized Knowledge Distillation](https://arxiv.org/abs/2306.13649) | 2023 | arXiv | Teacher feedback on student-generated sequences; foundation for on-policy distillation. |
| [Context as a Tool: Context Management for Long-Horizon SWE-Agents](https://doi.org/10.18653/v1/2026.findings-acl.1032) | 2026 | ACL Findings | Direct context-management baseline for long-horizon coding agents. |
| [UTBoost: Rigorous Evaluation of Coding Agents on SWE-Bench](https://doi.org/10.18653/v1/2025.acl-long.189) | 2025 | ACL | Evaluation rigor and benchmark pitfalls. |

## APPO assessment

APPO asks two questions: where to branch a rollout and how to assign credit after branching. It ranks token positions using a Branching Score combining token entropy with policy-induced likelihood gain of later continuations, then applies procedure-level advantage scaling. It is useful to CogTrace as a training design reference, but it does not solve evidence-grounded state extraction or decide when to invoke a cognitive-state tool.

The useful adaptation is semantic rather than token-only branching: branch at candidate cognitive update points, compare `call CogTrace.update` against `skip`, and use downstream task outcome, failure avoidance, and invocation cost to estimate call advantage.

## Novelty boundary

The generic claim “let a coding agent learn when to use memory” is already occupied by SWE-MeM. CogTrace must instead claim:

1. evidence-grounded epistemic state rather than free-form history compression;
2. provenance-verified Claim/Evidence/Constraint transitions;
3. adaptive invocation based on expected cognitive information gain and failure risk;
4. failure-conditioned correction at belief-revision errors.

## Recommended fixed research question

> Can a coding agent learn when to invoke an evidence-grounded cognitive-state update tool, improving long-horizon task success and failure recovery under a fixed compute/token budget compared with raw history, free-form memory, fixed-period updates, and learned compression?

## Recommended system

`CogTrace.update(event_range)` is an expensive tool backed by a frozen grounded extractor. It returns only provenance-valid state deltas. The agent learns the invocation policy; it does not learn to fabricate state. A deterministic layer continues to record actions, tests, diffs, and hard safety events. Context packing automatically consumes the verified state.

Use a hybrid policy:

- mandatory update at task start and before final submission;
- mandatory deterministic recording after tests and diffs;
- learned optional semantic updates elsewhere;
- cost-aware objective for optional calls.

## Evaluation matrix

| Condition | Invocation policy | State representation |
|---|---|---|
| Never | no extractor calls | recent raw context |
| Periodic | every K events/tokens | grounded state |
| Event rule | current fixed triggers | grounded state |
| Free agent | model may call tool directly | grounded state |
| Learned gate | SFT/DPO or contextual-bandit gate | grounded state |
| Oracle | hindsight best call points | grounded state |

Primary metrics: official resolve rate, critical-update recall, state staleness, failure-event rate, extractor calls, extractor tokens, latency, and total agent tokens.

## Reading order

1. Toolformer and Self-RAG for learned invocation.
2. SWE-MeM for the closest coding-memory system and required differentiation.
3. ReBel and SALT for belief/graph credit assignment.
4. APPO for counterfactual branching and procedural credit.
5. SWE-Gym and Agent Lightning for execution-to-training infrastructure.
6. GKD for on-policy teacher supervision.
# GraSP-Focused Search Addendum (2026-07-15)

Query: `GraSP Graph-Structured Skill Compositions for LLM Agents`  
Window: 2024-2026. The search covered Semantic Scholar, OpenAlex, arXiv, OpenReview, Crossref, and DBLP. OpenAlex returned a 504 Gateway Timeout; repeated rate-limit waits were also reported by the search client.

## Semantic Scholar (2 papers)

| # | Title | Date | Venue | Citations |
|---|---|---:|---|---:|
| [1](https://www.semanticscholar.org/paper/928d9ff76efd60f7f028673d31a50feb51de04d7) | GraSP: Graph-Structured Skill Compositions for LLM Agents | 2026 | arXiv.org | 11 |
| [2](https://www.semanticscholar.org/paper/9a02e4f605c7f926acea6f809e2c0ec77f64474c) | SIGMA: Skill-Incidence Graphs for Compositional Multi-Agent Design | 2026 | Preprint | 0 |

## OpenAlex (0 papers)

No results because the API returned `504 Server Error: Gateway Timeout` for this query.

## arXiv (5 papers)

| # | Title | Date | Venue | Citations |
|---|---|---:|---|---:|
| [1](https://arxiv.org/abs/2604.17870) | GraSP: Graph-Structured Skill Compositions for LLM Agents | 2026-04 | arXiv | 0 |
| [2](https://arxiv.org/abs/2605.27955) | Skill-as-Pseudocode: Refactoring Skill Libraries to Pseudocode for LLM Agents | 2026-05 | arXiv | 0 |
| [3](https://arxiv.org/abs/2604.08224) | Externalization in LLM Agents: A Unified Review of Memory, Skills, Protocols and Harness Engineering | 2026-04 | arXiv | 0 |
| [4](https://arxiv.org/abs/2405.15019) | Agentic Skill Discovery | 2024-05 | arXiv | 0 |
| [5](https://arxiv.org/abs/2604.10674) | Skill-SD: Skill-Conditioned Self-Distillation for Multi-turn LLM Agents | 2026-04 | arXiv | 0 |

## OpenReview (0 papers)

No matching result in the selected window.

## Crossref (5 papers)

| # | Title | Date | Venue | Citations |
|---|---|---:|---|---:|
| [1](https://doi.org/10.3390/axioms15060415) | Graph-Structured Persistent Memory for Efficient LLM-Based Computer Use Agents | 2026 | Axioms | 0 |
| [2](https://doi.org/10.20944/preprints202604.1148.v1) | Functional Stability and Adaptive Control in LLM-Based Computer Use Agents via Graph-Structured Persistent Memory | 2026 | Preprints | 0 |
| [3](https://doi.org/10.2139/ssrn.6655539) | Structured Reasoning in LLM Optimization Agents: Scaffolding, Not Regularization | 2026 | SSRN | 0 |
| [4](https://doi.org/10.36227/techrxiv.174857733.39555292/v1) | Data2Dialogue: Structured Enterprise Knowledge Grounding in LLM Agents for Personalized Wellness Sales | 2026 | TechRxiv | 0 |
| [5](https://doi.org/10.2139/ssrn.6438922) | Beyond Prescribed Intelligence: Toward Self-Directed Skill Acquisition in LLM-Based Cybersecurity Agents | 2026 | SSRN | 0 |

## DBLP (1 paper)

| # | Title | Date | Venue | Citations |
|---|---|---:|---|---:|
| [1](https://doi.org/10.48550/arXiv.2604.17870) | GraSP: Graph-Structured Skill Compositions for LLM Agents | 2026 | CoRR | 0 |

## Model Knowledge (0 additional papers)

No additional exact-match paper was added; relevant remembered work was already present in the API results or outside this focused query.

## Search Summary

### Overview

The exact-title search returned 13 records across six services, but most are duplicates of GraSP or broad graph/skill-agent neighbors. GraSP is the only record needed to answer the method question directly.

### Trends

The result set is heavily concentrated in 2026 and reflects a shift from flat skill retrieval toward structured skill orchestration, executable graphs, persistent state, and selective skill use. The evidence base is still predominantly preprint-level.

### Key themes

1. Executable skill graphs: GraSP compiles retrieved skills into a typed DAG.
2. Skill representation: Skill-as-Pseudocode and Agentic Skill Discovery structure reusable procedural knowledge.
3. Agent externalization: review and persistent-memory papers organize memory, skills, and harness state outside the model.
4. Skill learning: Skill-SD and related work use self-distillation or discovery to improve multi-turn agents.

### Keywords frequency

| Keyword | Count |
|---|---:|
| agent | 13 |
| skill | 7 |
| structured/graph | 6 |
| memory | 3 |
| learning/distillation | 3 |

### Most cited by accepted paper

No clearly venue-accepted paper with a nonzero citation count appeared in the exact-query results. GraSP is an arXiv preprint and Semantic Scholar reports 11 citations.

### Most cited by first author

| Rank | Author | Papers in set | Total citations |
|---:|---|---:|---:|
| 1 | Tianle Xia | 1 unique paper | 11 |
| 2 | Kun Zeng | 1 | 0 |
| 3 | Xinze Li | 1 | 0 |
| 4 | Chenyu Zhou | 1 | 0 |
| 5 | Xufeng Zhao | 1 | 0 |

### Recommendations for reading

1. [Agentic Skill Discovery](https://arxiv.org/abs/2405.15019): earlier skill-discovery background.
2. [GraSP](https://arxiv.org/abs/2604.17870): the directly relevant executable-graph method.
3. [Externalization in LLM Agents](https://arxiv.org/abs/2604.08224): broader framing of memory, skills, protocols, and harness engineering.
