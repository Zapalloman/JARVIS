#!/usr/bin/env python3
"""Build a local, dependency-free navigation index from versioned project text.

No imports of application code, embeddings, network, or private data. The index
is for maintainers; it does not populate Jarvis's personal conversation memory.
Run from any directory with Python 3.11+: python3 scripts/index_project.py.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = {"docs/project-index.md", "docs/project-index.json"}
EXTENSIONS = {".md", ".py", ".ts", ".tsx", ".js", ".mjs", ".sh", ".toml", ".yaml"}


def python_structure(source: str) -> dict:
    tree = ast.parse(source)
    symbols = []

    def visit(node: ast.AST, prefix: str = "") -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + child.name
                symbols.append(
                    {"name": name, "line": child.lineno, "kind": type(child).__name__}
                )
                visit(child, name + ".")
            else:
                visit(child, prefix)

    visit(tree)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add("." * node.level + (node.module or ""))
    return {
        "summary": (ast.get_docstring(tree) or "").split("\n\n")[0],
        "symbols": symbols,
        "imports": sorted(imports),
    }


def markdown_headings(source: str) -> list[dict]:
    headings = []
    fence = None
    for number, line in enumerate(source.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            continue
        match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if fence is None and match:
            headings.append({"level": len(match[1]), "title": match[2], "line": number})
    return headings


def cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def main() -> None:
    # Untracked additions are deliberately excluded until versioned. Existing
    # tracked files are read from the working tree, including local edits.
    tracked = (
        subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
        .decode()
        .split("\0")
    )
    revision = (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    )
    records = []
    for name in sorted(tracked):
        path = ROOT / name
        if not name or name in OUTPUTS or path.suffix not in EXTENSIONS:
            continue
        if name.startswith(("data/", "memory/", "secrets/")) or path.is_symlink():
            continue
        if not path.is_file():
            continue
        source = path.read_text(encoding="utf-8")
        record = {
            "path": name,
            "lines": len(source.splitlines()),
            "sha256": hashlib.sha256(source.encode()).hexdigest(),
        }
        if path.suffix == ".py":
            record.update(python_structure(source))
        elif path.suffix == ".md":
            record["headings"] = markdown_headings(source)
        records.append(record)

    counts = Counter(Path(r["path"]).suffix for r in records)
    payload = {
        "base_revision": revision,
        "scope": "Versioned text in the working tree; excludes private data and index outputs",
        "counts_by_extension": dict(sorted(counts.items())),
        "files": records,
    }
    (ROOT / "docs/project-index.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    out = [
        "# Project navigation index",
        "",
        f"Base revision: `{revision}`. Generated from **{len(records)} versioned text files**.",
        "",
        "Regenerate: `python3 scripts/index_project.py`. Only tracked working-tree files are indexed; "
        "new untracked review artifacts and symlink aliases are excluded. This is navigation metadata, "
        "not a claim of exhaustive behavioral validation. No personal memory is read or modified.",
        "",
        "The [JSON index](project-index.json) contains SHA-256 fingerprints, document headings with "
        "line numbers, and Python symbols/imports for source and tests.",
        "",
        "## Reading order",
        "",
        "1. [Implemented preference memory](memory-preferences.md), [progress](../PROGRESS.md) and [latest handoff](sessions/latest.md): current behavior and validation.",
        "2. [Baseline audit](reviews/2026-09-05-audit.md) and [recovery plan](reviews/2026-09-05-recovery-plan.md): evidence and remaining work.",
        "3. [Architecture](architecture.md), [ADRs](decisions/README.md) and "
        "[distributed plan](plan-24-7-distributed.md): intent; reconcile against code and newer decisions.",
        "4. [Known issues](known-issues.md) and [smoke diary](smoke-test-diary.md): historical reports.",
        "",
        "## Documents",
        "",
        "| Document | Lines | Title |",
        "|---|---:|---|",
    ]
    for record in records:
        if record["path"].endswith(".md"):
            headings = record.get("headings", [])
            title = headings[0]["title"] if headings else "(empty / no heading)"
            name = record["path"]
            out.append(f"| [{name}](../{name}) | {record['lines']} | {cell(title)} |")
    out += [
        "",
        "## Source modules and entry points",
        "",
        "| File | Lines | Purpose / top-level symbols |",
        "|---|---:|---|",
    ]
    for record in records:
        name = record["path"]
        if "/tests/" in name or Path(name).suffix not in {
            ".py",
            ".ts",
            ".tsx",
            ".js",
            ".mjs",
            ".sh",
        }:
            continue
        summary = record.get("summary", "")
        if not summary:
            summary = ", ".join(
                s["name"] for s in record.get("symbols", []) if "." not in s["name"]
            )
        out.append(
            f"| [{name}](../{name}) | {record['lines']} | {cell(summary)[:220]} |"
        )
    tests = Counter(
        r["path"].split("/tests/")[0] for r in records if "/tests/" in r["path"]
    )
    out += [
        "",
        "## Test inventory",
        "",
        "| Application | Indexed test files |",
        "|---|---:|",
    ]
    out.extend(f"| {app} | {count} |" for app, count in sorted(tests.items()))
    out += [
        "",
        "Test file counts include fixtures and package initializers. Test results are recorded "
        "separately in the audit; a file count is not coverage.",
        "",
    ]
    (ROOT / "docs/project-index.md").write_text("\n".join(out), encoding="utf-8")
    print(
        json.dumps(
            {"indexed_files": len(records), "counts": dict(counts)}, sort_keys=True
        )
    )


if __name__ == "__main__":
    main()
