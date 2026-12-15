#!/usr/bin/env python3
"""Delegate a coding task to an OpenCode Go model in an isolated copy of the repo.

The lead (Claude) writes a brief, a cheaper model writes the code, the lead
reviews the patch. Only a compact JSON summary is printed, so the lead never
pays for the worker's exploration.

    opencode_worker.py run   NAME --brief brief.md --allow 'apps/core/**' --check 'uv run pytest -q'
    opencode_worker.py fix   NAME --brief review.md     # same session and copy
    opencode_worker.py apply NAME                       # patch -> working tree, after review
    opencode_worker.py watch [NAME]                     # live view of every worker, Ctrl+C to leave
    opencode_worker.py usage                            # Go allowance left (shared with Jarvis)
    opencode_worker.py clean NAME

Isolation: the copy is made from a commit with ``git archive`` (no history,
.env, data/ or memory/), the owner's global OpenCode config (MCP servers with real
accounts) is not loaded, secrets are dropped from the environment, and tools
and shell commands are whitelisted. Tests the
worker writes still run as this user, so this contains mistakes, not malice.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
ROOT = Path.home() / ".cache" / "jarvis-workers"
USAGE_URL = "https://opencode.ai/inference/go/v1/usage"
DEFAULT_MODEL = "deepseek-v4.1-flash"

# Zero-data-retention models only (ADR D4):
# (monthly USD limit on the Go plan, USD per 1M input, cached input, output).
# One allowance is shared and a run uses cost / limit of it, so the limit matters
# as much as the price. Sources: opencode.ai/go and models.dev, 2026-12-15.
MODELS: dict[str, tuple[float, float, float, float]] = {
    "deepseek-v4-pro": (15, 0.66, 0.022, 1.98),
    "deepseek-v4.1-flash": (100, 0.15, 0.003, 0.6),
    "glm-5.3": (200, 1.4, 0.26, 4.4),
    "glm-5.3-flash": (60, 0.15, 0.03, 0.5),
    "glm-5.4": (15, 1.4, 0.26, 4.4),
    "hy4": (60, 0.834, 0.042, 2.501),
    "hy4-flash": (100, 0.07, 0.003, 0.281),
    "kimi-k3": (15, 3, 0.3, 15),
    "kimi-k3.1-pro": (60, 2, 0.2, 10),
    "mimo-v2.6-flash": (60, 0.14, 0.0028, 0.28),
    "mimo-v2.6-pro": (15, 0.435, 0.003625, 0.87),
    "minimax-m3": (60, 0.3, 0.06, 1.2),
    "minimax-m3.1-flash": (20, 0.15, 0.015, 0.6),
    "minimax-m4": (15, 0.8, 0.05, 3.1),
    "qwen3.7-plus": (60, 0.4, 0.04, 1.6),
    "qwen3.8-flash": (30, 0.15, 0.016, 0.47),
    "qwen3.8-max": (15, 2, 0.25, 6),
    "qwen4-max": (15, 1.5, 0.075, 4.5),
    "step-5": (60, 1, 0.1, 2.7),
}

BASH_ALLOWED = (
    "uv run pytest*",
    "uv run ruff*",
    "uv run mypy*",
    "npx tsc --noEmit*",
    "cd *",
    "ls*",
    "cat *",
    "head *",
    "tail *",
    "wc *",
    "grep *",
    "sed -n *",
    "git diff*",
    "git status*",
)
# Never readable or writable by a worker (macOS sandbox): OpenCode's own path
# rules do not cover shell commands ("cat ~/.zshrc" worked, 2026-12-15).
PRIVATE = (
    str(REPO),
    *(
        str(Path.home() / name)
        for name in (
            ".aws", ".claude", ".claude.json", ".config", ".docker", ".gitconfig", ".gnupg",
            ".netrc", ".npmrc", ".ssh", ".zsh_history", ".zshrc", ".zprofile", ".zshenv",
            "Desktop", "Documents", "Downloads", "Library/Application Support",
            "Library/Keychains", "Library/Mail", "Library/Messages", "Movies", "Music",
            "Pictures", "uni",
        )
    ),
)  # fmt: skip
WORKER_NOTE = """

