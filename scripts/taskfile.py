#!/usr/bin/env python3
"""Persistent unattended controller for Tokenshare task repositories."""

from __future__ import annotations

import dataclasses
import datetime as dt
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlparse


class TokenshareError(RuntimeError):
    """A user-actionable controller error."""


@dataclasses.dataclass(frozen=True)
class Task:
    state: str
    title: str
    body: str
    start: int
    end: int


TASK_START = re.compile(
    r"^###\s+<task>\s+\[(Pending|WIP|Done)\]\s+(.+?)\s*$", re.MULTILINE
)
TASK_END = re.compile(r"^###\s+</task>\s*$", re.MULTILINE)
SECTION_FOR_STATE = {
    "Pending": "Pending Tasks",
    "WIP": "WIP Tasks",
    "Done": "Completed Tasks",
}


def log(message: str) -> None:
    stamp = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{stamp}] {message}", file=sys.stderr, flush=True)


def run(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    input_text: str | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        list(args),
        check=False,
        cwd=cwd,
        input=input_text,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    if check and result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise TokenshareError(f"Command failed ({' '.join(args)}): {detail}")
    return result


def read_repo_urls(config: Path) -> list[str]:
    if not config.is_file():
        raise TokenshareError(f"Repository config not found: {config}")
    urls: list[str] = []
    in_fence = False
    for raw_line in config.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if not line or in_fence or line.startswith(("#", "<!--")):
            continue
        urls.append(line)
    if not urls:
        raise TokenshareError(f"No repository URLs configured in {config}")
    if len(urls) != len(set(urls)):
        raise TokenshareError(f"Duplicate repository URL in {config}")
    return urls


def repo_name(url: str) -> str:
    candidate = urlparse(url).path if "://" in url else url.rsplit(":", 1)[-1]
    name = Path(candidate.rstrip("/")).name
    name = name.removesuffix(".git")
    if not name or name in {".", ".."}:
        raise TokenshareError(f"Cannot determine repository name from {url!r}")
    return name


def ensure_clean(repo: Path) -> None:
    dirty = run(["git", "status", "--porcelain"], cwd=repo).stdout.strip()
    if dirty:
        raise TokenshareError(f"Refusing to update dirty checkout {repo}:\n{dirty}")


def sync_repo(url: str, workspace: Path) -> Path:
    destination = workspace / repo_name(url)
    workspace.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if not (destination / ".git").exists():
            raise TokenshareError(
                f"Clone destination exists but is not a Git repo: {destination}"
            )
        ensure_clean(destination)
        configured = run(
            ["git", "remote", "get-url", "origin"], cwd=destination
        ).stdout.strip()
        if configured != url:
            raise TokenshareError(
                f"Origin mismatch for {destination}: configured {configured!r}, expected {url!r}"
            )
        run(["git", "fetch", "--prune", "origin"], cwd=destination)
        run(["git", "pull", "--ff-only"], cwd=destination)
    else:
        result = run(["git", "clone", "--", url, str(destination)], check=False)
        if result.returncode:
            detail = (result.stderr or result.stdout).strip()
            raise TokenshareError(
                f"Cannot access or clone {url!r} with the current user's Git credentials: {detail}"
            )
    return destination


def find_tasklist(repo: Path) -> Path:
    candidates = [
        repo / "tokenshare_tasklist.md",
        repo / "docs" / "tokenshare_tasklist.md",
    ]
    found = [path for path in candidates if path.is_file()]
    if len(found) > 1:
        raise TokenshareError(
            f"Both root and docs tasklists exist in {repo}; keep exactly one"
        )
    if not found:
        raise TokenshareError(
            f"Missing tokenshare_tasklist.md in {repo} (expected repo root or docs/)"
        )
    return found[0]


def section_ranges(text: str) -> dict[str, tuple[int, int]]:
    headings = list(re.finditer(r"^##\s+(.+?)\s*$", text, re.MULTILINE))
    ranges: dict[str, tuple[int, int]] = {}
    for index, heading in enumerate(headings):
        name = heading.group(1)
        if name not in SECTION_FOR_STATE.values():
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        if name in ranges:
            raise TokenshareError("Duplicate queue section")
        ranges[name] = (heading.end(), end)
    missing = [name for name in SECTION_FOR_STATE.values() if name not in ranges]
    if missing:
        raise TokenshareError(f"Tasklist missing section(s): {', '.join(missing)}")
    return ranges


def parse_tasks(text: str) -> list[Task]:
    ranges = section_ranges(text)
    tasks: list[Task] = []
    cursor = 0
    while True:
        start_match = TASK_START.search(text, cursor)
        if not start_match:
            break
        end_match = TASK_END.search(text, start_match.end())
        if not end_match:
            raise TokenshareError(
                f"Task {start_match.group(2)!r} has no closing '### </task>'"
            )
        nested = TASK_START.search(text, start_match.end(), end_match.start())
        if nested:
            raise TokenshareError(f"Nested task block near {start_match.group(2)!r}")
        block_end = end_match.end()
        if block_end < len(text) and text[block_end : block_end + 2] == "\r\n":
            block_end += 2
        elif block_end < len(text) and text[block_end] == "\n":
            block_end += 1
        state = start_match.group(1)
        expected_section = SECTION_FOR_STATE[state]
        section_start, section_end = ranges[expected_section]
        if not (section_start <= start_match.start() < section_end):
            raise TokenshareError(
                f"Task {start_match.group(2)!r} is [{state}] but is not under ## {expected_section}"
            )
        tasks.append(
            Task(
                state=state,
                title=start_match.group(2).strip(),
                body=text[start_match.start() : block_end],
                start=start_match.start(),
                end=block_end,
            )
        )
        cursor = block_end
    return tasks


def transition_task(text: str, task: Task, target_state: str) -> str:
    allowed = {("Pending", "WIP"), ("WIP", "Done")}
    if (task.state, target_state) not in allowed:
        raise TokenshareError(
            f"Invalid task transition: {task.state} -> {target_state}"
        )
    current = text[task.start : task.end]
    if current != task.body:
        raise TokenshareError(
            "Tasklist changed while a task transition was being prepared"
        )
    updated = (
        re.sub(
            rf"\[{re.escape(task.state)}\]",
            f"[{target_state}]",
            current,
            count=1,
        ).strip("\r\n")
        + "\n"
    )
    remaining = text[: task.start] + text[task.end :]
    ranges = section_ranges(remaining)
    _, insertion = ranges[SECTION_FOR_STATE[target_state]]
    prefix = remaining[:insertion].rstrip("\r\n") + "\n"
    suffix = remaining[insertion:].lstrip("\r\n")
    return prefix + updated + ("\n" if suffix else "") + suffix


def write_status(path: Path, task: Task, state: str, note: str = "") -> None:
    if state not in {"implementing", "testing", "complete", "failed"}:
        raise ValueError(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    existing = (
        path.read_text(encoding="utf-8")
        if path.exists()
        else (f"# Tokenshare Task Status\n\n- Task: {task.title}\n")
    )
    entry = f"\n## {now}\n\n- State: {state}\n"
    if note:
        entry += f"- Note: {note.replace(chr(10), ' ')}\n"
    path.write_text(existing + entry, encoding="utf-8")
