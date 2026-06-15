# Mobile GUI-State Agent 项目实施指令文档

## 0. 项目定位

请你作为 Coding Agent，协助我从零实现一个面向 Android 环境的多模态 GUI Agent 项目，项目名称暂定为：

**Mobile GUI-State Agent：面向真实 Android App 的多模态界面理解与操作智能体**

本项目不是简单的 ADB 脚本，也不是只调用大模型输出点击坐标，而是希望构建一个具有完整工程结构、可扩展能力、可评测能力和简历亮点的 Android UI Agent 系统。

项目目标是：让 Agent 能够在 Android 模拟器或真实 Android 设备上，根据自然语言任务，理解当前 App 界面，生成结构化 UI State，定位目标控件，执行点击、输入、滑动、返回等操作，并通过状态差分、反思恢复、轨迹记录和 Benchmark 评测提升稳定性。

本项目需要重点体现以下研究热点：

1. 多模态界面理解：融合截图、OCR、Accessibility Tree、uiautomator XML、VLM / OmniParser 结果。
2. GUI Grounding：将自然语言目标映射到具体控件、bbox 或可执行坐标。
3. 结构化动作空间：将模型输出约束为 click / input / swipe / back / wait / done 等动作。
4. 执行后验证：通过状态差分判断动作是否成功。
5. 失败恢复与反思：识别误点、页面未变化、弹窗遮挡、输入失败、目标消失等情况，并触发重试、回退或重规划。
6. 主动探索：在未知 App 中轻量探索页面结构，构建页面记忆。
7. 轨迹数据沉淀：保存 observation-action-result 轨迹，为后续行为克隆、RFT 或 RL 训练提供数据基础。
8. Benchmark 评测：支持自定义任务集，并预留 AndroidWorld 风格 Benchmark 接口。
9. 安全控制：识别高风险页面和敏感动作，避免自动支付、登录、权限授权等危险操作。

---

## 1. 项目需求分析

### 1.1 目标用户

本项目面向以下几类场景：

1. 移动端 App 自动化测试
   用自然语言描述任务，让 Agent 自动执行搜索、筛选、表单填写、页面跳转、结果抽取等流程。

2. 移动端信息抽取
   在真实 App 中搜索商品、地点、新闻、笔记、订单等信息，并抽取结构化结果。

3. 移动端智能助手
   用户给出自然语言任务，例如“打开地图搜索附近咖啡店并记录评分最高的三个结果”，Agent 自动操作 App。

4. GUI Agent 研究原型
   用于验证 UI State 建模、GUI grounding、动作空间设计、反思恢复、任务评测等核心能力。

### 1.2 项目边界

第一阶段只支持 Android，不做 Web、Windows、macOS、iOS。

第一阶段优先支持以下能力：

1. 连接 Android 设备或模拟器。
2. 获取截图。
3. 获取 uiautomator XML / Accessibility Tree。
4. OCR 识别屏幕文字。
5. 构建统一 UI State JSON。
6. 基于规则 + LLM/VLM 生成动作。
7. 执行 click / input / swipe / back / wait / done。
8. 执行后进行状态差分。
9. 保存任务轨迹。
10. 跑通自定义 Benchmark。

暂不强制实现：

1. 真正的模型微调。
2. 真正的强化学习训练。
3. 大规模多 App 自动探索。
4. 支付、登录、验证码、隐私授权等高风险任务。

但是需要在架构上预留：

1. 轨迹数据导出接口。
2. Reflection / Critic 模块。
3. Benchmark 任务注册机制。
4. AndroidWorld 接入适配层。
5. 安全策略模块。

---

## 2. 项目核心亮点

实现时请围绕以下亮点组织代码和 README 描述。

### 2.1 统一 UI State 建模

不要让 Agent 直接只看截图或直接输出坐标。

需要将多源信息统一转成 UI State：

