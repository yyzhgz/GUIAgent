from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mobile_agent.core.config import load_config
from mobile_agent.device.adb_controller import ADBController
from mobile_agent.models.base import ModelClientError
from mobile_agent.models.factory import build_llm_client
from mobile_agent.ui_state.io import load_ui_state
from scripts.collect_observation import collect

Intent = Literal["chat", "observe", "act"]


def default_config() -> str:
    local_config = Path("configs/local_adb.yaml")
    if local_config.exists():
        return str(local_config)
    return "configs/default.yaml"


def say(text: str, delay: float = 0.01) -> None:
    print("助手> ", end="", flush=True)
    for char in text:
        print(char, end="", flush=True)
        if delay:
            time.sleep(delay)
    print()


def event(text: str) -> None:
    print(f"· {text}", flush=True)


def classify_intent(message: str) -> Intent:
    text = message.strip()
    lowered = text.lower()

    if is_observation_question(text) and not _has_strong_action_intent(text):
        return "observe"

    action_keywords = (
        "打开",
        "点开",
        "点击",
        "点一下",
        "输入",
        "搜索",
        "搜一下",
        "查找",
        "查询",
        "返回",
        "滑动",
        "上滑",
        "下滑",
        "左滑",
        "右滑",
        "播放",
        "暂停",
        "关闭",
        "提交",
        "确认",
        "安装",
        "卸载",
        "登录",
    )
    english_action_keywords = (
        "open ",
        "tap ",
        "click ",
        "type ",
        "input ",
        "search ",
        "swipe ",
        "back",
        "play ",
    )
    if any(keyword in text for keyword in action_keywords):
        return "act"
    if any(keyword in lowered for keyword in english_action_keywords):
        return "act"
    if is_observation_question(text):
        return "observe"
    return "chat"


def _has_strong_action_intent(text: str) -> bool:
    lowered = text.lower()
    strong_keywords = (
        "打开",
        "点开",
        "输入",
        "搜索",
        "搜一下",
        "查找",
        "查询",
        "返回",
        "滑动",
        "播放",
        "暂停",
        "关闭",
        "提交",
        "确认",
        "安装",
        "卸载",
        "登录",
    )
    strong_english = ("open ", "tap ", "type ", "input ", "search ", "swipe ", "play ")
    return any(keyword in text for keyword in strong_keywords) or any(keyword in lowered for keyword in strong_english)


def is_observation_question(task: str) -> bool:
    lowered = task.lower()
    keywords = (
        "当前界面",
        "界面有哪些",
        "有哪些可以点击",
        "可点击",
        "能点击",
        "看到什么",
        "查看当前",
        "列出当前",
        "有哪些app",
        "哪些app",
        "what is on screen",
        "clickable",
    )
    if any(keyword in lowered for keyword in keywords):
        return True
    return "app" in lowered and not any(
        word in lowered
        for word in ("打开", "点开", "点击", "输入", "搜索", "删除", "支付", "登录", "open", "tap", "click", "input", "search")
    )


def clickable_elements(ui_state_path: Path) -> list[dict]:
    ui_state = load_ui_state(ui_state_path)
    elements = []
    for element in ui_state.elements:
        if element.clickable and element.enabled:
            elements.append(
                {
                    "id": element.id,
                    "text": element.text or element.role,
                    "role": element.role,
                    "bbox": element.bbox,
                }
            )
    return elements


def answer_chat(message: str, config_path: str) -> int:
    config = load_config(config_path)
    client = build_llm_client(config.llm)
    context = {
        "agent_loop_architecture": (
            "The current mobile agent uses a ReAct-like observe-decide-act loop: "
            "observe UIState, ask the planner for one structured JSON action, execute, verify, reflect, then observe again. "
            "It is not pure Plan-and-Execute because it does not commit to a full multi-step plan upfront."
        )
    }
    try:
        response = client.chat(message, context=context)
    except ModelClientError:
        response = fallback_chat_response(message)
    say(response)
    return 0


def fallback_chat_response(message: str) -> str:
    if any(keyword in message for keyword in ("ReAct", "react", "PE", "Plan", "架构", "Agent Loop")):
        return (
            "这套 Agent Loop 更接近 ReAct：每轮观察当前 UIState，再让模型决定一个结构化动作，"
            "执行后做验证和反思，然后重新观察。它不是纯 PE，因为不是先生成完整计划再一路执行。"
        )
    if message.strip() in {"你好", "hello", "hi", "嗨"}:
        return "你好，我在。你可以直接聊天，也可以给我明确的手机操作任务。"
    return "我可以直接回答这类日常问题；只有明确要求操作手机或查看当前界面时，才会启动设备观察和执行。"


def answer_observation(task: str, config_path: str) -> int:
    config = load_config(config_path)
    run_dir = Path("runs") / f"chat_observe_{safe_timestamp()}"
    state_path = run_dir / "current_ui_state.json"
    adb = ADBController(adb_path=config.adb_path, serial=config.default_device_serial)

    event("正在观察当前手机界面...")
    metadata = collect(adb, run_dir / "observation", state_path)
    elements = clickable_elements(state_path)
    context = {
        "observation": metadata,
        "clickable_elements": elements,
        "element_count": len(elements),
    }

    event(f"识别到 {len(elements)} 个可点击元素。")
    client = build_llm_client(config.llm)
    try:
        response = client.chat(task, context=context)
    except ModelClientError:
        response = fallback_observation_response(elements)

    say(response)
    print(f"产物: {run_dir}")
    return 0


