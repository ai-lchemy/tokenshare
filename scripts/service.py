"""Loopback-only controller. The optional inference server is a separate application."""

import secrets
import shutil
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

import models
import uvicorn
from engine import Error, Project, check, git
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sessions import Session, events, log, sessions
from state import allowed, save, settings
from taskfile import read_repo_urls, sync_repo

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
secret = secrets.token_urlsafe(32)
origin = ""
lock = threading.RLock()
active = set()
root = Path(__file__).resolve().parents[1]
shells = {
    "PowerShell": ["pwsh" if shutil.which("pwsh") else "powershell", "-NoLogo"],
    "Bash": ["bash"],
    "Codex": ["codex"],
    "Claude": ["claude"],
    "OpenCode": ["opencode"],
}


@app.middleware("http")
async def secure(r: Request, next_call):
    if (
        "http://" + r.headers.get("host", "") != origin
        or r.headers.get("origin", origin) != origin
    ):
        return JSONResponse({"error": "Invalid origin"}, 403)
    if (
        r.url.path.startswith("/api")
        and r.headers.get("authorization") != "Bearer " + secret
    ):
        return JSONResponse(
            {"error": "Open the link printed by the local controller"}, 401
        )
    response = await next_call(r)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' "
        + origin.replace("http:", "ws:")
        + "; frame-ancestors 'none'; object-src 'none'"
    )
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.websocket("/terminal/{sid}")
async def terminal(ws: WebSocket, sid: str):
    if (
        ws.headers.get("origin") != origin
        or "http://" + ws.headers.get("host", "") != origin
        or sid not in sessions
    ):
        return await ws.close()
    await ws.accept()
    import asyncio

    if await asyncio.wait_for(ws.receive_text(), 5) != secret:
        return await ws.close()
    await sessions[sid].attach(ws)


def repos():
    return settings("repos").get("paths", [])


def config(path):
    return settings(str(path))


def public_state():
    return {
        "repos": repos(),
        "sessions": [s.info() for s in list(sessions.values())],
        "events": events[:100],
        "models": models.config(),
        "serving": models.relay_status(),
        "shells": [k for k, v in shells.items() if shutil.which(v[0])],
        "configured": urls,
        "running": len(active),
    }


def launch(project, item, manual):
    path = project.repo
    key = (str(path), item["id"])
    cfg = project.cfg
    check(
        cfg.get("trusted") and cfg.get("test"),
        "Trust the repo and configure its test command first",
    )
    with lock:
        check(
            key not in active
            and sum(k[0] == key[0] for k in active) < int(cfg.get("limit", 1)),
            "Agent limit reached",
        )
        active.add(key)

    def authorize():
        current = config(path)
        return current == cfg and (manual or allowed(project, item))

    def agent(folder, prompt, phase):
        name = cfg.get("agent", "Codex")
        args = {
            "Codex": ["codex", "exec", "--sandbox", "workspace-write", prompt],
            "Claude": ["claude", "-p", "--permission-mode", "acceptEdits", prompt],
            "OpenCode": ["opencode", "run", prompt],
        }[name]
        s = Session(name + " · " + phase, args, folder, True)
        s.done.wait()
        check(s.code == 0, "Agent stopped: " + str(s.code))

    def notify(status, value):
        log(
            item["title"],
            "idle" if status == "complete" else "active",
            status + " " + value,
        )

    def repair(folder, prompt):
        check(authorize(), "Approval changed")
        c = models.config()["Smart"]
        check(
            c == cfg.get("repairModel"),
            "Smart model changed. Reconfirm repair permissions.",
        )
        check(
            c["provider"] == "OpenRouter"
            and (not c["model"] or c["model"].endswith(":free"))
            or c["provider"] in ("Ollama", "LM Studio"),
            "Automatic repair requires a free or local Smart model",
        )
        conflicts = git(folder, "diff", "--name-only", "--diff-filter=U")
        context = git(folder, "diff", "HEAD~1", check=False)[-24000:]
        if conflicts:
            context = (
                "Resolve conflict markers in these files:\n"
                + "\n".join(
                    file + "\n" + (folder / file).read_text(encoding="utf8")
                    for file in conflicts.splitlines()
                )[:24000]
            )
        answer = models.chat(
            c,
            [
                {
                    "role": "user",
                    "content": prompt
                    + "\nReturn only a unified git patch. No Markdown.\n"
                    + context,
                }
            ],
            repair=True,
        )
        subprocess.run(
            ["git", "apply", "-"], input=answer, text=True, cwd=folder, check=True
        )

    def work():
        try:
            project.execute(
                item,
                agent,
                cfg["test"],
                authorize,
                notify,
                repair if cfg.get("repair") else None,
            )
        except Exception as exc:  # noqa: BLE001 - report worker or API failures without killing the service
            log(item["title"], "blocked", exc)
        finally:
            with lock:
                active.discard(key)

    threading.Thread(target=work, daemon=True).start()


