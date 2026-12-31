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


def test_settings_file_wins_and_lock_files_are_guessed(worker: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "uv.lock").write_text("")
    (tmp_path / "package-lock.json").write_text("{}")
    guessed = worker.repo_settings(tmp_path)
    assert guessed["setup"] == ["uv sync -q --all-extras", "npm ci --silent"]
    assert guessed["check_dir"] == "."
    (tmp_path / ".opencode-worker.json").write_text(
        json.dumps({"setup": ["make deps"], "check_dir": "apps/core"})
    )
    given = worker.repo_settings(tmp_path)
    assert given["setup"] == ["make deps"]
    assert given["check_dir"] == "apps/core"
    assert given["shell"] == []


def test_extra_shell_commands_are_allowed_but_the_rest_stays_denied(worker: ModuleType) -> None:
    shell = worker.worker_config(["cargo test*"])["permission"]["bash"]
    assert shell["cargo test*"] == "allow"
    assert shell["*"] == "deny"
    assert "rm *" not in shell


def test_the_target_repo_and_jarvis_are_private(worker: ModuleType, tmp_path: Path) -> None:
    paths = worker.private_paths(tmp_path)
    assert str(tmp_path) in paths
    assert str(Path.home() / "JARVIS") in paths


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"rolling": 70}, 70.0),
        ({"rolling": 0.7}, 70.0),
        ({"rolling": {"percent": 12}}, 12.0),
        ({"rolling": {"used": 3, "limit": 4}}, 75.0),
        ({"rolling": {"other": 1}}, None),
        ({}, None),
    ],
)
def test_rolling_percent_reads_the_known_shapes(
    worker: ModuleType, data: dict[str, object], expected: float | None
) -> None:
    assert worker.rolling_percent(data) == expected


def test_quota_guard_stops_past_65_percent(
    worker: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker, "usage", lambda: {"rolling": 66})
    with pytest.raises(SystemExit):
        worker.quota_guard(force=False)
    worker.quota_guard(force=True)
    monkeypatch.setattr(worker, "usage", lambda: {"rolling": 40})
    worker.quota_guard(force=False)