def fallback_observation_response(elements: list[dict]) -> str:
    if not elements:
        return "我观察了当前界面，但没有从 Accessibility Tree 里识别到可点击元素。"
    lines = ["我观察了当前界面，能点击的元素主要有："]
    for element in elements[:15]:
        lines.append(f"- {element['id']}: {element['text']} ({element['role']})")
    if len(elements) > 15:
        lines.append(f"还有 {len(elements) - 15} 个元素未列出。")
    return "\n".join(lines)


def run_task(task: str, config: str, dry_run: bool) -> int:
    command = [
        sys.executable,
        "scripts/run_agent.py",
        "--config",
        config,
        "--task",
        task,
    ]
    if dry_run:
        command.append("--dry-run")

    event("正在观察当前界面...")
    event("正在调用规划器生成结构化动作...")
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    summary = parse_summary(completed.stdout)
    if summary:
        describe_summary(summary)
    else:
        print(completed.stdout)
        if completed.stderr:
            print(completed.stderr)
        return completed.returncode

    while summary and summary.get("status") == "awaiting_confirmation":
        decision = ask_safety_confirmation(summary)
        completed = subprocess.run(
            [
                sys.executable,
                "scripts/run_agent.py",
                "--config",
                config,
                "--task",
                task,
                "--resume-from",
                summary.get("run_dir"),
                "--decision",
                decision,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        summary = parse_summary(completed.stdout)
        if summary:
            describe_summary(summary)
        else:
            print(completed.stdout)
            if completed.stderr:
                print(completed.stderr)
            return completed.returncode

    return completed.returncode


def ask_safety_confirmation(summary: dict) -> str:
    risk = summary.get("risk_assessment") or {}
    action = summary.get("pending_action") or {}
    event("任务被安全策略拦截，需要你确认：")
    print(f"  风险等级: {risk.get('risk_level')}")
    print(f"  命中关键词: {risk.get('matched_keywords')}")
    print(f"  目标文本: {risk.get('target_text')!r}")
    print(f"  原因: {risk.get('reason')}")
    print(f"  待执行动作: {action.get('action')} target_id={action.get('target_id')} text={action.get('text')!r}")
    print(f"  模型给出的理由: {action.get('reason')!r}")
    while True:
        choice = input("是否允许执行该动作？[y]允许一次 / [n]拒绝并让Agent换方式 / [a]终止任务 > ").strip().lower()
        if choice in {"y", "yes"}:
            return "allow"
        if choice in {"n", "no"}:
            return "deny"
        if choice in {"a", "abort"}:
            return "abort"
        print("请输入 y / n / a。")


def parse_summary(stdout: str) -> dict | None:
    start = stdout.find("{")
    end = stdout.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        return json.loads(stdout[start : end + 1])
    except json.JSONDecodeError:
        return None


def describe_summary(summary: dict) -> None:
    results = summary.get("results", [])
    verifications = summary.get("verifications", [])
    if not results:
        say("我完成了观察，但没有需要执行的动作。")
        return

    for index, result in enumerate(results, start=1):
        action = result.get("action", {})
        action_name = action.get("action")
        status = result.get("status")
        verification_status = ""
        if index <= len(verifications):
            verification = verifications[index - 1]
            if verification.get("status"):
                verification_status = f"，验证：{verification.get('status')}"
        if status == "dry_run":
            event(f"第 {index} 步已规划：{action_name}，未执行。")
        elif status == "safety_blocked":
            event(f"第 {index} 步被安全策略拦截：{result.get('message')}")
        elif status in {"executed", "done"}:
            event(f"第 {index} 步完成：{action_name} - {result.get('message')}{verification_status}")
        else:
            event(f"第 {index} 步状态：{status} - {result.get('message')}{verification_status}")

    if summary.get("status") == "awaiting_confirmation":
        return
    if summary.get("success"):
        say(f"执行完成。轨迹已保存到 {summary.get('trajectory_path')}。")
    else:
        reason = summary.get("stop_reason") or summary.get("status")
        final = results[-1]
        message = final.get("message") or "未达到用户目标。"
        say(f"任务没有成功完成，原因：{reason}。{message} 轨迹在 {summary.get('trajectory_path')}。")


def safe_timestamp() -> str:
    from mobile_agent.utils.time import utc_now_iso

    return utc_now_iso().replace(":", "-").replace(".", "-")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Interactive conversational shell for the mobile GUI agent.")
    parser.add_argument("--config", default=default_config())
    parser.add_argument("--dry-run", action="store_true", help="Plan tasks without executing ADB input.")
    args = parser.parse_args()

    print("Mobile GUI-State Agent 对话模式")
    print("输入问题或操作任务后按回车；输入 exit / quit / q / ext 退出。")
    print(f"config: {args.config}")
    print(f"dry_run: {args.dry_run}")
    print("")

    while True:
        try:
            task = input("你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nbye")
            return 0

        if not task:
            continue
        if task.lower() in {"exit", "quit", "q", "ext"}:
            print("bye")
            return 0

        try:
            intent = classify_intent(task)
            if intent == "observe":
                code = answer_observation(task, args.config)
            elif intent == "act":
                code = run_task(task, args.config, args.dry_run)
            else:
                code = answer_chat(task, args.config)
        except Exception as exc:
            say(f"我遇到了错误：{exc}")
            code = 1
        print(f"\n任务结束，exit_code={code}\n")


if __name__ == "__main__":
    raise SystemExit(main())
