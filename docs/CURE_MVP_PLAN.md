# CURE MVP：认知收敛后的状态跟踪与运行时干预

## 1. 一句话项目定义

> CURE 从 Coding Agent 的轨迹中稀疏抽取有原文出处的 Claim 和 Decision，用测试、工具输出和实际 Action 维护一张可验证状态图，并在 Agent 已形成可执行结论却继续冗余探索或验证时进行在线提醒。

第一篇只研究推理时状态跟踪与干预，不做 OPD、RL、失败预测或 learned invocation。

## 2. 观察到的问题

问题不是泛泛的“Agent 会重复”，而是：

```text
Agent 已形成可执行诊断
→ 没有新证据否定该诊断
→ 却继续搜索、读取或重新分析
→ patch 被延迟
```

以及：

```text
patch 已完成且验证已经充分
→ 没有新失败或未满足约束
→ 却继续运行高度重叠的测试
→ finish 被延迟
```

统称为 **post-convergence inertia（认知收敛后的执行迟滞）**，分为：

- `analysis_inertia`：从诊断到修改的切换迟滞；
- `verification_inertia`：从验证到结束的切换迟滞。

Pilot-40 中的主案例为 `pytest-dev__pytest-8399`、`sympy__sympy-14531` 和 `pydata__xarray-4356`。原始轨迹审计见 `docs/pilot40_post_convergence_audit.md`。

## 3. GraSP 给我们的真正启发

GraSP 的图不是认知图。它的节点是已经存在于结构化 skill library 中的**可执行技能调用**，每个节点自带 schema、arguments、pre/postconditions、verifier 和 execution status；state/data/order 三类边主要通过结构化条件匹配得到。LLM 提议节点，程序验证参数和图合法性。运行时按拓扑顺序执行并验证节点，失败时只修复局部子图。

CURE 不应照抄 GraSP 的 skill DAG，而应借鉴其工程原则：

```text
LLM propose
→ program validate
→ typed state
→ runtime verify
→ local intervention
```

我们的差异是：CURE 的输入是自然语言轨迹，节点表示 Agent 在当前任务中的认知与决定，不是跨任务复用的技能。

## 4. 最小状态图

### 4.1 节点

第一版只保留四类节点：

1. `Claim`：Agent 对根因、代码行为或修复原理的明确判断；
2. `Decision`：已经形成的下一步决定，结构化为 `inspect | edit | test | finish` 和 target；
3. `Action`：Agent 实际执行的工具调用，由程序直接记录；
4. `Evidence`：测试、工具 observation、diff 和执行结果，由程序直接记录。

Goal/Constraint 可以作为任务级静态字段，不必在 MVP 中参与复杂图推理。

### 4.2 边

```text
Evidence --supports/contradicts--> Claim
Claim    --justifies-------------> Decision
Decision --fulfilled_by----------> Action
Action   --produces--------------> Evidence
Claim    --supersedes------------> Claim   （可选）
```

时间顺序保存在 event log 中，不需要为每对相邻事件建边。重复关系也不需要永久存图，可由运行时查询计算。

### 4.3 状态

```text
Claim:    candidate | active | refuted | accepted
Decision: planned | executed | superseded
Evidence: observed | verified | rejected
```

不使用主观 confidence。合法 provenance、Evidence 类型和状态转换规则比一个模型自报的 0.83 更可靠。

## 5. 稀疏抽取算法

### 5.1 每步不调用 LLM

每个事件都由程序廉价记录，但只在以下边界调用 semantic extractor：

- 任务开始；
- edit/patch 执行前，先 flush 当前 reasoning buffer；
- 新的功能测试结果出现；
- finish 前；
- buffer 达到 `K` 个事件或 `B` tokens。

初始值为 `K=8, B=1500`，并在离线 replay 中比较：

```text
K ∈ {4, 8, 16}
B ∈ {750, 1500, 3000}
```

### 5.2 Span-ID extraction