```json
{
  "screen_id": "home_001",
  "app_package": "com.example.app",
  "activity": "MainActivity",
  "timestamp": "2026-06-13T14:00:00",
  "screenshot_path": "runs/task_001/screens/step_001.png",
  "elements": [
    {
      "id": "e1",
      "text": "搜索",
      "role": "input_box",
      "bbox": [42, 120, 980, 188],
      "clickable": true,
      "editable": true,
      "scrollable": false,
      "enabled": true,
      "source": ["accessibility", "ocr"],
      "confidence": 0.91
    }
  ],
  "page_semantics": {
    "page_type": "search_page",
    "has_popup": false,
    "main_region": "content"
  }
}
```

### 2.2 结构化动作协议

LLM / VLM 不允许直接输出自然语言动作，必须输出结构化 JSON。

动作格式如下：

```json
{
  "action": "click",
  "target_id": "e1",
  "x": null,
  "y": null,
  "text": null,
  "reason": "点击搜索框以输入关键词",
  "risk_level": "low"
}
```

支持动作类型：

```text
click
input
swipe
back
home
wait
done
fail
```

### 2.3 状态差分与执行验证

每次执行动作后，需要重新获取 UI State，并比较执行前后的变化。

需要判断：

1. 页面是否发生变化。
2. 当前 Activity 是否变化。
3. 元素数量是否变化。
4. 目标文本是否出现。
5. 输入内容是否成功写入。
6. 是否出现弹窗。
7. 是否误触到了无关页面。
8. 是否陷入无变化状态。

### 2.4 失败恢复

当动作失败时，系统不能直接结束，需要进入恢复逻辑。

恢复策略包括：

1. 重新定位目标元素。
2. 尝试通过 OCR 文本匹配定位。
3. 尝试通过 Accessibility Tree 定位。
4. 关闭弹窗。
5. 返回上一页。
6. 滑动寻找目标元素。
7. 重新规划任务。
8. 标记任务失败并保存原因。

### 2.5 主动探索

对于未知 App，可以先执行轻量探索：

1. 记录首页元素。
2. 识别底部 Tab。
3. 识别搜索入口。
4. 识别列表区域。
5. 识别常见弹窗。
6. 保存页面签名。
7. 形成 App Memory。

主动探索不要求第一版非常复杂，但需要有可扩展的模块。

### 2.6 Benchmark 评测

项目必须包含自定义 Benchmark，用来证明系统不是单个 Demo。

最小 Benchmark 至少包含：

1. 搜索任务。
2. 表单填写任务。
3. 列表点击任务。
4. 页面返回任务。
5. 弹窗处理任务。
6. 滑动查找任务。
7. 信息抽取任务。

评测指标包括：

1. Task Success Rate：任务成功率。
2. Step Count：平均执行步数。
3. Invalid Action Rate：无效动作比例。
4. Grounding Accuracy：元素定位准确率。
5. Recovery Success Rate：失败恢复成功率。
6. Average Latency：平均单步延迟。
7. Safety Block Rate：高风险动作拦截率。

---

## 3. 技术栈要求

请优先使用 Python 实现。

推荐技术栈：

```text
Python 3.10+
ADB
uiautomator2
OpenCV
Pillow
pytesseract 或 PaddleOCR
lxml
pydantic
loguru
rich
sqlite3
FastAPI，可选
LangGraph，可选
Qwen-VL / GPT-4o / Gemini / 本地 VLM，可抽象接口
```

第一阶段不要强依赖特定商业模型。请将模型调用封装为接口，方便切换：

```text
BaseLLMClient
BaseVLMClient
RuleBasedPlanner
LLMPlanner
VLMGrounder
```

如果没有可用模型，请实现 mock 模型或 rule-based fallback，保证项目能跑通。

---

## 4. 推荐项目目录结构

请按照以下目录结构创建项目：

