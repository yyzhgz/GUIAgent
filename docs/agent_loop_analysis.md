# Agent Loop 与数据流分析（重构后）

本文档详细说明 `StepwiseAgentRunner` 当前的执行流程、核心数据结构、模块职责划分，以及模型决策三类接口（`decide_next_action` / `judge_completion` / `decompose_task`）如何串联起整条 pipeline。它是对 `docs/architecture.md` 的细化补充——`architecture.md` 描述的是高层循环和模块清单，本文聚焦在“数据具体怎么流转、哪些环节是规则、哪些环节是模型”这一层。

写作背景：项目最初的 `StepwiseLLMPlanner`/`TaskSuccessChecker` 里有大量针对“搜索 App 内容”这一类任务模板写的硬编码规则（关键词表、坐标、内容卡片尺寸阈值等），导致换一个任务类型就失效。重构后的目标是把“任务语义理解”和“流程状态追踪”尽量交还给模型，Python 代码只保留与具体任务类型无关的通用机制（弹窗拦截、防死循环、状态diff分类、安全策略）。本文档反映的是重构后的状态。

---

## 1. 整体执行流程

```
                    ┌─────────────────────────────────────────────┐
                    │              StepwiseAgentRunner.run()       │
                    └─────────────────────────────────────────────┘
 step 1..max_steps:
   1. observe        -> ADBController + collect()  ==> before_state: UIState
   2. (仅第1步) decompose_task(task, before_state) ==> self.task_plan   [模型，一次性]
   3. plan           -> StepwiseLLMPlanner.next_action(task, before_state,
                          history, app_memory, task_plan)         ==> AgentAction
   4. validate       -> ActionValidator.parse/validate            ==> ResolvedAction
   5. safety check   -> SafetyPolicy.check                        ==> RiskAssessment
   6. execute        -> ActionExecutor.execute (ADB)               ==> ExecutionResult
   7. re-observe     -> collect()                                  ==> after_state: UIState
   8. verify         -> Verifier.verify(before, after, action, result) ==> VerificationResult
   9. reflect        -> RecoveryPolicy.reflect(verification, ...)  ==> ReflectionResult (可能附带 recovery_action)
  10. (若有 recovery_action) 再执行一次 ActionExecutor.execute
  11. task success?  -> TaskSuccessChecker.is_complete(task, state, history, last_action, task_plan)
  12. 记录 trajectory record，判断是否终止循环（done/fail/recovery 不了的失败/连续无变化/连续重复点击/达到 max_steps）
```

每一步的输出都会被组装成一条 `record`（见第 7 节），通过 `TrajectoryStore.append` 写入 `run_dir/trajectory.jsonl`，循环结束后整体汇总写入 `run_dir/summary.json`。

---

## 2. 核心数据结构

全部定义在 `mobile_agent/core/schema.py`，均为 `@dataclass(slots=True)`，且都提供 `to_dict()`（部分提供 `from_dict()`）用于和 JSON 互转——这是贯穿全项目的约定：模型只产出/消费 JSON，内部流转用 dataclass。

| 类型 | 关键字段 | 由谁创建 | 被谁消费 |
|---|---|---|---|
| `UIElement` | `id, text, role, bbox, clickable, editable, scrollable, enabled, source, confidence` | `ui_state/builder.py`（融合 AX 树 + OCR） | grounding（通过 `target_id` 定位）、规则护栏、所有判断元素属性的代码 |
| `UIState` | `screen_id, app_package, activity, timestamp, screenshot_path, elements, page_semantics` | `ui_state/builder.py` | 几乎所有下游模块；`page_semantics` 里常见字段：`has_popup`, `popup_type`, `dismiss_target_id`, `page_type` |
| `AgentAction` | `action(ActionType), target_id, x, y, text, reason, risk_level, direction, duration_ms` | 模型输出经 `ActionValidator.parse()` 转换；或规则/护栏直接构造 | `ActionExecutor`、`Verifier`、trajectory |
| `ResolvedAction` | `action, x, y, target` | `ActionValidator.validate()`：把 `target_id` 解析成具体坐标 | `ActionExecutor` |
| `RiskAssessment` | `risk_level, blocked, reason, matched_keywords, target_text, page_risk` | `SafetyPolicy.check()` | `ActionExecutor`（决定是否真正执行） |
| `ExecutionResult` | `success, action, status, message, executed` | `ActionExecutor.execute()` | `Verifier`、trajectory |
| `StateDiffResult` | `before_screen_id, after_screen_id, activity_changed, screen_changed, element_count_delta, added_texts, removed_texts, popup_before, popup_after` | `StateDiff.compare()` | `Verifier` |
| `VerificationResult` | `status, success, reason, diff` | `Verifier.verify()` | `RecoveryPolicy`、`TaskSuccessChecker`、trajectory、循环终止判断 |
| `ReflectionResult` | `error_type, recovery_action, reason, should_retry` | `RecoveryPolicy.reflect()` | trajectory；若有 `recovery_action` 会被再次执行 |

