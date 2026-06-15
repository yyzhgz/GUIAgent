from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mobile_agent.benchmark.runner import BenchmarkRunner


def default_config() -> str:
    local_config = Path("configs/local_adb.yaml")
    if local_config.exists():
        return str(local_config)
    return "configs/default.yaml"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Run demo benchmark tasks.")
    parser.add_argument("--task-dir", default="tasks")
    parser.add_argument("--output-dir", default="runs")
    parser.add_argument("--config", default=default_config())
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    payload = BenchmarkRunner(
        task_dir=args.task_dir,
        output_dir=args.output_dir,
        config=args.config,
        dry_run=args.dry_run,
    ).run()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
