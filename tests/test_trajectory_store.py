import json
from pathlib import Path
from uuid import uuid4

from mobile_agent.memory.trajectory_store import TrajectoryStore


def test_trajectory_store_appends_jsonl():
    run_dir = Path("runs") / f"test_trajectory_store_{uuid4().hex}"
    store = TrajectoryStore(run_dir)

    store.append({"step": 1, "action": {"action": "click"}})
    store.append({"step": 2, "action": {"action": "done"}})

    lines = store.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["step"] == 1
    assert json.loads(lines[1])["action"]["action"] == "done"
