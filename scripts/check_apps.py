#!/usr/bin/env python3
"""Run all Python app test suites in isolated temporary data directories."""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPS = ("core", "host-client", "tui")


def check(app: str, output: Path) -> tuple[str, int]:
    directory = ROOT / "apps" / app
    python = directory / ".venv" / "bin" / "python"
    if not python.exists():
        return f"{app}: missing {python}", 1
    data = output / app
    data.mkdir()
    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "TOKENIZERS_PARALLELISM": "false",
        "JARVIS_GATEWAY_ORCHESTRATOR": "0",
        "JARVIS_DATA_DIR": str(data),
        "JARVIS_DATABASE_URL": f"sqlite+aiosqlite:///{data}/test.db",
        "JARVIS_LANCEDB_PATH": str(data / "vectors"),
        "JARVIS_CONSENT_STATE": str(data / "consent.json"),
        "JARVIS_MASTER_KEY": "synthetic-test-runner-key-not-an-owner-secret-20260905",
    }
    logfile = output / f"{app}.log"
    with logfile.open("w") as log:
        with subprocess.Popen(
            [str(python), "-m", "pytest", "-q"],
            cwd=directory,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ) as process:
            try:
                process.communicate(timeout=180)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                return f"{app}: TIMEOUT ({logfile})", 1
            code = process.returncode
    summary = logfile.read_text().splitlines()[-1]
    return f"{app}: {summary} ({logfile})", code


def main() -> int:
    output = Path(tempfile.mkdtemp(prefix="jarvis-checks-"))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda app: check(app, output), APPS))
    for message, _ in results:
        print(message)
    return int(any(code != 0 for _, code in results))


if __name__ == "__main__":
    raise SystemExit(main())