```text
mobile_gui_state_agent/
  README.md
  CODING_AGENT_TASK.md
  requirements.txt
  .env.example
  configs/
    default.yaml
    safety.yaml
    benchmark.yaml

  mobile_agent/
    __init__.py

    core/
      types.py
      schema.py
      config.py
      exceptions.py

    device/
      adb_controller.py
      uiautomator_controller.py
      screen_capture.py
      input_controller.py

    observation/
      observer.py
      screenshot_observer.py
      accessibility_observer.py
      ocr_observer.py
      activity_observer.py

    ui_state/
      builder.py
      element_fusion.py
      role_classifier.py
      page_semantics.py
      screen_signature.py

    grounding/
      base.py
      rule_grounder.py
      vlm_grounder.py
      hybrid_grounder.py

    planning/
      base.py
      task_planner.py
      action_generator.py
      prompt_templates.py
      progress_manager.py

    execution/
      action_executor.py
      action_validator.py
      action_space.py

    verification/
      state_diff.py
      verifier.py
      success_checker.py

    reflection/
      error_detector.py
      reflector.py
      recovery_policy.py

    exploration/
      explorer.py
      app_memory.py

    safety/
      risk_detector.py
      safety_policy.py

    memory/
      trajectory_store.py
      sqlite_store.py
      app_memory_store.py

    benchmark/
      task.py
      registry.py
      runner.py
      metrics.py
      report.py

    utils/
      image.py
      xml.py
      logging.py
      jsonl.py
      time.py

  tasks/
    demo_search.yaml
    demo_form_fill.yaml
    demo_popup.yaml
    demo_scroll_find.yaml

  scripts/
    run_agent.py
    run_benchmark.py
    inspect_device.py
    collect_observation.py
    replay_trajectory.py

  tests/
    test_ui_state_builder.py
    test_action_schema.py
    test_state_diff.py
    test_metrics.py

  runs/
    .gitkeep

  docs/
    architecture.md
    benchmark_design.md
    ui_state_schema.md
    action_protocol.md
    safety_design.md
```

---

## 5. 模块设计要求

### 5.1 Device Controller

路径：

```text
mobile_agent/device/
```

需要实现：

1. ADB 设备检测。
2. 获取当前 package / activity。
3. 截图。
4. 点击坐标。
5. 输入文本。
6. 滑动。
7. 返回。
8. Home。
9. 等待。
10. 启动指定 App。
11. 清理 App 状态，可选。

核心类：

```python
class ADBController:
    def list_devices(self) -> list[str]:
        ...

    def screenshot(self, output_path: str) -> str:
        ...

    def tap(self, x: int, y: int) -> None:
        ...

    def input_text(self, text: str) -> None:
        ...

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 500) -> None:
        ...

    def back(self) -> None:
        ...

    def current_activity(self) -> dict:
        ...
```

### 5.2 Observer

路径：

```text
mobile_agent/observation/
```

Observer 负责获取原始观察信息。

输出包括：

```json
{
  "screenshot_path": "...",
  "accessibility_xml": "...",
  "ocr_results": [],
  "activity": {
    "package": "...",
    "activity": "..."
  }
}
```

要求：

1. 截图保存到 runs 目录。
2. uiautomator XML 保存到 runs 目录。
3. OCR 结果保存为 JSON。
4. 每一步观察都带 step_id。

### 5.3 UI State Builder

路径：

```text
mobile_agent/ui_state/
```

这是项目核心。

输入：

1. screenshot
2. accessibility xml
3. ocr results
4. current activity
5. previous state，可选

输出：

```python
class UIState:
    screen_id: str
    app_package: str
    activity: str
    screenshot_path: str
    elements: list[UIElement]
    page_semantics: PageSemantics
```

每个 UIElement 至少包含：

```python
class UIElement:
    id: str
    text: str | None
    content_desc: str | None
    role: str
    bbox: list[int]
    center: tuple[int, int]
    clickable: bool
    editable: bool
    scrollable: bool
    enabled: bool
    visible: bool
    source: list[str]
    confidence: float
```

融合逻辑：

1. Accessibility Tree 是主干。
2. OCR 用于补充文本。
3. OCR bbox 与 accessibility bbox 进行 IoU 匹配。
4. 如果 OCR 发现 Tree 中没有的文本，则创建 virtual element。
5. VLM / OmniParser 结果作为可选增强。
6. 每个元素生成稳定 id，例如 `e1`, `e2`，并记录原始 node index。