def monitor(seconds):
    while True:
        for path in repos():
            cfg = config(path)
            if not cfg.get("trusted") or not cfg.get("monitor"):
                continue
            try:
                p = Project(path, cfg)
                for i in p.list():
                    if i["state"] == "Pending" and allowed(p, i):
                        launch(p, i, False)
                    elif (path, i["id"]) not in active:
                        p.reconcile(i)
            except Exception as exc:  # noqa: BLE001 - report worker or API failures without killing the service
                log(Path(path).name, "blocked", exc)
        time.sleep(max(5, seconds))


@app.post("/api/{action}")
def api(action: str, d: dict):
    try:
        return dispatch(action, d)
    except Exception as exc:  # noqa: BLE001 - report worker or API failures without killing the service
        if isinstance(exc, subprocess.CalledProcessError):
            return JSONResponse(
                {"error": "Process failed with status " + str(exc.returncode)}, 400
            )
        return JSONResponse({"error": str(exc)[:700]}, 400)


def dispatch(action, d):
    if action == "benchmark":
        return models.benchmark()
    if action == "state":
        return public_state()
    if action == "models":
        models.configure(d)
        return {}
    if action == "catalog":
        return models.catalog(d)
    if action == "relay":
        return models.relay(d)
    if action == "chat":
        c = models.config()[d["role"]]
        check(c == d["expected"], "Provider changed. Review the destination.")
        prices = None
        if d.get("auto"):
            quote = models.auto_cost(c, d["messages"])
            if quote:
                cost, prices = quote
                with lock:
                    day = "auto:" + time.strftime("%Y-%m-%d")
                    reserved = settings(day).get("reserved", 0)
                    budget = float(c.get("budget") or 0)
                    check(
                        0 < cost and reserved + cost <= budget,
                        f"Auto budget exceeded. This request reserves up to ${cost:.4f}.",
                    )
                    save(day, {"reserved": reserved + cost})
        if c["provider"] == "Borrowed":
            return StreamingResponse(
                models.borrowed(c, d["messages"]), media_type="text/plain"
            )
        return {"text": models.chat(c, d["messages"], prices=prices)}
    if action == "disconnect":
        path = d["path"]
        with lock:
            check(
                path in repos() and not any(k[0] == path for k in active),
                "Stop tasks before disconnecting",
            )
            save(path, {})
            save("repos", {"paths": [r for r in repos() if r != path]})
        return {}
    if action == "connect":
        url = d["url"].strip()
        check(
            "::" not in url
            and not ("://" in url and "@" in url.split("://")[1].split("/")[0]),
            "Use a credential-free Git URL",
        )
        path = str(sync_repo(url, workspace))
        with lock:
            save("repos", {"paths": list(dict.fromkeys(repos() + [path]))})
        return {"path": path}
    if action == "stop":
        sessions[d["id"]].proc.terminate(force=True)
        return {}
    path = d.get("path", "")
    if action == "shell":
        check(not path or path in repos(), "Unknown workspace")
        return Session(d["shell"], shells[d["shell"]], path or root).info()
    check(path in repos(), "Select a repository")
    if action == "configure":
        cfg = d["cfg"]
        if cfg.get("repair"):
            cfg["repairModel"] = models.config()["Smart"]
        cfg["origin"] = git(path, "remote", "get-url", "origin")
        check(1 <= int(cfg.get("limit", 1)) <= 16, "Choose 1–16 agents")
        save(path, cfg)
        return {}
    cfg = config(path)
    if action == "preferences":
        return cfg
    p = Project(path, cfg)
    if action == "initialize":
        p.initialize(d.get("dedicated"))
        return {}
    if action == "queue":
        rows = p.list()
        for i in rows:
            if (path, i["id"]) not in active and p.reconcile(i):
                i["state"] = "Done"
        return {"tasks": rows, "branch": p.branch, "target": p.target}
    if action == "sign":
        p.approve(d["revision"])
        return {}
    if action == "submit":
        p.submit(d["title"], d["body"], d["id"])
        return {}
    if action == "run":
        item = next(
            (
                i
                for i in p.list()
                if i["revision"] == d["revision"] and i["state"] == "Pending"
            ),
            None,
        )
        check(item, "Task changed. Review again.")
        launch(p, item, True)
        return {}
    if action == "files":
        return git(path, "ls-tree", "-r", "--name-only", p.base).splitlines()[:2000]
    if action == "file":
        check(
            d["file"] in git(path, "ls-tree", "-r", "--name-only", p.base).splitlines(),
            "Unknown file",
        )
        return git(path, "show", p.base + ":" + d["file"])[:16000]
    raise Error("Unknown action")


def serve(args):
    global workspace, urls, origin
    workspace = args.workspace.expanduser().resolve()
    try:
        urls = read_repo_urls(args.config)
    except Error:
        urls = []
    origin = "http://127.0.0.1:" + str(args.port)
    app.mount("/", StaticFiles(directory=root / "dist", html=True))
    threading.Thread(target=monitor, args=(args.poll_seconds,), daemon=True).start()
    url = origin + "/#" + secret
    print("Private workspace link: " + url, flush=True)
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, args=(url,)).start()
    uvicorn.run(
        app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False
    )
