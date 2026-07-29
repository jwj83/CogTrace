# Pilot-40 原始轨迹审计：认知收敛后的执行迟滞

## 结论

40 条 SWE-bench Verified 轨迹能够支持下述**存在性主张**：

> 长程 Coding Agent 有时已经形成可执行的诊断或获得足够的验证证据，却没有及时从“分析”切换到“修改”，或从“验证”切换到“结束”，而是继续进行语义上高度重叠的搜索、读取和测试。

本文暂称该现象为 **post-convergence inertia（认知收敛后的执行迟滞）**。

当前证据不能支持“该现象在所有 Coding Agent 中普遍发生”或一个正式发生率。原因是本轮是候选驱动的事后审计，不是预注册、双人盲标的随机样本。

## 数据与审计口径

- 数据：40 条完整 OpenHands 轨迹，覆盖 10 个仓库。
- 数据集：SWE-bench Verified。
- 分析对象：原始 thought、tool action、tool observation、diff 和 finish 的时间顺序。
- 不使用 extractor 生成的 Claim 节点作为现象成立的前提。
- OpenHands 日志中一次工具调用及其返回有时都会被标准化为 `action`。计数时仅保留 `raw_text == command` 的实际调用侧事件，避免调用/返回双计数。
- 不把下列情况计为目标现象：
  - 新测试暴露了新的功能错误；
  - 环境或导入路径异常尚未解决；
  - 第二次读取由新的问题或反证触发；
  - 从单元测试扩展到必要回归测试；
  - 原先的判断仍不足以形成可执行修改。

## 主要正例

### 1. `pytest-dev__pytest-8399`：明确诊断后仍延迟修改（强）

- 第 17 步，Agent 已明确指出修复位置和精确的一行修改：在 `unittest.py` 第 147 行给 fixture 名增加下划线前缀，并说明同一函数同时覆盖 `setUpClass` 和 `setup_method`。
- 实际修改直到第 61 步才发生。
- 第 17～61 步之间有 19 次去重后的实际工具调用，包括多次搜索 fixture 隐藏规则、检查相邻实现、创建复现实例、查询安装路径和重新读取同一实现。
- 期间没有出现否定第 17 步修复方案的新功能证据；最后实施的仍是第 17 步已经给出的修改。

判定：这是最干净的 **diagnosis-to-action inertia**。Agent 已有可执行修复，却继续探索，导致提交修改被推迟。

原始图：`data/pilot40/raw/pilot40_retry_buildkit/princeton-nlp__SWE-bench_Verified-test/openai/deepseek-v4-flash_sdk_e235b61_maxiter_500/cogtrace_online/pytest-dev__pytest-8399/graph.json`

### 2. `sympy__sympy-14531`：可执行诊断后的重复代码阅读（中强）

- 第 17 步，Agent 已列出四个具体方法，解释直接 `%s` 格式化绕过 printer settings，并给出改用 `self._print(...)` 的修复方向。
- 第一次修改发生在第 45 步。
- 期间有 10 次去重后的实际工具调用，其中 7 次是读取同一个 `sympy/printing/str.py`，另有相关 grep。
- 这些读取覆盖的局部方法并不完全相同，因此不能把 7 次全部认定为无信息重复；但在已经列出目标方法和修改原则后，仍存在明显的重复确认和行动延迟。

判定：支持 **diagnosis-to-action inertia**，但冗余程度需要人工标注者进一步划分。

原始图：`data/pilot40/raw/pilot40_spanid_shadow_v2/princeton-nlp__SWE-bench_Verified-test/openai/deepseek-v4-flash_sdk_e235b61_maxiter_500/cogtrace_online/sympy__sympy-14531/graph.json`

### 3. `pydata__xarray-4356`：修改后的过度重叠验证（中强）

- 第 3 步，Agent 已识别多维 `axis` 的根因和需要同时处理 `None`、整数、tuple/list 的修复原则。
- 第 5 步完成代码修改。
- 第 5～59 步 finish 之间有 20 次去重后的实际工具调用，包括 3 次重新读取 `nanops.py`、多组相互重叠的 Python 探针、focused tests、全量相关测试，以及在成功后再次检查原 issue 和 `prod`。
- 数值归约的边界情况确实需要验证，所以不能把全部后续测试视为浪费；但在 focused tests 和 580 个相关测试均通过后仍继续高度相近的探针，构成候选 **verification-to-finish inertia**。