### 2.1 本轮重构新增的“非 dataclass”结构：`task_plan`

`task_plan` 不是 `core/schema.py` 里的强类型结构，而是模型直接产出的 JSON：

```json
{
  "subgoals": [
    {"goal": "打开小红书App", "done_when": "屏幕显示小红书首页或搜索页"},
    {"goal": "聚焦搜索框", "done_when": "搜索框处于编辑态/键盘弹出"},
    {"goal": "输入查询词", "done_when": "搜索框文本包含目标关键词"},
    {"goal": "提交搜索", "done_when": "页面从建议/历史列表变成结果列表"},
    {"goal": "点开第一个结果", "done_when": "当前页面是内容详情页"}
  ]
}
```

之所以不定义成 dataclass：它的用途始终是“原样塞回 prompt 给模型自己参考”，Python 侧不需要解析、校验或基于它做分支判断——一旦定义了强类型并在 Python 里读取字段做判断，就又退化回“规则维护状态机”的老路。`runner.py` 只是把它当一个不透明的 `dict | None` 来传递和持久化。

---

## 3. 模块职责划分

| 模块 | 职责 | 关键文件 |
|---|---|---|
| `device/` | 封装 ADB（截图、点击、滑动、XML dump、文本输入） | `adb_controller.py` |
| `observation/` | 采集原始信号：截图、AX树、OCR、当前 activity | `observer.py` 及各 `*_observer.py` |
| `ui_state/` | 融合原始信号成 `UIState`；元素融合、角色分类、页面语义识别、屏幕签名 | `builder.py`, `element_fusion.py`, `role_classifier.py`, `page_semantics.py` |
| `models/` | 唯一允许调用外部模型 API 的地方；定义 `BaseLLMClient`/`BaseVLMClient` 接口 | `base.py`, `deepseek_client.py`, `mock_client.py`, `factory.py` |
| `planning/` | 把 (task, UIState, history, task_plan) 转成下一个 `AgentAction` | `stepwise_planner.py`（主链路）, `task_planner.py`（离线兜底） |
| `execution/` | 校验 + 真正调用 ADB 执行动作 | `action_validator.py`, `action_executor.py` |
| `safety/` | 执行前风险关键词检测、弹窗豁免逻辑 | `risk_detector.py`, `safety_policy.py` |
| `verification/` | before/after 状态diff分类；任务级完成判定 | `state_diff.py`, `verifier.py`, `task_success.py` |
| `reflection/` | 把可恢复错误映射成恢复动作 | `error_detector.py`, `recovery_policy.py` |
| `memory/` | 持久化 trajectory 和探索记忆 | `trajectory_store.py`, `app_memory_store.py` |
| `agent/` | 编排以上所有模块的主循环 | `runner.py` |

---

## 4. Agent Loop 逐步详解（对照 `mobile_agent/agent/runner.py`）

以下按 `StepwiseAgentRunner.run()` 里的实际代码顺序说明：

1. **观察（`_collect_state`）**：调用 `scripts/collect_observation.collect()`，写入 `steps/step_NNN/before/ui_state.json`，加载成 `UIState`。若失败（设备/ADB异常），直接以 `observation_failed` 终止整个 run——这是“不能让设备/API失败崩掉进程”约定的体现（结果仍然落到 trajectory，而不是抛异常）。

2. **任务分解（仅第1步，`_decompose_task`）**：
   ```python
   if self.task_plan is None:
       self.task_plan = self._decompose_task(before_state)
   ```
   内部调用 `self.planner.llm_client.decompose_task(self.task, ui_state)`，包了 `ModelClientError` 容错——失败就是 `None`，后续 prompt 里 `Task Plan` 字段显示 `(none)`，不影响主流程继续跑（只是少了这份参考）。