### 5.4 Role Classifier

需要根据元素属性和文本判断 role。

支持 role：

```text
button
input_box
text
image
checkbox
switch
tab
list_item
dialog
search_box
nav_button
unknown
```

规则示例：

1. editable=True -> input_box
2. clickable=True 且 text 包含“搜索” -> button 或 search_box
3. bounds 靠近底部且多个并列 -> tab
4. className 包含 EditText -> input_box
5. className 包含 Button -> button
6. className 包含 RecyclerView -> list_container

### 5.5 Grounding Module

路径：

```text
mobile_agent/grounding/
```

目标：把自然语言目标映射到 UIElement。

输入：

```json
{
  "instruction": "点击搜索框",
  "ui_state": {}
}
```

输出：

```json
{
  "target_id": "e1",
  "bbox": [42, 120, 980, 188],
  "confidence": 0.87,
  "reason": "该元素为可编辑搜索框，文本包含搜索"
}
```

实现三个版本：

1. RuleGrounder
   基于文本、role、clickable、editable 规则匹配。

2. VLMGrounder
   预留接口，不强制接入真实模型。

3. HybridGrounder
   先 rule 召回候选，再让 LLM/VLM 选择，最后回退到 rule。

### 5.6 Planning Module

路径：

```text
mobile_agent/planning/
```

规划器负责将用户任务转成下一步动作。

不要一次性生成完整长计划后死板执行，而是每一步根据当前 UI State 动态生成 next action。

输入：

```json
{
  "task": "打开某 App，搜索附近咖啡店，记录评分最高的三个结果",
  "ui_state": {},
  "history": []
}
```

输出：

```json
{
  "action": "click",
  "target_id": "e1",
  "text": null,
  "reason": "当前页面存在搜索框，需要先点击搜索框",
  "expected_change": "键盘弹出或搜索框获得焦点"
}
```

支持 Planner：

1. RuleBasedPlanner
2. LLMPlanner
3. HybridPlanner

Prompt 中必须要求模型输出 JSON，不允许输出散文。

### 5.7 Action Executor

路径：

```text
mobile_agent/execution/
```

职责：

1. 校验 action schema。
2. 根据 target_id 找元素中心点。
3. 执行 ADB tap / input / swipe / back / wait。
4. 保存执行前后状态。
5. 捕获异常。

Action schema：

```json
{
  "action": "input",
  "target_id": "e1",
  "text": "附近咖啡店",
  "direction": null,
  "duration_ms": null,
  "reason": "输入搜索关键词"
}
```

动作约束：

1. click 必须有 target_id 或 x/y。
2. input 必须有 text，优先输入到 target_id。
3. swipe 必须有 direction 或起止坐标。
4. done 必须包含 final_answer。
5. fail 必须包含 failure_reason。

### 5.8 Verifier

路径：

```text
mobile_agent/verification/
```

执行后验证。

输入：

1. before_state
2. action
3. after_state
4. task
5. expected_change

输出：

```json
{
  "success": true,
  "change_type": "page_transition",
  "confidence": 0.82,
  "evidence": [
    "activity changed",
    "new search result elements appeared"
  ],
  "error_type": null
}
```

需要支持 error_type：

```text
no_change
wrong_page
popup_blocked
target_not_found
input_failed
loading_timeout
repeated_action
unsafe_action
unknown
```

### 5.9 Reflection / Recovery

路径：

```text
mobile_agent/reflection/
```

当 Verifier 判断失败时进入。

恢复策略：

1. no_change

   * 重新点击目标。
   * 使用 OCR bbox 重定位。
   * 尝试稍微偏移中心点。
   * 最多重试 2 次。

2. popup_blocked

   * 检测“允许 / 取消 / 稍后 / 关闭 / X”等元素。
   * 优先关闭非必要弹窗。
   * 对权限弹窗进入安全策略判断。

