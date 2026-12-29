"""Registry of native sessions. Only controller-owned sibling trees can be removed."""

import json
import os
import secrets
import sys
import threading
import time
from pathlib import Path

import agents
import review
import state
from engine import Project, check, git, uid, digest, Error, tree
from sessions import Session, sessions, log
from taskfile import run

guard = threading.RLock()
jobs = {}
locks = {}


def records():
    with state.db() as db:
        return [
            json.loads(row[0])
            for row in db.execute(
                "select value from settings where name like 'workspace:%'"
            )
        ]


def persist(r):
    r["updated"] = int(time.time())
    state.save("workspace:" + r["id"], r)


def common(repo):
    return str(
        Path(
            git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        ).resolve()
    )


def branch(path):
    return git(path, "branch", "--show-current")


def live(r):
    if r["id"] in jobs:
        return True
    if not r.get("pid"):
        return False
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, r["pid"])
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
        return bool(handle) or ctypes.windll.kernel32.GetLastError() != 87
    try:
        os.kill(r["pid"], 0)
    except ProcessLookupError:
        return False
    return True


def owned(r):
    path = Path(r["path"])
    expected = Path(r["repo"]).parent / (".ts-session-" + r["id"])
    check(
        r["isolated"]
        and path == expected
        and not path.is_symlink()
        and path.is_dir()
        and common(path) == r["common"] == common(r["repo"])
        and branch(path) == r["branch"] == "tokenshare-session/" + r["id"]
        and Path(git(path, "rev-parse", "--show-toplevel")).resolve() == path.resolve(),
        "Worktree ownership changed",
    )
    return path


def dirty(path, ignored=False):
    args = ["status", "--porcelain", "--untracked-files=all"]
    if ignored:
        args.append("--ignored=matching")
    return bool(git(path, *args))


def inspect_tree(r):
    path = owned(r)
    target = "refs/heads/" + r["target"]
    tip = git(path, "rev-parse", target)
    head = git(path, "rev-parse", "HEAD")
    changed = git(
        path, "status", "--porcelain", "--ignored=matching", "--untracked-files=all"
    )
    commits = git(path, "log", "--oneline", tip + ".." + head)
    check(not live(r), "Worktree in use")
    return {
        **r,
        "safe": not (changed or commits),
        "changes": changed[:1000],
        "commits": commits[:1000],
        "preview": digest(head + tip + changed + commits),
    }


def archives():
    with guard:
        rows = []
        for r in records():
            if not r["isolated"] or live(r):
                continue
            try:
                rows.append(inspect_tree(r))
            except (Error, OSError) as e:
                rows.append({**r, "blocked": str(e)[:160]})
        return rows


def prune(d):
    with guard:
        r = state.settings("workspace:" + d["id"])
        check(r and not live(r), "Session unavailable or still running")
        preview = inspect_tree(r)
        check(
            preview["preview"] == d["preview"],
            "Worktree changed. Refresh before deleting.",
        )
        force = d.get("force") is True
        check(
            preview["safe"] or force, "Unfinished work requires explicit confirmation"
        )
        path = owned(r)
        head = git(path, "rev-parse", "HEAD")
        git(r["repo"], "worktree", "remove", *(["--force"] if force else []), str(path))
        git(r["repo"], "update-ref", "-d", "refs/heads/" + r["branch"], head)
        forget(r)
        return {}


def forget(r):
    with state.db() as db:
        db.execute("delete from settings where name=?", ("workspace:" + r["id"],))


def reserve(repo, agent):
    repo = Path(repo).resolve()
    key = common(repo)
    target = branch(repo)
    check(target, "Select a named working branch first")
    base = git(repo, "rev-parse", "HEAD")
    ident = uid()
    separate = any(r["common"] == key and live(r) for r in records())
    folder = repo.parent / (".ts-session-" + ident) if separate else repo
    name = "tokenshare-session/" + ident if separate else target
    warning = dirty(repo)
    r = dict(
        id=ident,
        agent=agent,
        repo=str(repo),
        common=key,
        path=str(folder),
        target=target,
        base=base,
        branch=name,
        isolated=separate,
        origin=git(repo, "remote", "get-url", "origin"),
        pid=0,
        warning=(
            "Uncommitted changes in the original checkout are absent."
            if warning and separate
            else "Preserve existing uncommitted changes." if warning else ""
        ),
    )
    if separate:
        git(repo, "worktree", "add", "-b", name, str(folder), base)
    return r