3. **规划（`StepwiseLLMPlanner.next_action`）**：
   - 内部最多重试 3 次：调用 `llm_client.decide_next_action(...)` → `ActionValidator.parse()` 转成 `AgentAction` → 经过 `_guard_permission_popup`（敏感弹窗自动选保守选项）→ `_critique_action`（只剩两条通用护栏，见第 6 节）。
   - 若 critique 通过（返回 `None`），直接采用模型动作。
   - 若 3 次都被拒绝，且存在弹窗护栏触发，走 `_fallback_action` 用规则点击弹窗关闭按钮；否则返回 `fail`，原因里带上最后一次 critique 的 message。
   - 若模型本身报错（如 API key 缺失）且 `allow_rule_fallback=False`，直接 `fail`；若允许规则兜底，退到 `RuleBasedPlanner`（纯离线规则规划器，仅用于完全没有模型可用的极端情况）。

4. **执行（`ActionExecutor.execute`）**：内部先 `ActionValidator.validate()` 把 `target_id` 解析为坐标，再 `SafetyPolicy.check()` 过一遍风险检测（命中 `configs/safety.yaml` 关键词会被 `blocked`，直接返回 `safety_blocked`，不会调用 ADB），通过才真正调用 ADB（`tap`/`input_text`/`press_search`/`swipe`/`back`/`home`/`sleep`）。

5. **重新观察 + 二次确认（`_should_reobserve_after_launch_click`）**：如果刚才是在 launcher 上点了一个有文字的可点击元素但 verification 是 `no_change`，会多等 2 秒重新截图再判一次——这是为了兼容“点开 App 图标后冷启动较慢、第一次截图还没来得及刷新”的真实设备时序问题，属于通用机制（不针对具体 App）。

6. **校验（`Verifier.verify`）**：用 `StateDiff.compare()` 算出 `StateDiffResult`，再按优先级分类成 `popup_blocked` / `no_results` / `input_success` / `input_text_missing` / `search_not_submitted` / `page_transition` / `no_change` / `changed` 之一。

7. **反思与恢复（`RecoveryPolicy.reflect`）**：`ErrorDetector` 把 verification 状态映射成 `error_type`，再查表给出固定恢复动作：`popup_blocked`→点击关闭/Back，`target_not_found`→上滑，`wrong_page`→Back，`no_change`→不重试（交给下一轮模型自己换目标）。如果有 `recovery_action`，会立即执行一次。

8. **任务级完成判定（`TaskSuccessChecker.is_complete`）**：见第 6 节详细说明，这是模型自判+安全网真正起作用的地方。

9. **循环终止条件**（按代码里检查的顺序）：
   - 模型动作是 `done`：先用 `TaskSuccessChecker` 复核，复核不过 → `done_rejected`（终止，不是重试）；复核通过 → 正常以 `done` 结束。
   - 模型动作是 `fail`：直接终止。
   - `_terminal_failure_status`：执行失败且不在可恢复状态集合 `{no_change, popup_blocked, target_not_found, wrong_page}` 里 → 终止。
   - 非终止动作执行成功后，`TaskSuccessChecker` 检测到“提前已经达成目标” → 以 `done` 终止（这是“机会性检测”路径，需要连续两次确认，见第 6 节）。
   - `missing_after_state` / `no_results` → 终止。
   - `_should_abort_for_no_progress`：连续 2 步 `no_change` → `repeated_no_change` 终止。
   - `_should_abort_for_repeated_click`：连续 3 次点同一坐标 → `repeated_click` 终止。
   - 都没触发，且达到 `max_steps` → `max_steps_reached` 终止。

10. **收尾**：把 `task_plan`、所有 `results`/`verifications`/`reflections`、`trajectory_path` 等写入 `run_dir/summary.json`。

---

## 5. 模型决策三类接口

所有模型调用都封装在 `mobile_agent/models/` 下的 `BaseLLMClient` 子类（`DeepSeekClient` 真实调用，`MockLLMClient` 离线占位），三类接口对应三个不同的决策粒度：

| 接口 | 调用时机 | 调用方 | 输入 | 输出 | 容错策略 |
|---|---|---|---|---|---|
| `decompose_task(task, ui_state)` | 每次 run 仅第1步调用一次 | `runner._decompose_task` | 任务原文 + 首帧 UIState | `{"subgoals": [{"goal","done_when"}, ...]}` | `ModelClientError` → `None`，不影响主流程 |
| `decide_next_action(task, ui_state, history, app_memory, task_plan)` | 每一步 | `StepwiseLLMPlanner._model_action` | 任务、最新 UIState（含 `page_semantics`）、最近8条历史、task_plan | 单个 `AgentAction` JSON | 解析/模型异常 → 重试最多3次 → 规则兜底或 `fail` |
| `judge_completion(task, ui_state, history, task_plan)` | 仅当 `TaskSuccessChecker` 的两条模板规则都不命中时 | `TaskSuccessChecker._judge_with_model` | 同上 | `{"complete": bool, "reason": str}` | `ModelClientError` → 判为未完成（保守） |

