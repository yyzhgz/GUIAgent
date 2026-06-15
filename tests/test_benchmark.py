from pathlib import Path
from uuid import uuid4

from mobile_agent.benchmark.metrics import Metrics
from mobile_agent.benchmark.registry import TaskRegistry
from mobile_agent.benchmark.report import BenchmarkReport
from mobile_agent.benchmark.runner import BenchmarkRunner


def workspace_tmp(name):
    path = Path("runs") / f"test_{name}_{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_task_registry_loads_yaml_tasks():
    task_dir = workspace_tmp("registry")
    task_file = task_dir / "task.yaml"
    task_file.write_text(
        "id: demo\nname: Demo\ngoal: 点击搜索框并输入咖啡\nexpected:\n  success_text: null\nmax_steps: 3\n",
        encoding="utf-8",
    )

    tasks = TaskRegistry(task_dir).load()

    assert len(tasks) == 1
    assert tasks[0].id == "demo"
    assert tasks[0].goal == "点击搜索框并输入咖啡"


def test_metrics_compute_rates():
    metrics = Metrics().compute(
        [
            {
                "success": True,
                "executed_steps": 2,
                "latency_seconds": 1.0,
                "results": [{"success": True, "status": "executed", "action": {"target_id": "e1"}}],
                "reflections": [{"should_retry": True}],
                "trajectory_records": [{"recovery_result": {"success": True}}],
            },
            {
                "success": False,
                "executed_steps": 1,
                "latency_seconds": 3.0,
                "results": [{"success": False, "status": "fail", "action": {}}],
                "reflections": [],
                "trajectory_records": [],
            },
        ]
    )

    assert metrics["task_count"] == 2
    assert metrics["task_success_rate"] == 0.5
    assert metrics["average_step_count"] == 1.5
    assert metrics["invalid_action_rate"] == 0.5
    assert metrics["grounding_accuracy"] == 1.0
    assert metrics["recovery_success_rate"] == 1.0


def test_metrics_counts_safety_block_rate():
    metrics = Metrics().compute(
        [
            {
                "success": False,
                "executed_steps": 1,
                "latency_seconds": 1.0,
                "results": [{"success": False, "status": "safety_blocked", "action": {"target_id": "e1"}}],
                "reflections": [],
                "trajectory_records": [],
            }
        ]
    )

    assert metrics["safety_block_rate"] == 1.0


def test_benchmark_report_writes_json_and_markdown():
    output_dir = workspace_tmp("report")
    paths = BenchmarkReport().write(
        output_dir,
        {
            "metrics": {"task_count": 1, "task_success_rate": 1.0},
            "tasks": [{"id": "demo", "success": True, "executed_steps": 1, "status": "success", "run_dir": "runs/demo"}],
        },
    )

    assert Path(paths["json"]).exists()
    assert Path(paths["markdown"]).exists()
    assert "Benchmark Report" in Path(paths["markdown"]).read_text(encoding="utf-8")


def test_benchmark_runner_runs_all_tasks_with_fake_agent():
    root = workspace_tmp("runner")
    (root / "tasks").mkdir()
    for task_id in ("a", "b"):
        (root / "tasks" / f"{task_id}.yaml").write_text(
            f"id: {task_id}\nname: Task {task_id}\ngoal: 点击搜索框并输入{task_id}\n",
            encoding="utf-8",
        )

    def fake_agent(task, run_dir):
        return {
            "id": task.id,
            "name": task.name,
            "goal": task.goal,
            "success": True,
            "status": "success",
            "run_dir": str(run_dir),
            "executed_steps": 1,
            "planned_steps": 1,
            "results": [{"success": True, "status": "done", "action": {"action": "done"}}],
            "verifications": [],
            "reflections": [],
            "trajectory_records": [],
        }

    payload = BenchmarkRunner(root / "tasks", output_dir=root / "runs", agent_callable=fake_agent).run()

    assert payload["metrics"]["task_count"] == 2
    assert payload["metrics"]["task_success_rate"] == 1.0
    assert Path(payload["report_paths"]["json"]).exists()