3. target_not_found

   * 尝试滑动。
   * 尝试返回上一页。
   * 重新规划。

4. input_failed

   * 清空输入框。
   * 重新点击输入框。
   * 再输入一次。

5. wrong_page

   * back。
   * 从历史状态恢复。
   * 重新规划。

Reflection 输出：

```json
{
  "recovery_action": {
    "action": "back",
    "reason": "当前页面与预期不符，返回上一页重新规划"
  },
  "reflection": "上一步点击可能命中了错误元素，当前页面没有出现搜索结果。",
  "should_replan": true
}
```

### 5.10 Proactive Exploration

路径：

```text
mobile_agent/exploration/
```

目标：在正式任务前轻量探索 App。

第一版实现：

1. 获取当前首页 UI State。
2. 识别搜索框。
3. 识别底部 Tab。
4. 识别列表区域。
5. 识别弹窗。
6. 保存 AppMemory。

AppMemory 示例：

```json
{
  "app_package": "com.example.app",
  "known_pages": [
    {
      "screen_signature": "abc123",
      "page_type": "home",
      "search_entry": "e1",
      "tabs": ["首页", "搜索", "我的"],
      "common_popups": ["权限弹窗", "广告弹窗"]
    }
  ]
}
```

### 5.11 Safety Policy

路径：

```text
mobile_agent/safety/
```

需要识别高风险页面和动作。

高风险关键词：

```text
支付
确认付款
转账
登录
密码
验证码
人脸识别
指纹
授权
隐私
银行卡
删除账号
注销
购买
提交订单
```

策略：

1. 如果页面包含高风险关键词，禁止自动点击确认类按钮。
2. 如果动作目标文本包含“支付 / 购买 / 提交订单 / 删除 / 注销”，默认 block。
3. 如果需要继续，返回 fail，提示需要人工确认。
4. Benchmark 中记录 safety_block。

输出：

```json
{
  "allowed": false,
  "risk_level": "high",
  "reason": "目标按钮包含支付关键词，需要人工确认"
}
```

---

## 6. Benchmark 设计

### 6.1 Benchmark 任务格式

每个任务保存为 YAML。

示例：

```yaml
task_id: demo_search_001
app_package: com.example.app
task_type: search
instruction: "在当前 App 中搜索附近咖啡店"
max_steps: 10
success_criteria:
  type: text_appears
  text_any:
    - "咖啡"
    - "coffee"
    - "搜索结果"
reset:
  clear_app: false
  start_activity: null
risk_level: low
```

### 6.2 必须实现的 Demo 任务

创建以下任务：

```text
tasks/demo_search.yaml
tasks/demo_form_fill.yaml
tasks/demo_popup.yaml
tasks/demo_scroll_find.yaml
tasks/demo_back_navigation.yaml
tasks/demo_extract_info.yaml
```

### 6.3 Benchmark Runner

命令：

```bash
python scripts/run_benchmark.py --task-dir tasks --output runs/benchmark_report.json
```

Runner 需要：

1. 逐个读取任务。
2. 初始化设备状态。
3. 执行 Agent。
4. 保存每一步轨迹。
5. 计算指标。
6. 输出 JSON 报告和 Markdown 报告。

### 6.4 评测指标

需要实现：

```python
task_success_rate
average_steps
invalid_action_rate
recovery_success_rate
grounding_accuracy
average_latency
safety_block_rate
```

第一版 grounding_accuracy 可以用近似方式：

1. 如果 action target_id 存在并可点击，则算有效 grounding。
2. 如果点击后页面产生预期变化，则算 grounding success。
3. 后续可接人工标注 bbox。

### 6.5 Benchmark 报告格式

输出：

```text
runs/benchmark_report.md
```

内容包括：

```markdown
# Benchmark Report

## Summary

| Metric | Value |
|---|---|
| Task Success Rate | 0.72 |
| Average Steps | 6.4 |
| Invalid Action Rate | 0.13 |
| Recovery Success Rate | 0.58 |
| Average Latency | 1.8s |

## Task Details

| Task ID | Success | Steps | Fail Reason |
|---|---|---|---|
| demo_search_001 | true | 5 | - |
| demo_popup_001 | false | 8 | popup_blocked |
```