三者共享同一份 `task_plan`，但**没有任何 Python 代码会解析 `task_plan` 内部字段做分支判断**——它只是被序列化进 prompt 字符串（`_format_task_plan`），完全由模型自己读取、自己决定要不要参考、要不要跳过某个子目标。这是与重构前 `_progress_summary`（Python 计算 `next_required_stage`/`forbidden_actions` 再喂给模型）最本质的区别。

---

## 6. 规则与模型的现状分工

| 环节 | 现状 | 说明 |
|---|---|---|
| “下一步该做什么” | **模型** | `decide_next_action`，无任务模板假设 |
| “当前处于任务的哪个阶段” | **模型** | 通过 `task_plan` + history 自行推断，不再有 Python 状态机 |
| “任务整体是否完成” | **模板规则（2种）优先，否则模型** | `TaskSuccessChecker`：search-only / search-then-open-first-result 两个模板继续用规则快速判断；其余任务交给 `judge_completion` |
| “弹窗要不要先关” | **规则** | `_critique_action` 里 `dismiss_target_id` 检查；敏感任务（登录/支付等关键词）放行给模型自己处理 |
| “权限弹窗要不要点允许” | **规则** | `_guard_permission_popup`：检测到权限关键词，自动选保守的“拒绝/关闭”控件，不让模型决定 |
| “是不是在重复无效动作” | **规则** | `_repeats_failed_action`：连续同目标+同文本+上次 `no_change` → 拒绝，3次都拒绝就 `fail` |
| “画面变了没有、变化属于哪种类型” | **规则** | `StateDiff` + `Verifier`，纯机械的 before/after 比较，和任务类型无关 |
| “可恢复错误怎么恢复” | **规则** | `RecoveryPolicy`：4 种错误类型 → 4 种固定恢复动作，是通用 GUI 操作经验，不针对具体 App |
| “风险动作要不要拦截” | **规则** | `SafetyPolicy`/`RiskDetector`：关键词黑名单，安全相关代码必须保持确定性，不交给模型 |

可以看到改造后的分工原则是：**凡是“识别这是不是搜索/这是不是内容卡片/查询词是什么”这类任务语义理解，全部交给模型；凡是“安全红线”和“纯机械的状态比较”，继续用确定性规则**。

---

## 7. 端到端示例（图解某一次运行）

任务：`"打开小红书App，搜索Agent，点开第一个内容"`。以下是简化后的关键数据片段（字段做了精简，真实输出会更长）。

**Step 0 — 任务分解（仅一次）**

调用 `decompose_task`，模型返回：
```json
{
  "subgoals": [
    {"goal": "打开小红书App", "done_when": "屏幕显示小红书首页"},
    {"goal": "聚焦搜索框并输入Agent", "done_when": "搜索框文本为Agent"},
    {"goal": "提交搜索", "done_when": "页面变为搜索结果列表"},
    {"goal": "点开第一个内容", "done_when": "当前页面是内容详情页"}
  ]
}
```
存入 `self.task_plan`，写进最终 `summary.json`。

**Step 1 — 观察 + 规划 + 执行**

`before_state`（节选）：处于桌面，`app_package="com.android.launcher3"`，元素里有一个 `text="小红书"` 的图标 `e2`。

`decide_next_action` 收到的 prompt 包含 `Task Plan` 字段（上面那段 JSON）和当前 UIState，模型返回：
```json
{"action": "click", "target_id": "e2", "reason": "Open Xiaohongshu from the launcher.", "risk_level": "low"}
```
`_critique_action`：没有弹窗、不是重复动作 → 放行。`ActionExecutor` 解析 `e2` 的 bbox 中心坐标并 `adb tap`。`Verifier` 比较 before/after：`activity_changed=True` → `status="page_transition"`。

**Step 2 — 聚焦搜索框并输入**

模型看到新的首页 UIState，依次返回 `click`（聚焦搜索框，`verification.status="page_transition"`）然后 `input`（`text="Agent"`，命中搜索框，`verification.status="input_success"`，因为 `_text_appears` 在 after-state 里找到了 "Agent"）。