def launch(repo, agent, port, recover=None):
    with guard:
        check(agent in agents.PACKAGES, "Unknown agent")
        check(agents.info(agent)["exe"], "Install " + agent + " first")
        if recover:
            r = state.settings("workspace:" + recover)
            check(r and r["repo"] == repo and not live(r), "Unavailable worktree")
            owned(r)
        else:
            r = reserve(repo, agent)
        key = secrets.token_urlsafe(32)
        persist(r)
        env = dict(
            TS_PYTHON=sys.executable,
            TS_BRIDGE=str(Path(__file__).with_name("bridge.py").resolve()),
            TS_PORT=str(port),
            TS_SESSION_TOKEN=key,
            TS_BRANCH=r["target"],
            TS_WARNING=r["warning"],
        )
        prompt = (
            "Use the tokenshare skill for this session. Read session status with TS_PYTHON and TS_BRIDGE. Wait for my request. "
            + r["warning"]
        )
        args = [agent.lower()]
        if agent == "Pi":
            args = ["pi", "--append-system-prompt", prompt]
        if agent == "Claude":
            args = ["claude", "--append-system-prompt", prompt]
        if agent == "OpenCode":
            args = ["opencode", "--standalone"]
        s = Session(agent, args, r["path"], env_extra=env)
        r.update(pid=s.proc.pid, agent=agent)
        persist(r)
        s.token = key
        s.push = False
        s.review_lock = threading.Lock()
        s.cancel = threading.Event()
        s.workspace = r
        jobs[r["id"]] = s
        threading.Thread(target=retire, args=(s,), daemon=True).start()
        log(agent, "active", r["branch"] + " " + r["warning"])
        return s.info()


def retire(s):
    s.done.wait()
    s.cancel.set()
    with s.review_lock, guard:
        r = s.workspace
        jobs.pop(r["id"], None)
        r["pid"] = 0
        if r["isolated"]:
            persist(r)
        else:
            if r.get("review"):
                state.save("last-review:" + r["repo"], r["review"])
            forget(r)


def require_session(s):
    check(s and hasattr(s, "workspace") and not s.done.is_set(), "Inactive agent")
    r = s.workspace
    check(
        r["repo"] in state.settings("repos").get("paths", []), "Disconnected repository"
    )
    check(
        git(r["repo"], "remote", "get-url", "origin") == r["origin"], "Origin changed"
    )
    return r


def action(s, command, data):
    r = require_session(s)
    if command == "session status":
        return {
            k: r.get(k)
            for k in ("target", "branch", "isolated", "base", "warning", "review")
        }
    if command == "session complete":
        check(s.review_lock.acquire(False), "Review already running")
        try:
            s.cancel.clear()
            return complete(s, r, data)
        except Exception as exc:
            if r.get("review", {}).get("result") == "checking":
                r["review"].update(stage="Blocked", feedback=str(exc)[:500])
                persist(r)
            raise
        finally:
            s.review_lock.release()
    check(command in ("queue list", "queue submit"), "Unsupported command")
    p = Project(r["repo"], state.settings(r["repo"]))
    if command == "queue list":
        return p.list()
    check(isinstance(data, list) and 0 < len(data) <= 100, "Expected a task array")
    results = []
    for task in data:
        try:
            p.submit(task["title"], task["body"], task["id"])
            results.append({"id": task["id"], "submitted": True})
        except (Error, KeyError, TypeError, AttributeError) as exc:
            results.append(
                {
                    "id": task.get("id") if isinstance(task, dict) else None,
                    "error": str(exc)[:300],
                }
            )
    return results