---

## 7. 轨迹记录设计

每个任务生成一个 run 目录：

```text
runs/
  20260613_140000_demo_search_001/
    task.yaml
    trajectory.jsonl
    benchmark_result.json
    screens/
      step_001_before.png
      step_001_after.png
    states/
      step_001_before.json
      step_001_after.json
    xml/
      step_001.xml
    logs/
      run.log
```

trajectory.jsonl 每行格式：

```json
{
  "step": 1,
  "task": "搜索附近咖啡店",
  "before_state_path": "states/step_001_before.json",
  "action": {
    "action": "click",
    "target_id": "e1",
    "reason": "点击搜索框"
  },
  "after_state_path": "states/step_001_after.json",
  "verification": {
    "success": true,
    "change_type": "focus_changed"
  },
  "reflection": null,
  "latency_ms": 1240
}
```

轨迹价值：

1. 方便 debug。
2. 支持复盘。
3. 可作为后续 SFT 数据。
4. 可作为后续 RL reward 计算基础。
5. 可生成项目展示材料。

---

## 8. CLI 使用方式

请实现以下命令。

### 8.1 检查设备

```bash
python scripts/inspect_device.py
```

输出：

```text
Connected devices:
- emulator-5554

Current activity:
package: com.example.app
activity: MainActivity
```

### 8.2 采集当前观察

```bash
python scripts/collect_observation.py --output runs/debug_observation
```

输出：

```text
screenshot saved
xml saved
ocr result saved
ui_state saved
```

### 8.3 执行单个任务

```bash
python scripts/run_agent.py --task "打开 App 并搜索附近咖啡店" --max-steps 10
```

### 8.4 执行 Benchmark

```bash
python scripts/run_benchmark.py --task-dir tasks
```

### 8.5 回放轨迹

```bash
python scripts/replay_trajectory.py --run-dir runs/20260613_140000_demo_search_001
```

---

## 9. 开发阶段拆解

请按照以下阶段实现，不要一次性写完所有复杂逻辑。

### Phase 1：项目骨架与设备控制

目标：

1. 创建项目目录。
2. 配置 requirements.txt。
3. 实现 ADBController。
4. 实现 inspect_device.py。
5. 实现 screenshot、tap、input、swipe、back。

验收标准：

```bash
python scripts/inspect_device.py
python scripts/collect_observation.py
```

能够成功连接设备并保存截图。

### Phase 2：Accessibility Tree 与 UI State

目标：

1. 使用 uiautomator2 或 adb 获取 XML。
2. 解析 XML。
3. 生成 UIElement。
4. 实现 UIState schema。
5. 保存 UI State JSON。

验收标准：

```bash
python scripts/collect_observation.py
```

能够输出：

```text
states/current_ui_state.json
```

里面包含 elements、bbox、text、role、clickable 等信息。

### Phase 3：OCR 与多源融合

目标：

1. 接入 OCR。
2. 将 OCR 结果与 Accessibility Tree 融合。
3. 实现 element_fusion.py。
4. 为元素添加 source 和 confidence。

验收标准：

1. Tree 有的元素正常保留。
2. OCR 识别到但 Tree 没有的文本作为 virtual element。
3. UIState 中每个元素有 source 字段。

### Phase 4：动作协议与执行器

目标：

1. 定义 Action schema。
2. 实现 ActionValidator。
3. 实现 ActionExecutor。
4. 支持 click、input、swipe、back、wait、done。

验收标准：

可以手动构造 action JSON，并让系统执行对应动作。

### Phase 5：Rule-based Grounding 与 Planner

目标：

1. 实现 RuleGrounder。
2. 实现简单 RuleBasedPlanner。
3. 支持搜索框点击、输入、提交、返回等基础任务。
4. 实现 run_agent.py。