**Step 3 — 提交**

模型检测到画面仍是“建议/历史”态（这是它自己从 UIState 里看出来的，不是 Python 算的），返回 `submit`：
```json
{"action": "submit", "target_id": "e6", "reason": "Submit the typed query.", "risk_level": "low"}
```
`Verifier` 发现提交后画面变成结果列表（不再是 `_still_on_search_suggestion_page`），判定 `status="page_transition"`。

**Step 4 — 点开第一个内容 + 任务完成判定**

模型返回 `click` 某个内容卡片 `target_id="e43"`。执行成功、`verification.status="page_transition"` 后，`runner.py` 调用：
```python
self.success_checker.is_complete(task, after_state, history, action, task_plan=self.task_plan)
```
因为任务文本同时命中 `_requires_open_first_content` 模板（“打开/点击”+“第一个”+“内容”），`TaskSuccessChecker` 走的是**模板规则**而不是模型自判：检查 `_has_successful_input`、`_has_successful_submit_after_latest_input`、`_has_content_click_after_latest_input` 均为真，再用 `_looks_like_content_detail(state)` 确认当前页面像详情页 → 返回 `(True, "Current UI looks like an opened content/detail page.")`。

`runner.py` 据此调用 `_append_done`，循环以 `stop_reason="done"` 结束，`summary.json` 里 `success=True`。

**若任务换成模板之外的描述**（例如 `"把屏幕亮度调到最低"`），`_requires_open_first_content`/`_requires_search_only` 都不命中，`TaskSuccessChecker` 会转去调用 `judge_completion`，模型直接基于当前设置页 UIState 判断 `{"complete": true/false, "reason": "..."}"`，并要求“机会性检测”路径连续两次确认才会真正终止（避免一次噪声判断就提前收工）。

---

## 8. trajectory.jsonl 记录结构

每一步（包括人工插入的失败/完成记录）都会写一条 JSON 到 `run_dir/trajectory.jsonl`：

```json
{
  "step": 4,
  "timestamp": "2026-06-17T03:12:00Z",
  "task": "打开小红书App，搜索Agent，点开第一个内容",
  "screen_id": "...",
  "before_state_path": "runs/.../step_004/before/ui_state.json",
  "after_state_path": "runs/.../step_004/after/ui_state.json",
  "history_before": [ "...最近6条..." ],
  "action": { "action": "click", "target_id": "e43", "reason": "...", "risk_level": "low" },
  "result": { "success": true, "status": "executed", "message": "clicked at (..)", "executed": true },
  "verification": { "status": "page_transition", "success": true, "reason": "...", "diff": { } },
  "reflection": { "error_type": "none", "recovery_action": null, "reason": "...", "should_retry": false },
  "recovery_result": null
}
```

`summary.json` 是整个 run 的汇总：`task`, `success`, `stop_reason`, `task_plan`, `planned_steps`, `executed_steps`, `results[]`, `verifications[]`, `reflections[]`, `trajectory_path` 等。

---

## 9. 已知局限 / 后续方向

- **Grounding 仍是纯文本/结构化匹配**：模型选 `target_id` 时只能看到 `UIElement` 的 `text/role/bbox` 等结构化字段，看不到截图本身。纯图标、无文字的控件容易选错。计划中的下一步是接入 VLM（`models/qwen_vl_client.py` 已有占位），让模型在候选元素不足或歧义较大时改用截图+编号框（Set-of-Marks）的方式做视觉grounding，目前**尚未实现**。
- **`TaskSuccessChecker` 仍保留 2 个模板规则**：是有意为之（作为快速、零成本路径，且不会因为这两条而牺牲泛化性，因为其余任意任务都会落到模型自判分支），但如果想完全去模板化，可以把这两条也换成模型判断，用 benchmark 跑分对比两种方式的稳定性差异。
- **`task_plan` 目前只生成一次**：长任务、容易跑偏的任务可能需要在中途重新分解（例如任务执行了一半发现初始计划不适用）。当前没有“重新分解”机制，模型只能在现有计划基础上自行调整。
- **`RuleBasedPlanner`/`RuleGrounder` 离线兜底未改动**：这是“无模型凭据也能跑”的最后防线，仍然是纯规则、仅支持搜索/输入/返回等少数任务模式，本次重构没有触及（不在“模型决策主链路”范围内）。