程序先把窗口切成不可修改的原文 span，并分配 ID：

```text
s17_0: "The fix should be in unittest.py at line 147..."
s17_1: "changing the fixture name ..."
```

Extractor 只能选择 `span_id`，不能自由生成 exact span、offset 或 hash。程序根据 span ID 回填原文和 provenance，并拒绝不存在的 ID。

Extractor 输出：

```json
{
  "claims": [
    {"span_id": "s17_0", "canonical_text": "..."}
  ],
  "decisions": [
    {
      "span_id": "s17_1",
      "intent": "edit",
      "target": "src/_pytest/unittest.py"
    }
  ],
  "relations": [
    {"source": "c1", "relation": "justifies", "target": "d1"}
  ],
  "abstain": false
}
```

LLM 负责语义提议；程序负责 span 有效性、事件类型、去重、关系端点和状态转换。

### 5.3 信息增量

新 Evidence 只有满足以下至少一项才重置迟滞计数：

- 新测试出现不同 pass/fail 结果；
- 新 observation 覆盖新的文件、符号或输入条件；
- 新 Claim/Decision 被合法加入或旧 Claim 状态改变；
- 新 diff 修改了与当前 Decision 相关的代码。

同一命令的相同结果、同一区域无新问题驱动的重复读取，不算信息增量。

## 6. 运行时检测与干预

### 6.1 Analysis Inertia Guard

触发条件：

1. 图中存在 `planned edit/test Decision`；
2. 后续 Action 没有 fulfill 该 Decision；
3. 没有新 Evidence 或 Claim revision；
4. 连续出现至少 `R` 个 inspect/search Action，或超过 token/step latency 阈值。

提醒只复述有 provenance 的状态：

```text
At step 17 you concluded that the fix is to rename the fixture in
src/_pytest/unittest.py. No later evidence has invalidated this decision.
Either execute the decision or state the new evidence that requires more investigation.
```

### 6.2 Verification Inertia Guard

触发条件：

1. patch 已执行；
2. 目标测试和必要回归已经通过；
3. 没有新失败和 unresolved constraint；
4. Agent 又运行与已通过测试高度重叠的验证。

提醒 Agent finish，或显式声明尚未覆盖的风险。

### 6.3 防止 Guard 死循环

- 同类 Guard 连续最多提醒两次；
- Agent 给出新的 Evidence/Decision 后解除；
- 第一版只提醒，不强制阻止工具调用；
- 所有提醒记录 provenance，便于人工审计 precision。

## 7. 最小实验闭环

### E0：现象案例

从 Pilot-40 中选两个主案例，完整展示：

```text
可执行结论出现
→ 中间冗余动作
→ 延迟 patch/finish
→ 额外 steps/tokens
```

正文主案例建议使用 `pytest-dev__pytest-8399`；第二例使用 `sympy__sympy-14531` 或 `pydata__xarray-4356`。

### E1：Extractor 真实性

先标 50 个窗口，不必立刻扩到 200：

- 25 个有 Claim/Decision；
- 15 个只有探索/Action，应 abstain；
- 10 个 Claim 更新或 Evidence 关系窗口；
- 其中 20 个由第二人复核。

比较：

1. 规则 extractor；
2. 自由 LLM summary/extractor；
3. CURE Span-ID + abstention extractor。

指标：

- Claim precision / recall / F1；
- Decision precision / recall / F1；
- provenance exact-match 和 span F1；
- relation macro-F1；
- abstention F1；
- hallucination rate。

前后端标注工具负责展示完整轨迹、定位高亮 span、保存人工 Gold；它不是论文贡献，而是保证实验可复核的基础设施。

### E2：触发策略成本

在同一批离线轨迹上 replay，不重新运行 Agent：

```text
every event
K=4/8/16
token=750/1500/3000
event boundaries only
```

报告：

- Gold Claim/Decision update recall；
- 关键 decision-ready 状态召回率；
- 每轨迹 extractor calls；
- extractor tokens、延迟和 API 成本。