def complete(s, r, d):
    repo = r["repo"]
    cfg = state.settings(repo)
    check(
        cfg.get("trusted") and cfg.get("origin") == r["origin"],
        "Trust this project in Permissions before running tests.",
    )
    path = owned(r) if r["isolated"] else Path(repo)
    request = d["request"]
    criteria = d["criteria"]
    check(
        isinstance(request, str)
        and request.strip()
        and isinstance(criteria, list)
        and criteria
        and all(isinstance(x, str) and x.strip() for x in criteria),
        "Supply the original request and acceptance criteria",
    )
    head = git(path, "rev-parse", "HEAD")
    check(head == d["head"] and branch(path) == r["branch"], "Commit or branch changed")
    previous = r.get("review", {})
    if head in (previous.get("head"), previous.get("commit")) and previous.get(
        "result"
    ) in (
        "verified",
        "merged",
        "revise",
    ):
        return previous
    if previous.get("result") in ("revise", "checking"):
        check(
            previous["criteria"] == criteria and previous["request"] == request,
            "Keep the original criteria across retries",
        )
    if r["isolated"]:
        check(not dirty(path), "Commit only the intended changes before review.")
    check(
        head != r["base"]
        and not run(
            ["git", "merge-base", "--is-ancestor", r["base"], head],
            cwd=path,
            check=False,
        ).returncode,
        "Expected a new commit on this session's branch",
    )
    test = cfg.get("test") or ""
    if not test:
        options = review.detect(repo)
        if len(options) == 1:
            test = options[0]
    info = dict(
        request=request,
        criteria=criteria,
        head=head,
        result="checking",
        iteration=(
            previous.get("iteration", 0) + 1
            if previous.get("result") in ("revise", "checking")
            else 1
        ),
    )

    def progress(stage, detail):
        info["stage"] = stage
        if stage == "evidence":
            info["evidence"] = detail
        r["review"] = info
        persist(r)
        log(s.name, "active", stage + " " + detail)

    def validate():
        require_session(s)
        check(
            not s.cancel.is_set() and state.settings(repo) == cfg,
            "Stopped or permissions changed",
        )
        check(
            branch(repo) == r["target"]
            and branch(path) == r["branch"]
            and git(path, "rev-parse", "HEAD") == head,
            "Branch or candidate changed",
        )
        if r["isolated"]:
            check(
                not dirty(repo) and not dirty(path),
                "Uncommitted changes. Resolve before merging.",
            )
        else:
            files = set(
                git(path, "diff", "--name-only", "-z", r["base"], head).split("\0")
            )
            pending = set(git(path, "diff", "--name-only", "-z", "HEAD").split("\0"))
            check(
                not (files & pending - {""}), "Reviewed files have uncommitted changes."
            )

    progress("Preparing", head)
    with guard:
        lock = locks.setdefault(r["common"], threading.Lock())
    with lock:
        validate()
        tip = git(repo, "rev-parse", "HEAD")
        base = tip if r["isolated"] else r["base"]
        candidate = head
        if r["isolated"]:
            check(
                not run(
                    ["git", "merge-base", "--is-ancestor", r["base"], tip],
                    cwd=repo,
                    check=False,
                ).returncode,
                "Destination history changed. Review the branch before retrying.",
            )
            with tree(repo, tip) as combined:
                git(combined, "merge", "--no-edit", head)
                candidate = git(combined, "rev-parse", "HEAD")
        check(git(repo, "diff", "--name-only", base, candidate), "No changes to verify")
        check(
            not git(
                repo,
                "diff",
                "--name-only",
                base,
                candidate,
                "--",
                "tokenshare_tasklist.md",
                "docs/tokenshare_tasklist.md",
                "docs/status_*.md",
            ),
            "Use the queue helper to modify task metadata.",
        )
        tester = cfg.get("tester") or r["agent"]
        model = review.preferred(
            tester,
            cfg.get("reviewModel", ""),
            d.get("model", "") if tester == r["agent"] else "",
        )
        info.update(tester=tester, model=model or "CLI default")
        feedback = review.verify(
            repo,
            candidate,
            base,
            [request + " — " + x for x in criteria],
            test,
            tester,
            model,
            progress=progress,
            cancelled=lambda: s.cancel.is_set() or s.done.is_set(),
        )
        validate()
        check(
            git(repo, "rev-parse", "HEAD") == tip,
            "Destination moved. Request review again.",
        )
        if feedback:
            info.update(result="revise", feedback=feedback, stage="Needs fixes")
        else:
            if r["isolated"]:
                git(repo, "merge", "--ff-only", candidate)
                git(path, "merge", "--ff-only", candidate)
            r["base"] = candidate
            info.update(
                result="merged" if r["isolated"] else "verified",
                stage="Verified",
                commit=candidate,
                pushed=False,
            )
            persist(r)
            if s.push and not s.cancel.is_set():
                result = run(
                    ["git", "push", "origin", candidate + ":refs/heads/" + r["target"]],
                    cwd=repo,
                    check=False,
                )
                info["pushed"] = not result.returncode
                if result.returncode:
                    info["stage"] = "Push rejected · kept locally"
        progress(info["stage"], candidate)
        return info