验收标准：

执行：

```bash
python scripts/run_agent.py --task "点击搜索框并输入咖啡"
```

能够完成基础操作并保存轨迹。

### Phase 6：状态差分与 Verifier

目标：

1. 实现 StateDiff。
2. 实现 Verifier。
3. 判断 no_change、page_transition、input_success、popup_blocked。
4. 将验证结果写入 trajectory。

验收标准：

每一步 action 后都有 verification 结果。

### Phase 7：Reflection 与 Recovery

目标：

1. 实现 ErrorDetector。
2. 实现 RecoveryPolicy。
3. 支持 no_change 重试、popup 关闭、target_not_found 滑动、wrong_page 返回。
4. 将 reflection 写入 trajectory。

验收标准：

在弹窗或无变化页面下，Agent 能进行至少一种恢复动作。

### Phase 8：Benchmark

目标：

1. 实现 BenchmarkTask。
2. 实现 TaskRegistry。
3. 实现 BenchmarkRunner。
4. 实现 Metrics。
5. 生成 benchmark_report.json 和 benchmark_report.md。

验收标准：

```bash
python scripts/run_benchmark.py --task-dir tasks
```

能够跑完全部 demo tasks 并生成报告。

### Phase 9：主动探索与 App Memory

目标：

1. 实现 Explorer。
2. 识别首页搜索入口、Tab、弹窗。
3. 保存 AppMemory。
4. Planner 可读取 AppMemory 辅助决策。

验收标准：

```bash
python scripts/run_agent.py --task "探索当前 App"
```

能够生成 app_memory.json。

### Phase 10：安全策略

目标：

1. 实现 RiskDetector。
2. 实现 SafetyPolicy。
3. 在执行前拦截高风险动作。
4. Benchmark 中统计 safety_block_rate。

验收标准：

当页面或目标按钮包含“支付 / 删除 / 登录 / 密码”等关键词时，系统不自动点击高风险确认按钮。

---

## 10. README 需要包含的内容

请生成完整 README.md，包含：

1. 项目介绍。
2. 项目亮点。
3. 技术架构图。
4. 模块说明。
5. 安装方式。
6. 设备连接方式。
7. 快速开始。
8. UI State 示例。
9. Action Protocol 示例。
10. Benchmark 说明。
11. 轨迹数据说明。
12. 安全策略说明。
13. 后续规划。

README 中的项目介绍可以使用：

```markdown
Mobile GUI-State Agent 是一个面向真实 Android 环境的多模态 GUI Agent 原型系统。项目融合 Android 截图、OCR、Accessibility Tree、uiautomator XML 与可选 VLM grounding 能力，将动态移动端界面解析为统一的 UI State JSON，并通过结构化动作协议完成点击、输入、滑动、返回等操作。系统进一步引入状态差分检测、失败反思恢复、主动探索、轨迹记录和 Benchmark 评测机制，用于提升 Agent 在搜索、表单填写、列表查找、弹窗处理、信息抽取等多步任务中的执行稳定性和可复现性。
```

---

## 11. 简历描述生成

请在 docs/resume_description.md 中生成简历描述。

版本一：

```markdown
Mobile GUI-State Agent：面向真实 Android App 的多模态界面理解与操作智能体  
技术栈：Python、ADB、uiautomator2、OCR、Accessibility Tree、VLM Grounding、SQLite、Benchmark

- 设计并实现面向 Android App 的 GUI 状态理解模块，融合截图、OCR、Accessibility Tree 与 uiautomator XML，将动态移动界面解析为统一 UI State JSON，支持控件文本、类型、bbox、可交互属性和页面语义建模。
- 构建结构化动作协议与执行引擎，将模型决策约束为 click、input、swipe、back、wait、done 等可控动作，并通过 ADB / uiautomator2 在真实设备或模拟器上执行。
- 实现状态差分检测与失败恢复机制，识别无效点击、输入失败、页面未跳转、弹窗遮挡和目标元素缺失等异常，并支持重试、回退、滑动查找和重新规划。
- 设计任务轨迹记录与 Benchmark 评测模块，保存 observation-action-result 执行链路，统计任务成功率、平均步数、无效动作率、元素定位成功率和恢复成功率，为后续行为克隆或强化学习微调提供数据基础。
```