# Sandbox
Shell is limited to `uv run pytest|ruff|mypy`, read-only commands (ls, cat, grep,
sed -n, git diff) and `cd`. Anything else is denied: do not look for workarounds.
Try ideas in the test file, never in scratch files (you cannot delete them).
Do not touch `opencode.json` and do not commit.
"""
SECRET_ENV = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.IGNORECASE)


def sh(args: list[str], cwd: Path, **kwargs: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, text=True, capture_output=True, **kwargs)


def worker_config() -> dict[str, Any]:
    """Deny by default: file tools plus a whitelisted shell. No MCP, web or subagents."""
    tools = ("read", "edit", "write", "patch", "apply_patch", "glob", "grep", "list", "todowrite")
    shell = {"*": "deny", **dict.fromkeys(BASH_ALLOWED, "allow")}
    return {
        "$schema": "https://opencode.ai/config.json",
        "permission": {
            "*": "deny",
            **dict.fromkeys(tools, "allow"),
            "external_directory": "deny",
            "bash": shell,
        },
    }


def worker_env(job: Path) -> dict[str, str]:
    """No secrets, and an empty OpenCode config home.

    The owner's global config connects MCP servers to real accounts, and
    ``"enabled": false`` in the project config does not turn them off
    (observed 2026-12-15, opencode 2.5.1), so that config is never loaded.
    """
    env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
    config = job / "config"
    config.mkdir(exist_ok=True)
    return {**env, "XDG_CONFIG_HOME": str(config)}


def sandboxed(command: list[str]) -> list[str]:
    """Wrap a command so it cannot read or write the owner's files."""
    if not Path("/usr/bin/sandbox-exec").exists():
        raise SystemExit("opencode_worker needs macOS sandbox-exec")
    rules = " ".join(f'(subpath "{path}")' for path in PRIVATE)
    profile = f"(version 1)(allow default)(deny file-read* file-write* {rules})"
    return ["/usr/bin/sandbox-exec", "-p", profile, *command]


def make_copy(work: Path, base: str) -> None:
    work.mkdir(parents=True)
    archive = subprocess.run(
        ["git", "archive", base], cwd=REPO, check=True, capture_output=True
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(work)], input=archive, check=True)
    (work / "opencode.json").write_text(json.dumps(worker_config(), indent=2))
    for args in (
        ["init", "-q"],
        ["add", "-A"],
        ["-c", "user.name=w", "-c", "user.email=w@localhost", "commit", "-qm", "base"],
    ):
        sh(["git", *args], work, check=True)
    sh(["uv", "sync", "-q", "--extra", "dev", "--extra", "mcp"], work / "apps/core", check=True)


def parse_events(path: Path, model: str) -> dict[str, Any]:
    tokens = {"input": 0, "cached": 0, "output": 0}
    session, final, retries = "", "", 0
    for line in path.read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        session = event.get("sessionID", session)
        part = event.get("part") or {}
        if event.get("type") == "text":
            final = part.get("text", "")
        retries += event.get("type") == "retry"
        used = part.get("tokens")
        if used:
            cache = used.get("cache", {})
            tokens["input"] += used.get("input", 0) + cache.get("write", 0)
            tokens["cached"] += cache.get("read", 0)
            tokens["output"] += used.get("output", 0) + used.get("reasoning", 0)
    out: dict[str, Any] = {"session": session, "retries": retries, "tokens": tokens}
    limit, price_in, price_cached, price_out = MODELS[model]
    usd = (
        tokens["input"] * price_in + tokens["cached"] * price_cached + tokens["output"] * price_out
    ) / 1e6
    out["usd_estimate"] = round(usd, 4)
    out["month_percent_estimate"] = round(100 * usd / limit, 2)
    out["worker_says"] = final[-900:]
    return out


