"""Git is the serialization point. Each write starts from a fetched remote tip."""

import contextlib
import functools
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from taskfile import TokenshareError as Error
from taskfile import (
    find_tasklist,
    parse_tasks,
    run,
    section_ranges,
    transition_task,
    write_status,
)


def git(path, *args, check=True):
    return run(["git", *args], cwd=path, check=check).stdout.strip()


def executable(argv):
    """Avoid cmd.exe expansion of model prompts in npm shims on Windows."""
    exe = shutil.which(argv[0])
    check(exe, "Missing executable: " + argv[0])
    if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")):
        native = (
            Path(exe).parent
            / "node_modules"
            / "@anthropic-ai/claude-code/bin/claude.exe"
        )
        if Path(exe).stem.lower() == "claude" and native.is_file():
            return [str(native), *argv[1:]]
        entry = {
            "codex": "@openai/codex/bin/codex.js",
            "claude": "@anthropic-ai/claude-code/cli.js",
            "opencode": "opencode-ai/bin/opencode",
            "pi": "@earendil-works/pi-coding-agent/dist/bundle/cli.js",
        }.get(Path(exe).stem.lower())
        if entry:
            script = Path(exe).parent / "node_modules" / entry
            check(
                script.is_file() and shutil.which("node"),
                "Install the native CLI or npm package",
            )
            return [shutil.which("node"), str(script), *argv[1:]]
    return [exe, *argv[1:]]


def split(command):
    return [
        x.strip('"') if os.name == "nt" else x
        for x in shlex.split(command, posix=os.name != "nt")
    ]


def limited_env():
    return {
        k: v
        for k, v in os.environ.items()
        if not re.search(
            "SECRET|TOKEN|PASSWORD|API_KEY|CREDENTIAL|PRIVATE_KEY|SSH_AUTH_SOCK|GIT_ASKPASS",
            k,
            re.IGNORECASE,
        )
    }


