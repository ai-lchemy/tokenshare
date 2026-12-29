#!/usr/bin/env python3
"""Tokenshare CLI and browser service."""

import argparse
import os
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import Project
from taskfile import (  # noqa: F401
    TokenshareError,
    find_tasklist,
    log,
    parse_tasks,
    read_repo_urls,
    repo_name,
    run,
    section_ranges,
    sync_repo,
    transition_task,
)


def build_parser() -> argparse.ArgumentParser:
    project_root = Path(__file__).resolve().parents[1]
    checkout_config = project_root / "config" / "task_repos.md"
    installed_config = Path.home() / ".config" / "tokenshare" / "task_repos.md"
    default_config = installed_config if installed_config.is_file() else checkout_config
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.environ.get("TOKENSHARE_CONFIG", default_config)),
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path(
            os.environ.get("TOKENSHARE_WORKSPACE", Path.home() / "tokenshare-dev")
        ),
    )
    parser.add_argument(
        "--agent-command",
        default=os.environ.get(
            "TOKENSHARE_AGENT_COMMAND", "codex exec --sandbox workspace-write -"
        ),
    )
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=float(os.environ.get("TOKENSHARE_POLL_SECONDS", "60")),
    )
    parser.add_argument(
        "--once", action="store_true", help="Drain current Pending tasks and exit"
    )
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--web", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--approve-current",
        action="store_true",
        help="Trust these repos and approve only the currently pending revisions",
    )
    parser.add_argument(
        "--test-command", default=os.getenv("TOKENSHARE_TEST_COMMAND", "")
    )
    parser.add_argument(
        "--reviewer-command",
        help="Fresh reviewer process reading a prompt on stdin and returning JSON evidence",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("queue", "session"):
        import bridge

        bridge.main(argv)
        return 0
    import agents

    agents.activate()
    import git_accounts

    git_accounts.configure_process()
    args = build_parser().parse_args(argv)
    if args.web:
        from service import serve

        serve(args)
        return 0
    if args.poll_seconds <= 0:
        raise TokenshareError("--poll-seconds must be greater than zero")
    urls = read_repo_urls(args.config.expanduser().resolve())
    names = [repo_name(url) for url in urls]
    if len(names) != len(set(names)):
        raise TokenshareError(
            "Configured repositories must have unique repository names"
        )

    while True:
        repos = [sync_repo(url, args.workspace.expanduser().resolve()) for url in urls]
        from state import allowed, settings

        completed = 0
        for repo in repos:
            cfg = settings(str(repo))
            project = Project(repo, cfg)
            for item in project.list():
                if item["state"] != "Pending":
                    project.reconcile(item)
                    continue
                if not args.approve_current and not allowed(project, item):
                    log("Waiting for approval: " + item["title"])
                    continue

                def execute(path, prompt, phase):

                    from engine import executable, limited_env, split

                    subprocess.run(
                        executable(split(args.agent_command)),
                        cwd=path,
                        input=prompt,
                        text=True,
                        env=limited_env(),
                        check=True,
                    )

                project.execute(
                    item,
                    execute,
                    args.test_command or cfg.get("test", ""),
                    lambda project=project, item=item: (
                        args.approve_current or allowed(project, item)
                    ),
                    reviewer_command=args.reviewer_command,
                )
                completed += 1
            if project.branch == project.target:
                run(["git", "pull", "--ff-only"], cwd=repo)
        args.approve_current = False
        if args.once:
            return 0
        if not completed:
            log(f"No Pending tasks; checking again in {args.poll_seconds:g} seconds")
        time.sleep(args.poll_seconds)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (TokenshareError, OSError, subprocess.SubprocessError) as exc:
        log(f"ERROR: {exc}")
        raise SystemExit(1)
