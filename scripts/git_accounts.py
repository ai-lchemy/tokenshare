"""Browser sign-in through Git Credential Manager. Only return connection state."""

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from engine import check, limited_env
import state

HOSTS = {"GitHub": "github.com", "GitLab": "gitlab.com", "Bitbucket": "bitbucket.org"}
lock = threading.Lock()


def helper():
    return shutil.which("git-credential-manager") or next(
        (
            str(p)
            for p in (
                Path.home() / ".local/bin/git-credential-manager",
                Path(os.environ.get("ProgramFiles", "C:/Program Files"))
                / "Git/mingw64/bin/git-credential-manager.exe",
            )
            if p.is_file()
        ),
        None,
    )


def environment():
    env = limited_env()
    env.update(
        GCM_GITHUB_AUTHMODES="browser",
        GCM_GITLAB_AUTHMODES="browser",
        GCM_BITBUCKET_AUTHMODES="oauth",
    )
    if sys.platform.startswith("linux") and not env.get("GCM_CREDENTIAL_STORE"):
        env.update(
            GCM_CREDENTIAL_STORE="cache", GCM_CREDENTIAL_CACHE_OPTIONS="--timeout 28800"
        )
    return env


def configure_process():
    """Set host-specific helpers only in Tokenshare processes that opted in."""
    exe = helper()
    if not exe:
        return
    parent = str(Path(exe).parent)
    if parent not in os.environ["PATH"].split(os.pathsep):
        os.environ["PATH"] = parent + os.pathsep + os.environ["PATH"]
    count = int(os.getenv("GIT_CONFIG_COUNT", "0"))
    for host in HOSTS.values():
        if not state.settings("oauth:" + host).get("enabled"):
            continue
        key = "credential.https://" + host + ".helper"
        if any(os.getenv("GIT_CONFIG_KEY_" + str(i)) == key for i in range(count)):
            continue
        for value in ("", "manager"):
            os.environ["GIT_CONFIG_KEY_" + str(count)] = (
                "credential.https://" + host + ".helper"
            )
            os.environ["GIT_CONFIG_VALUE_" + str(count)] = value
            count += 1
    os.environ["GIT_CONFIG_COUNT"] = str(count)
    if any(state.settings("oauth:" + h).get("enabled") for h in HOSTS.values()):
        for k, value in environment().items():
            if k.startswith("GCM_"):
                os.environ[k] = value
        os.environ["GIT_TERMINAL_PROMPT"] = "0"
        os.environ["GCM_INTERACTIVE"] = "false"


def credential(host, interactive):
    exe = helper()
    check(exe and host in HOSTS.values(), "Install Git Credential Manager first")
    env = environment()
    env.update(
        GCM_INTERACTIVE="true" if interactive else "false", GIT_TERMINAL_PROMPT="0"
    )
    # Keep helper output private. Never include credential protocol data in errors.
    try:
        proc = subprocess.run(
            [exe, "get"],
            input=("protocol=https\nhost=" + host + "\n\n").encode(),
            capture_output=True,
            env=env,
            cwd=Path.home(),
            timeout=210 if interactive else 8,
        )
        if proc.returncode or not any(
            line.startswith(b"password=") and len(line) > 9
            for line in proc.stdout.splitlines()
        ):
            return False
        if interactive:
            result = subprocess.run(
                [exe, "store"],
                input=("protocol=https\nhost=" + host + "\n").encode() + proc.stdout,
                capture_output=True,
                cwd=Path.home(),
                env=env,
                timeout=15,
            )
            return result.returncode == 0
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False


def connect(provider):
    check(provider in HOSTS, "Unsupported Git provider")
    host = HOSTS[provider]
    check(lock.acquire(False), "Another Git login is already in progress")
    try:
        check(
            credential(host, True),
            "Sign-in did not complete. Check the browser on the controller computer and retry.",
        )
        check(
            credential(host, False),
            "Git could not retrieve the saved login. Check Credential Manager storage.",
        )
        if not state.settings("oauth:" + host).get("enabled"):
            state.save("oauth:" + host, {"enabled": True})
            configure_process()
        return {"connected": True}
    finally:
        lock.release()


def accounts():
    available = bool(helper())
    return {
        "available": available,
        "temporary": environment().get("GCM_CREDENTIAL_STORE") == "cache",
        "providers": [
            {
                "provider": name,
                "host": host,
                "connected": bool(
                    available
                    and state.settings("oauth:" + host).get("enabled")
                    and credential(host, False)
                ),
            }
            for name, host in HOSTS.items()
        ],
    }


def identity(path, data):
    if "email" in data:
        email = data["email"].strip()
        name = data["name"].strip()
        check(
            name and "@" in email and not any(x in name + email for x in "\n\r<>\x00"),
            "Enter a valid Git name and email",
        )
        for key, val in [("user.name", name), ("user.email", email)]:
            subprocess.run(
                ["git", "config", "--local", key, val],
                cwd=path,
                check=True,
                capture_output=True,
            )

    def read(key):
        return subprocess.run(
            ["git", "config", "--get", key], cwd=path, capture_output=True, text=True
        ).stdout.strip()

    return {"name": read("user.name"), "email": read("user.email")}