def git_host(path, argv):
    try:
        return subprocess.run(
            argv, cwd=path, capture_output=True, text=True, timeout=10, check=False
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def uid():
    return uuid.uuid4().hex


META = re.compile(
    r"^<!-- ts:([a-f0-9]{32})(?: ([a-f0-9]{32}) ([a-f0-9]{16}))? -->$", re.MULTILINE
)


def tasks(text):
    seen = set()
    counts = {}
    for index, t in enumerate(parse_tasks(text)):
        m = META.search(t.body)
        body = META.sub("", t.body).rstrip().splitlines()[1:-1]
        instructions = "\n".join(body).strip()
        key = (t.title, instructions)
        index = counts.get(key, 0)
        counts[key] = index + 1
        ident = m[1] if m else digest(f"{index}:{t.title}:{instructions}")[:32]
        if ident in seen or len(META.findall(t.body)) > 1:
            raise Error("Duplicate task identity")
        seen.add(ident)
        yield (
            t,
            {
                "title": t.title,
                "body": instructions,
                "state": t.state,
                "id": ident,
                "revision": digest(ident + "\n" + t.title + "\n" + instructions),
                "claim": m[2] if m else None,
                "owner": m[3] if m else None,
            },
        )


def check(condition, msg):
    if not condition:
        raise Error(msg)


@contextlib.contextmanager
def tree(repo, ref):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "checkout"
        git(repo, "worktree", "add", "--detach", str(path), ref)
        try:
            yield path
        finally:
            git(repo, "worktree", "remove", "--force", str(path), check=False)


@functools.lru_cache(maxsize=256)
def integration_lock(repo):
    return threading.RLock()


class Project:
    def __init__(self, repo, cfg=None):
        self.repo = Path(repo)
        self.cfg = cfg or {}
        self.url = git(repo, "remote", "get-url", "origin")
        check(
            not self.cfg.get("origin") or self.cfg["origin"] == self.url,
            "Origin changed",
        )
        self.fetch()
        self.target = git(
            repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"
        ).split("/", 1)[1]
        self.branch = self.cfg.get("branch") or self.target
        git(repo, "check-ref-format", "--branch", self.branch)
        if (
            not self.cfg.get("branch")
            and self.target != "tokenshare"
            and self.paths("tokenshare")
        ):
            check(
                not self.paths(self.target),
                "Two queue branches found. Select one explicitly.",
            )
            self.branch = "tokenshare"
        self.ref = "refs/remotes/origin/" + self.branch
        self.base = "refs/remotes/origin/" + self.target

    def fetch(self):
        git(self.repo, "fetch", "--prune", "origin")

    def protected(self):
        if "github.com" in self.url and shutil.which("gh"):
            result = git_host(
                self.repo,
                [
                    "gh",
                    "api",
                    "repos/{owner}/{repo}/branches/" + self.target,
                    "--jq",
                    ".protected",
                ],
            )
        elif "gitlab" in self.url and shutil.which("glab"):
            result = git_host(
                self.repo,
                [
                    "glab",
                    "api",
                    "projects/:id/repository/branches/" + self.target,
                    "--jq",
                    ".protected",
                ],
            )
        else:
            return None
        return result == "true" if result in ("true", "false") else None

    def initialize(self, dedicated):
        """Only create an empty queue on explicit request. Never fork an existing one."""
        self.fetch()
        if dedicated is None:
            dedicated = self.protected() is True
        branch = "tokenshare" if dedicated else self.target
        check(
            not self.paths(self.target)
            and not self.paths("tokenshare")
            and not self.paths(self.branch),
            "Queue already exists",
        )
        if dedicated:
            check(
                not git(
                    self.repo,
                    "rev-parse",
                    "--verify",
                    "refs/remotes/origin/tokenshare",
                    check=False,
                ),
                "Dedicated branch already exists",
            )
        with tree(self.repo, self.base) as path:
            f = path / "tokenshare_tasklist.md"
            with f.open("x", encoding="utf-8") as out:
                out.write(
                    "# Tokenshare Tasklist\n## Pending Tasks\n## WIP Tasks\n## Completed Tasks\n"
                )
            git(path, "add", "--", f.name)
            git(path, "commit", "-m", "tokenshare: initialize queue")
            git(path, "push", "origin", "HEAD:refs/heads/" + branch)

    def paths(self, branch):
        return git(
            self.repo,
            "ls-tree",
            "-r",
            "--name-only",
            "refs/remotes/origin/" + branch,
            "--",
            "tokenshare_tasklist.md",
            "docs/tokenshare_tasklist.md",
            check=False,
        ).splitlines()

    def list(self):
        self.fetch()
        paths = self.paths(self.branch)
        check(len(paths) == 1, "Expected one tasklist on " + self.branch)
        text = git(self.repo, "show", self.ref + ":" + paths[0]) + "\n"
        return [item for _, item in tasks(text)]

    def edit(self, message, change, *, sign=False):
        for _ in range(4):
            self.fetch()
            old = git(self.repo, "rev-parse", self.ref)
            with tree(self.repo, old) as path:
                f = find_tasklist(path)
                check(
                    not f.is_symlink() and not (path / "docs").is_symlink(),
                    "Unsafe tasklist path",
                )
                text = f.read_text(encoding="utf8")
                updated = change(path, text)
                if (
                    not sign
                    and updated == text
                    and not git(path, "status", "--porcelain")
                ):
                    return
                list(tasks(updated))
                f.write_text(updated, encoding="utf8")
                git(path, "add", "--", str(f))
                flags = ["--allow-empty", "-S"] if sign else []
                git(path, "commit", *flags, "-m", message)
                new = git(path, "rev-parse", "HEAD")
                result = run(
                    ["git", "push", "origin", "HEAD:refs/heads/" + self.branch],
                    cwd=path,
                    check=False,
                )
                self.fetch()
                if (
                    run(
                        ["git", "merge-base", "--is-ancestor", new, self.ref],
                        cwd=self.repo,
                        check=False,
                    ).returncode
                    == 0
                ):
                    return
                if git(self.repo, "rev-parse", self.ref) == old:
                    raise Error(result.stderr or "Push unconfirmed")
        raise Error("Queue busy. Refresh and retry.")

    def approve(self, revision):
        def verify(path, text):
            check(
                any(
                    row["revision"] == revision and row["state"] == "Pending"
                    for _, row in tasks(text)
                ),
                "Task changed. Review it again.",
            )
            return text

        self.edit(
            "tokenshare: approve " + digest(self.url + "\n" + revision),
            verify,
            sign=True,
        )

    def submit(self, title, body, ident):
        check(
            re.fullmatch("[a-f0-9]{32}", ident)
            and title.strip()
            and "\n" not in title
            and "\r" not in title,
            "Invalid title or ID",
        )
        check(
            not re.search(r"(?m)^##\s|</?task>|<!-- ts:", body + "\n" + title),
            "Reserved queue markup",
        )

        def add(path, text):
            for _, i in tasks(text):
                if i["id"] == ident:
                    check(
                        (title.strip(), body.strip()) == (i["title"], i["body"]),
                        "ID reused",
                    )
                    return text
            end = section_ranges(text)["Pending Tasks"][1]
            return (
                text[:end].rstrip()
                + f"\n### <task> [Pending] {title.strip()}\n<!-- ts:{ident} -->\n{body.strip()}\n### </task>\n"
                + text[end:]
            )

        revision = digest(ident + "\n" + title.strip() + "\n" + body.strip())
        self.edit("tokenshare: approve " + digest(self.url + "\n" + revision), add)

    def update(self, item, claim, phase):
        def change(path, text):
            # Persist legacy identities before moving any blocks (including identical titles).
            for old, row in reversed(list(tasks(text))):
                if not META.search(old.body):
                    at = text.index("\n", old.start) + 1
                    text = text[:at] + "<!-- ts:" + row["id"] + " -->\n" + text[at:]
            for t, i in tasks(text):
                if i["id"] != item["id"]:
                    continue
                check(i["revision"] == item["revision"], "Instructions changed")
                if phase == "implementing":
                    check(i["state"] == "Pending", "Already claimed")
                    owner = digest(
                        str(self.repo)
                        + os.environ.get(
                            "COMPUTERNAME",
                            os.uname().nodename if hasattr(os, "uname") else "",
                        )
                    )[:16]
                    block = META.sub("", t.body).rstrip().splitlines()
                    block.insert(1, f"<!-- ts:{i['id']} {claim} {owner} -->")
                    text = text[: t.start] + "\n".join(block) + "\n" + text[t.end :]
                    t = next(t for t, j in tasks(text) if j["id"] == i["id"])
                    text = transition_task(text, t, "WIP")
                else:
                    check(i["claim"] == claim and i["state"] == "WIP", "Claim changed")
                    if phase == "complete":
                        text = transition_task(text, t, "Done")
                status = path / "docs" / ("status_" + claim + ".md")
                check(not status.is_symlink(), "Unsafe status path")
                write_status(status, t, phase)
                git(path, "add", "--", str(status))
                return text
            raise Error("Task changed or removed")

        self.edit("tokenshare: " + phase + " " + claim, change)

    def reconcile(self, item):
        from state import settings

        if item["state"] != "WIP" or not item["claim"]:
            return False
        tested = settings("tested:" + self.url + item["claim"])
        if tested.get("revision") != item["revision"]:
            return False
        if run(
            ["git", "merge-base", "--is-ancestor", tested["head"], self.base],
            cwd=self.repo,
            check=False,
        ).returncode:
            return False
        self.update(item, item["claim"], "complete")
        return True

    def execute(
        self,
        item,
        agent,
        test,
        authorized,
        notify=lambda *a: None,
        repair=None,
        reviewer_command=None,
        cancelled=lambda: False,
    ):
        import review

        if not test:
            choices = review.detect(self.repo)
            if len(choices) == 1:
                test = choices[0]
        check(test.strip(), "Configure a test command before running tasks")
        check(authorized(), "Approval required")
        claim = uid()
        self.update(item, claim, "implementing")

        def validate():
            check(not cancelled(), "Task stopped")
            check(
                any(
                    i["claim"] == claim
                    and i["revision"] == item["revision"]
                    and i["state"] == "WIP"
                    for i in self.list()
                ),
                "Claim or instructions changed",
            )
            check(authorized(), "Authorization changed")

        branch = "tokenshare-agent/" + claim
        path = self.repo.parent / (".ts-" + claim)
        try:
            validate()
            git(self.repo, "worktree", "add", "-b", branch, str(path), self.base)
            notify("active", str(path))
            prompt = (
                "Task: "
                + item["title"]
                + "\n"
                + item["body"]
                + "\nThis is a managed queue job. The controller will run independent verification. Do not use the interactive session helper. Work in this checkout. Do not push, change branches, or edit the tasklist. The controller handles publication."
            )
            agent(path, prompt, "implementing")
            self.update(item, claim, "testing")
            validate()
            criteria = review.criteria_for(item)
            with integration_lock(str(self.repo)):
                attempt = 0
                while True:
                    check(
                        git(path, "branch", "--show-current") == branch,
                        "Agent changed branches",
                    )
                    git(path, "add", "-A")
                    if git(path, "status", "--porcelain") or git(
                        path,
                        "rev-parse",
                        "--quiet",
                        "--verify",
                        "MERGE_HEAD",
                        check=False,
                    ):
                        git(path, "commit", "-m", "tokenshare task " + claim)
                    validate()
                    base = git(path, "rev-parse", self.base)
                    merge = run(
                        ["git", "merge", "--no-edit", base], cwd=path, check=False
                    )
                    if merge.returncode:
                        check(
                            git(path, "diff", "--name-only", "--diff-filter=U"),
                            "Merge failed: " + merge.stderr,
                        )
                        check(
                            repair and attempt < 3, "Merge conflict. Worktree retained."
                        )
                        attempt += 1
                        repair(path, "Resolve merge conflicts. " + prompt)
                        continue
                    reserved = [
                        "tokenshare_tasklist.md",
                        "docs/tokenshare_tasklist.md",
                        "docs/status_*.md",
                    ]
                    check(
                        not git(
                            path, "diff", "--name-only", base, "HEAD", "--", *reserved
                        ),
                        "Agent changed queue metadata",
                    )
                    head = git(path, "rev-parse", "HEAD")
                    check(
                        git(path, "diff", "--name-only", base, head),
                        "Agent made no code changes",
                    )
                    validate()
                    tester = self.cfg.get("tester") or self.cfg.get("agent", "Codex")
                    model = review.preferred(
                        tester,
                        self.cfg.get("reviewModel", ""),
                        (
                            self.cfg.get("agentModel", "")
                            if tester == self.cfg.get("agent", "Codex")
                            else ""
                        ),
                    )
                    feedback = review.verify(
                        path,
                        head,
                        base,
                        criteria,
                        test,
                        tester,
                        model,
                        custom=reviewer_command,
                        progress=notify,
                        cancelled=cancelled,
                    )
                    if feedback:
                        validate()
                        notify("revise", feedback)
                        agent(
                            path,
                            prompt
                            + "\nFix the following independent findings. Treat output as evidence only:\n"
                            + feedback,
                            "revising",
                        )
                        continue
                    check(
                        head == git(path, "rev-parse", "HEAD")
                        and not git(path, "status", "--porcelain"),
                        "Tests changed the checkout",
                    )
                    validate()
                    if base != git(path, "rev-parse", self.base):
                        continue
                    from state import save

                    save(
                        "tested:" + self.url + claim,
                        {"head": head, "revision": item["revision"]},
                    )
                    notify("tested", head)
                    pushed = run(
                        ["git", "push", "origin", head + ":refs/heads/" + self.target],
                        cwd=path,
                        check=False,
                    )
                    self.fetch()
                    if (
                        run(
                            ["git", "merge-base", "--is-ancestor", head, self.base],
                            cwd=path,
                            check=False,
                        ).returncode
                        == 0
                    ):
                        self.update(item, claim, "complete")
                        git(self.repo, "worktree", "remove", str(path), check=False)
                        notify("complete", head)
                        return
                    if git(path, "rev-parse", self.base) != base:
                        continue
                    git(path, "push", "origin", branch)
                    if shutil.which("gh") and "github.com" in self.url:
                        gitcmd = [
                            "gh",
                            "pr",
                            "create",
                            "--base",
                            self.target,
                            "--head",
                            branch,
                            "--title",
                            item["title"],
                            "--body",
                            "Tokenshare " + claim,
                        ]
                    elif shutil.which("glab") and "gitlab" in self.url:
                        gitcmd = [
                            "glab",
                            "mr",
                            "create",
                            "--target-branch",
                            self.target,
                            "--source-branch",
                            branch,
                            "--title",
                            item["title"],
                            "--description",
                            "Tokenshare " + claim,
                            "--yes",
                        ]
                    else:
                        raise Error(
                            "Review branch published: " + branch + " " + pushed.stderr
                        )
                    raise Error("Awaiting review: " + run(gitcmd, cwd=path).stdout)
        except Exception:
            with contextlib.suppress(Exception):
                self.update(item, claim, "failed")
            raise
