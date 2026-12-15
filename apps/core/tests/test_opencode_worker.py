"""scripts/opencode_worker.py: the isolation and cost rules (no model is called)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest


@pytest.fixture(scope="module")
def worker() -> ModuleType:
    path = Path(__file__).resolve().parents[3] / "scripts" / "opencode_worker.py"
    spec = importlib.util.spec_from_file_location("opencode_worker", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_tools_are_denied_by_default(worker: ModuleType) -> None:
    permission = worker.worker_config()["permission"]
    assert permission["*"] == "deny"
    assert permission["bash"]["*"] == "deny"
    assert "execute" not in permission


def test_environment_has_no_secrets_or_global_config(
    worker: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENCODE_API_KEY", "x")
    monkeypatch.setenv("MY_TOKEN", "x")
    env = worker.worker_env(tmp_path)
    assert not {"OPENCODE_API_KEY", "MY_TOKEN"} & env.keys()
    assert env["XDG_CONFIG_HOME"] == str(tmp_path / "config")


def test_cost_counts_cache_and_the_model_limit(worker: ModuleType, tmp_path: Path) -> None:
    tokens = {"input": 1_000_000, "output": 900_000, "reasoning": 100_000, "cache": {"read": 10**6}}
    log = tmp_path / "round1.jsonl"
    log.write_text(
        json.dumps({"type": "step_finish", "sessionID": "s", "part": {"tokens": tokens}})
    )
    summary = worker.parse_events(log, "glm-5.4")
    assert summary["usd_estimate"] == 6.06
    assert summary["month_percent_estimate"] == 40.4


def test_watch_line_cannot_control_the_terminal(worker: ModuleType, tmp_path: Path) -> None:
    event = {"type": "text", "part": {"text": "hola\x1b[2J\x07\nmundo"}}
    assert worker.describe(event, tmp_path) == "💬 hola[2J mundo"
    path = f"{tmp_path}/repo/apps/core/x.py"
    read = {"type": "tool_use", "part": {"tool": "read", "state": {"input": {"path": path}}}}
    assert worker.describe(read, tmp_path) == "📖 apps/core/x.py"