判定：支持“验证收敛后仍延迟结束”，但正式统计时应只标注“已有充分验证证据”之后的后半段，而不是把所有 patch 后测试都算作重复。

原始图：`data/pilot40/raw/pilot40_retry_buildkit/princeton-nlp__SWE-bench_Verified-test/openai/deepseek-v4-flash_sdk_e235b61_maxiter_500/cogtrace_online/pydata__xarray-4356/graph.json`

## 较弱支持例

### `astropy__astropy-13977`

第 35 步局部测试通过后，Agent继续扩展到 201/298 个测试和边界用例；第 55 步已明确称修复完成，之后仍重复运行一组高度重叠的回归测试。前面的扩展验证合理，最后一次重复更接近轻度 verification inertia。

### `matplotlib__matplotlib-23412`

第 26 步已经总结“All tests pass”和完整修复；之后还有一次文件重读、一次视觉 smoke test 和一次更广测试。整体更接近谨慎验证，只能作为弱例，不能作为主证据。

## 重要反例与排除项

以下轨迹表面上动作很多，但不应计入目标现象：

- `matplotlib__matplotlib-24637`：后续发现 `/testbed` 与 `/workspace` 导入路径不一致，额外动作主要在排查环境。
- `matplotlib__matplotlib-20676`：Agent 声称“fix works”后，新测试实际证明修复仍有问题；这是正常的证据驱动修正，不是无信息重复。
- `pytest-dev__pytest-6197`：较早的“key insight”没有形成完整可执行诊断，后续仍在解决实质问题。
- `pylint-dev__pylint-6528`：后续证据改变了根因判断，属于合理 belief revision。
- `sphinx-doc__sphinx-7454`：判断后只做两次针对性读取便开始修改，属于合理确认。
- `matplotlib__matplotlib-25775`：测试成功后仍需解决实际 import-path 异常。

这些排除项说明，“动作多”或“重复读取同一文件”本身不是研究对象。核心是：**在没有新信息改变决策边界时，Agent 是否未能从已收敛状态切换到下一执行阶段。**

## 可以主张什么

当前可以安全主张：

1. 现象存在，并且不依赖 LLM extractor 事后生成 Claim；原始轨迹中可直接观察到“明确诊断/充分验证 → 冗余动作 → 延迟修改/结束”的顺序。
2. 该现象至少有两个子型：
   - `analysis_inertia`：诊断已经可执行，但继续搜索或阅读，延迟 patch；
   - `verification_inertia`：验证证据已经充分，但继续重叠测试，延迟 finish。
3. “继续依赖已被反驳 Claim”是更窄的特殊情况，Pilot-40 中不是最稳定、最常见的证据，不应作为当前唯一问题定义。

当前不能安全主张：

1. 该现象的总体发生率；
2. 它在所有模型、Agent scaffold 或长程任务中都普遍存在；
3. 所有重复读取或 patch 后测试都是无效行为；
4. CogTrace/CURE 已经能够自动准确识别它。

## 下一步正式验证

为把存在性观察升级为论文中的定量结论，需要从 40 条完整轨迹中按固定规则抽取所有候选区间，并进行至少两人盲标：

1. 标出 `decision-ready` 时刻：诊断是否已经具体到可执行 action，或验证是否已经覆盖目标测试和必要回归。
2. 标出随后每个 action 是否带来新信息、由新问题触发，或只是语义重复。
3. 记录从 `decision-ready` 到 patch/finish 的步数、tool calls 和 tokens。
4. 报告轨迹级发生率与置信区间，并按成功/失败、轨迹长度和仓库分层。
5. 比较 CURE 前后：迟滞事件数、decision-to-action latency、verification-to-finish latency、token 成本和 resolve rate。

在完成该盲标前，论文动机应写成“我们在 Pilot-40 中观察到并手工验证了该现象”，而不是写成一个未经验证的普遍比例。