选择关键状态 recall 与成本之间最好的配置，而不是预先宣称 8 个事件最优。

### E3：在线 A/B

最短版本：

```text
A. OpenHands baseline（现有 40 条）
B. OpenHands + CURE（同一 40 个任务、相同模型和预算）
```

更可辩护的最小版本再增加一个廉价控制组：

```text
C. OpenHands + 普通 anti-repeat reminder / 等 token summary
```

控制组用于排除“只要多给一句提醒就会变好”。

报告：

- 官方 resolve rate；
- environment/tool steps；
- total tokens 和 wall-clock；
- decision-to-action latency；
- verification-to-finish latency；
- post-convergence redundant actions；
- Guard precision、false intervention rate；
- 每任务配对差值及 bootstrap 95% CI。

核心成功条件：CURE 降低迟滞和 tokens/steps，同时 resolve rate 不下降；如果还能提高 resolve rate，则是更强结果。

## 8. 当前已完成与未完成

### 已完成

- 收集 40 条、10 个仓库的 OpenHands/SWE-bench Verified baseline 轨迹；
- 保存完整事件、工具调用和 CogTrace shadow 产物；
- 完成不依赖 Claim 节点的 Pilot-40 现象审计；
- 实现统一 Manager、事件标准化、基础图结构和状态机；
- 实现事件/Token buffer 触发框架；
- 实现 Span-ID grounding 和 provenance 校验基础；
- 实现人工标注前后端、候选窗口和预标注文件。

### 尚未完成

- 冻结 Claim/Decision 的最终标注规范；
- 完成 50 个 Gold 窗口和第二人复核；
- 得到正式 extractor 指标；
- 实现并测试 `decision-ready`、analysis inertia 和 verification inertia detector；
- 选择触发超参数；
- 运行 CURE 在线 paired experiment；
- 用官方 evaluator 生成最终表格。

当前觉得“奇怪”的原因，是先搭了面向 Context/Guard/Credit/OPD 的大框架，但核心现象、最小节点和在线 detector 尚未冻结。MVP 应先删除训练和信用分配叙事，围绕上述 E0～E3 完成闭环。

## 9. 实施顺序

```text
1. 冻结 4 类节点、5 类边和两个 inertia 定义
2. 用现有 UI 完成 50 个 Gold 窗口
3. 评估并修正 Span-ID extractor
4. 离线 sweep 触发超参数
5. 实现两个只提醒、不强阻止的 Guard
6. 用 pytest-8399 / sympy-14531 做在线 replay smoke test
7. 在同一 40 个任务上运行 CURE
8. 官方 evaluator + paired 指标 + 两个案例图
9. 若结果成立，再补等 token summary/通用 reminder 控制组
```

如果基础设施稳定，算法与标注部分约需 4～6 个有效工作日；在线 40/80 条运行时间取决于 API 和 Docker 镜像速度，是主要不确定项。

## 10. 面向 Agent 算法/工程 JD 的表述

> 我在使用 OpenHands 运行 SWE-bench 长程任务时，观察到 Agent 即使已经形成可执行诊断，仍会继续重复搜索或验证。我对 40 条跨仓库轨迹进行了原始事件审计，提出 post-convergence inertia。为解决该问题，我实现了一个事件触发的 evidence-grounded state compiler：LLM 只在关键边界选择带 span ID 的 Claim/Decision，程序校验 provenance，并用工具结果维护 Claim–Evidence–Decision–Action 状态图；运行时查询图，在无新证据但 Agent 迟迟不执行既定 Decision 时进行可追溯提醒。最后通过同任务 paired SWE-bench 实验比较成功率、步骤、token、决策延迟和误提醒率。

这段经历直接对应：Agent loop/harness、tool use、long-context state、memory/context engineering、结构化输出、在线 guard、benchmark/evaluator、成本与可靠性评估。训练和 OPD 可以作为后续研究，不应冒充第一篇已经完成的结果。