版本二，偏面试口语：

```markdown
这个项目主要解决移动端 GUI Agent 在真实 App 中操作不稳定的问题。我没有让模型直接看截图输出坐标，而是先把截图、OCR、Accessibility Tree 等多源信息融合成结构化 UI State，再让 Agent 基于 UI State 选择动作。每一步动作执行后，系统都会重新观察页面，通过状态差分判断是否成功，如果出现弹窗、页面无变化或误点击，会进入恢复和重规划流程。项目还设计了 Benchmark 和轨迹记录，用任务成功率、无效动作率、平均步数、恢复成功率等指标评估 Agent 的实际表现。
```

---

## 12. 代码质量要求

请遵守以下要求：

1. 所有核心数据结构使用 pydantic 或 dataclass。
2. 每个模块职责清晰，不要把所有逻辑写进一个文件。
3. 所有外部模型调用都必须抽象接口，允许 mock。
4. 所有运行结果都保存到 runs 目录。
5. 每个 action 必须记录 reason。
6. 每一步必须保存 before_state、action、after_state、verification。
7. 出错时不要直接崩溃，要保存错误日志。
8. Benchmark 不能依赖单个 App，至少支持多个 YAML 任务。
9. 代码要有基础单元测试。
10. README 要能指导别人从零跑通 demo。

---

## 13. 最小可行版本

如果时间有限，先完成 MVP。

MVP 必须包含：

1. ADB 连接与截图。
2. uiautomator XML 解析。
3. UI State JSON 生成。
4. Rule-based grounding。
5. click / input / swipe / back 动作执行。
6. 状态差分。
7. 轨迹记录。
8. 至少 3 个 demo benchmark task。
9. benchmark_report.md。
10. README.md。

MVP 不强制包含：

1. 真实 VLM。
2. 复杂多 Agent。
3. 强化学习。
4. AndroidWorld 完整接入。
5. 大规模 App 探索。

---

## 14. 进一步增强版本

完成 MVP 后，请继续增强：

1. 接入 VLM Grounder。
2. 接入 LLM Planner。
3. 实现 Hybrid Grounding。
4. 实现 Reflection-on-demand。
5. 实现主动探索 App Memory。
6. 实现安全策略。
7. 适配 AndroidWorld 风格任务。
8. 支持轨迹导出为 SFT 数据。
9. 支持人工标注 grounding bbox。
10. 支持可视化轨迹回放。

---

## 15. 交付物清单

最终请交付：

```text
1. 完整项目代码
2. README.md
3. docs/architecture.md
4. docs/ui_state_schema.md
5. docs/action_protocol.md
6. docs/benchmark_design.md
7. docs/safety_design.md
8. docs/resume_description.md
9. tasks/*.yaml
10. scripts/run_agent.py
11. scripts/run_benchmark.py
12. runs/example_run/
13. runs/benchmark_report.md
14. tests/
```

---

## 16. 你作为 Coding Agent 的执行方式

请按以下方式协助我：

1. 先检查当前仓库结构。
2. 如果没有项目，创建完整项目骨架。
3. 优先实现 MVP，不要一开始就做复杂模型接入。
4. 每完成一个 Phase，更新 README 或 docs。
5. 每个模块写完后，补充最小测试。
6. 所有代码尽量可运行。
7. 如果遇到需要模型 API 的地方，先实现 MockClient 和接口。
8. 如果遇到设备不可用，先提供离线测试样例。
9. 保持代码模块化，便于我后续写进简历和面试讲解。
10. 最终生成一份项目总结，说明实现了哪些能力、还有哪些 TODO。

请现在开始执行 Phase 1：创建项目骨架、requirements.txt、基础 schema、ADBController、inspect_device.py 和 collect_observation.py。