def launch(args: argparse.Namespace, job: Path, state: dict[str, Any]) -> int:
    work, model = job / "repo", state["model"]
    state["rounds"] = state.get("rounds", 0) + 1
    log = job / f"round{state['rounds']}.jsonl"
    command = ["opencode", "run", "--standalone", "--format", "json"]
    command += ["--model", f"opencode-go/{model}"]
    if state.get("session"):
        command += ["--session", state["session"]]
    env = worker_env(job)
    started, timed_out = time.monotonic(), False
    with log.open("w") as out, (job / "stderr.log").open("w") as err:
        proc = subprocess.Popen(
            [*sandboxed(command), args.brief.read_text() + WORKER_NOTE],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            start_new_session=True,
        )
        try:
            proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait()
    seconds = round(time.monotonic() - started)

    sh(["git", "add", "-A"], work, check=True)
    diff = ["git", "diff", "--cached", "--binary", "HEAD", "--", ".", ":!opencode.json"]
    names = sh([*diff[:3], "--name-only", *diff[4:]], work, check=True).stdout.split("\n")
    changed = [n for n in names if n]
    in_scope = [n for n in changed if any(fnmatch.fnmatch(n, p) for p in state["allow"])]
    # Only in-scope files reach the patch; the rest are reported.
    patch = sh([*diff[:6], *in_scope], work, check=True).stdout if in_scope else ""
    (job / "patch.diff").write_text(patch)
    checks = {}
    for check in state["checks"]:
        try:
            done = subprocess.run(
                sandboxed(["/bin/sh", "-c", check]), cwd=work / "apps/core", env=env, text=True,
                capture_output=True, timeout=600,
            )  # fmt: skip
            tail = (done.stdout + done.stderr).strip().splitlines()[-12:]
            checks[check] = "ok" if done.returncode == 0 else tail
        except subprocess.TimeoutExpired:
            checks[check] = "timeout"
    summary = {
        "name": args.name,
        "model": model,
        "round": state["rounds"],
        "seconds": seconds,
        "timed_out": timed_out,
        "exit": proc.returncode,
        **parse_events(log, model),
        "changed": changed,
        "out_of_scope_dropped": [n for n in changed if n not in in_scope],
        "checks": checks,
        "patch": str(job / "patch.diff"),
        "patch_lines": len(patch.splitlines()),
    }
    state["session"] = summary["session"] or state.get("session", "")
    (job / "state.json").write_text(json.dumps(state, indent=2))
    (job / f"summary{state['rounds']}.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    ready = changed and not timed_out and not summary["out_of_scope_dropped"]
    return 0 if ready and all(v == "ok" for v in checks.values()) else 1


def describe(event: dict[str, Any], job: Path) -> str:
    """One line for a worker event, or "" when it is not worth showing."""
    part = event.get("part") or {}
    text = ""
    if event.get("type") == "text":
        text = "💬 " + part.get("text", "")
    elif event.get("type") == "retry":
        text = "⏳ proveedor saturado, reintentando"
    elif event.get("type") == "tool_use":
        state = part.get("state", {})
        given = state.get("input") or {}
        detail = given.get("command") or given.get("path") or given.get("filePath")
        detail = str(detail or given.get("pattern") or "").replace(f"{job / 'repo'}/", "")
        icon = {"read": "📖", "edit": "✏️ ", "write": "📝", "shell": "▶️ "}.get(part["tool"], "🔧")
        failed = "  ✗" if state.get("status") == "error" else ""
        text = f"{icon} {detail}{failed}"
    # Model output must not be able to send control sequences to the terminal.
    return "".join(c for c in " ".join(text.split()) if c.isprintable())[:160]


def watch(name: str | None) -> None:
    """Follow the workers' logs until Ctrl+C. Reads only."""
    seen: dict[Path, int] = {}
    last, waiting = time.monotonic(), False
    print("Siguiendo a los modelos (Ctrl+C para salir, no los detiene)")
    while True:
        news = []
        for log in sorted(ROOT.glob(f"{name or '*'}/round*.jsonl")):
            job, number = log.parent, log.stem.removeprefix("round")
            done = job / f"summary{number}.json"
            if log not in seen:
                seen[log] = 0
                model = json.loads(done.read_text())["model"] if done.exists() else "en curso"
                news.append(f"── {job.name} · ronda {number} · {model}")
            finished = done.exists()
            with log.open() as lines:
                lines.seek(seen[log])
                while (line := lines.readline()).endswith("\n"):
                    seen[log] = lines.tell()
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if shown := describe(event, job):
                        at = time.strftime("%H:%M:%S", time.localtime(event["timestamp"] / 1000))
                        news.append(f"{at} {job.name}  {shown}")
            if finished and done not in seen:
                seen[done] = 1
                result = json.loads(done.read_text())
                passed = sum(v == "ok" for v in result["checks"].values())
                news.append(
                    f"✅ {job.name}: terminó en {result['seconds']} s, "
                    f"{passed}/{len(result['checks'])} verificaciones, "
                    f"{result['month_percent_estimate']} % del mes"
                )
        if news:
            print(("\r\033[K" if waiting else "") + "\n".join(news), flush=True)
            last, waiting = time.monotonic(), False
        elif time.monotonic() - last > 3:
            idle = int(time.monotonic() - last)
            print(f"\r\033[K… sin novedades hace {idle} s", end="", flush=True)
            waiting = True
        time.sleep(1)


def usage() -> dict[str, Any]:
    key = os.environ.get("OPENCODE_API_KEY", "")
    env_file = REPO / ".env"
    if not key and env_file.exists():
        match = re.search(r"^OPENCODE_API_KEY=(.+)$", env_file.read_text(), re.MULTILINE)
        key = match.group(1).strip().strip("\"'") if match else ""
    request = urllib.request.Request(
        USAGE_URL, headers={"Authorization": f"Bearer {key}", "User-Agent": "opencode-worker"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        data: dict[str, Any] = json.load(response)["usage"]
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("run", "fix", "apply", "clean"):
        p = sub.add_parser(command)
        p.add_argument("name")
        if command in ("run", "fix"):
            p.add_argument("--brief", type=Path, required=True)
            p.add_argument("--timeout", type=int, default=900)
        if command == "run":
            p.add_argument("--model", choices=sorted(MODELS), default=DEFAULT_MODEL)
            p.add_argument("--allow", action="append", required=True, help="glob, repeatable")
            p.add_argument("--check", action="append", default=[], help="run from apps/core")
            p.add_argument("--base", default="HEAD")
    sub.add_parser("usage")
    sub.add_parser("watch").add_argument("name", nargs="?")
    args = parser.parse_args()
    if args.command == "watch":
        try:
            watch(args.name)
        except KeyboardInterrupt:
            print()
        return 0
    if args.command == "usage":
        print(json.dumps(usage(), indent=2))
        return 0
    if not re.fullmatch(r"[\w.-]+", args.name) or args.name.startswith("."):
        parser.error("name: letters, digits, '.', '_' and '-' only")
    job = ROOT / args.name
    if args.command == "run":
        if job.exists():
            parser.error(f"{args.name} already exists: use fix, or clean it first")
        make_copy(job / "repo", args.base)
        state = {"model": args.model, "allow": args.allow, "checks": args.check}
        return launch(args, job, state)
    if not job.exists():
        parser.error(f"no such job: {args.name}")
    if args.command == "fix":
        return launch(args, job, json.loads((job / "state.json").read_text()))
    if args.command == "apply":
        done = sh(["git", "apply", "--3way", str(job / "patch.diff")], REPO)
        print((done.stdout + done.stderr).strip() or "applied")
        return done.returncode
    shutil.rmtree(job)
    return 0


if __name__ == "__main__":
    sys.exit(main())
