"""Native CLIs and installation steps, always invoked on the controller host."""

import os
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path
from engine import check, executable, limited_env, digest
import state

PACKAGES = {
    "Codex": "@openai/codex",
    "OpenCode": "@opencode/cli",
    "Claude": "@anthropic-ai/claude-code",
    "Pi": "@earendil-works/pi-coding-agent",
}
SOURCE = Path(__file__).resolve().parents[1] / "skills/tokenshare/SKILL.md"


def activate():
    prefix = state.HOME / "tools"
    install_dir = prefix if os.name == "nt" else prefix / "bin"
    os.environ["PATH"] = os.pathsep.join(
        dict.fromkeys(
            [
                str(install_dir),
                str(Path.home() / ".local/bin"),
                *os.environ["PATH"].split(os.pathsep),
            ]
        )
    )


def destination(agent):
    root = Path.home() / (".claude" if agent == "Claude" else ".agents")
    legacy = (
        Path(os.getenv("CODEX_HOME", Path.home() / ".codex"))
        / "skills/tokenshare/SKILL.md"
    )
    if agent == "Codex" and legacy.exists():
        return legacy
    return root / "skills/tokenshare/SKILL.md"


def info(agent, probe=False):
    check(agent in PACKAGES, "Unknown agent")
    file = destination(agent)
    exe = shutil.which(agent.lower())
    result = dict(
        agent=agent,
        exe=exe,
        skill=(
            "Missing"
            if not file.exists()
            else "Current" if file.read_bytes() == SOURCE.read_bytes() else "Update"
        ),
        destination=str(file),
        login="Unknown",
    )
    if not exe or not probe:
        return result

    def run(args):
        return subprocess.run(
            executable([agent.lower(), *args]),
            cwd=Path.home(),
            timeout=15,
            stdin=subprocess.DEVNULL,
            env=limited_env(),
            capture_output=True,
            text=True,
            errors="replace",
        )

    try:
        version = run(["--version"])
        check(version.returncode == 0, "CLI failed its version check")
        result["version"] = (version.stdout or version.stderr).strip()[:80]
        if agent != "Pi":
            proc = run(
                ["login", "status"]
                if agent == "Codex"
                else ["auth", "status" if agent == "Claude" else "list"]
            )
            if agent == "OpenCode":
                result["login"] = (
                    "Account saved" if "stored" in proc.stdout else "Check provider"
                )
            else:
                result["login"] = "Signed in" if not proc.returncode else "Sign in"
        else:
            result["login"] = (
                "Ready"
                if run(["auth", "check", "--no-refresh"]).returncode == 0
                else "Use /login"
            )
    except (OSError, subprocess.TimeoutExpired, RuntimeError):
        result["login"] = "Check CLI"
    return result


def setup(agent, step):
    data = info(agent)
    if step == "skill":
        file = destination(agent)
        check(
            not file.is_symlink() and not file.parent.is_symlink(),
            "Choose a non-linked skill directory",
        )
        file.parent.mkdir(parents=True, exist_ok=True)
        if file.exists() and data["skill"] != "Current":
            backup = file.with_name("SKILL." + digest(file.read_text())[:12] + ".bak")
            if not backup.exists():
                shutil.copy2(file, backup)
        with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as f:
            f.write(SOURCE.read_bytes())
        os.replace(f.name, file)
    elif step == "install":
        check(not data["exe"], "Agent already installed")
        if os.name == "nt" and agent == "OpenCode":
            webbrowser.open("https://opencode.ai/download")
            return {
                "message": "Install the Windows CLI from the official download, then refresh."
            }
        if agent == "Pi":
            check(shutil.which("node"), "Install Node 22.19 or newer first.")
            version = subprocess.run(
                ["node", "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                env=limited_env(),
            )
            check(
                tuple(map(int, version.stdout.strip().lstrip("v").split(".")[:2]))
                >= (22, 19),
                "Pi needs Node 22.19 or newer.",
            )
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        check(npm, "Install Node.js with npm, then restart Tokenshare.")
        state.HOME.mkdir(mode=0o700, exist_ok=True, parents=True)
        proc = subprocess.run(
            [
                npm,
                "install",
                "--global",
                "--prefix",
                str(state.HOME / "tools"),
                "--no-audit",
                "--no-fund",
                PACKAGES[agent],
            ],
            env=limited_env(),
            cwd=state.HOME,
            capture_output=True,
            timeout=420,
        )
        check(
            proc.returncode == 0 and shutil.which(agent.lower()),
            "Installation failed. Check Node version, network and disk space.",
        )
    elif step == "login":
        argv = executable(
            {
                "Codex": ["codex", "login"],
                "OpenCode": ["opencode", "auth", "login"],
                "Claude": ["claude", "auth", "login"],
                "Pi": ["pi"],
            }[agent]
        )
        opts = dict(cwd=Path.home(), env=limited_env())
        if os.name == "nt":
            subprocess.Popen(argv, creationflags=subprocess.CREATE_NEW_CONSOLE, **opts)
        elif sys.platform == "darwin":
            import shlex
            import json

            subprocess.Popen(
                [
                    "osascript",
                    "-e",
                    'tell application "Terminal" to do script '
                    + json.dumps(shlex.join(argv)),
                ],
                **opts
            )
        else:
            terminal = shutil.which("x-terminal-emulator") or shutil.which("xterm")
            check(terminal, "Open a local terminal to sign in.")
            subprocess.Popen([terminal, "-e", *argv], **opts)
        return {
            "message": "Complete sign-in in the local terminal"
            + (" with /login" if agent == "Pi" else "")
            + ", then refresh."
        }
    elif step == "probe":
        from review import reviewer_command

        with tempfile.TemporaryDirectory() as folder:
            args = reviewer_command(agent, "", "Reply only READY. Do not use tools.")
            if agent == "Codex":
                args.insert(2, "--skip-git-repo-check")
            result = subprocess.run(
                executable(args),
                env=limited_env(),
                input="",
                cwd=folder,
                capture_output=True,
                timeout=120,
            )
            check(
                not result.returncode and b"READY" in result.stdout,
                "Model test failed. Check sign-in and model access.",
            )
        return {"message": agent + " returned READY."}
    else:
        check(False, "Unknown setup action")
    return info(agent, True)
