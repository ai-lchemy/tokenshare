import asyncio
import os
import threading
import time

from engine import check, executable, limited_env, uid

sessions = {}
events = []


def log(name, state, message):
    events.insert(
        0,
        {
            "time": time.strftime("%H:%M:%S"),
            "name": name,
            "state": state,
            "message": str(message)[:500],
        },
    )
    del events[150:]


class Session:
    def __init__(self, name, argv, path, managed=False, env_extra=None):
        argv = executable(argv)
        exe = argv[0]
        check(exe, argv[0] + " is not installed or not on PATH")
        self.id = uid()
        self.name = name
        self.path = str(path)
        self.managed = managed
        self.data = ""
        self.offset = 0
        self.lock = threading.Lock()
        self.last = time.time()
        self.code = None
        self.done = threading.Event()
        env = dict(limited_env(), TERM="xterm-256color", **(env_extra or {}))
        if os.name == "nt":
            from winpty import PtyProcess

            self.proc = PtyProcess.spawn([exe, *argv[1:]], cwd=str(path), env=env)
        else:
            from pexpect import spawn

            self.proc = spawn(
                exe,
                argv[1:],
                cwd=str(path),
                env=env,
                encoding="utf8",
                codec_errors="replace",
                timeout=None,
            )
        sessions[self.id] = self
        log(name, "active", "Started in " + self.path)
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            while True:
                chunk = (
                    self.proc.read(4096)
                    if os.name == "nt"
                    else self.proc.read_nonblocking(4096, timeout=None)
                )
                if not chunk:
                    if not self.proc.isalive():
                        break
                    continue
                with self.lock:
                    self.data = (self.data + chunk)[-200000:]
                    self.offset += len(chunk)
                    self.last = time.time()
        except (
            Exception
        ) as exc:  # noqa: BLE001 - report worker or API failures without killing the service
            if type(exc).__name__ not in ("EOFError", "EOF"):
                log(self.name, "blocked", exc)
        finally:
            try:
                self.proc.wait()
                self.code = self.proc.exitstatus
            finally:
                self.done.set()
                log(self.name, "stopped", "Exit " + str(self.code))

    def info(self):
        elapsed = time.time() - self.last
        state = (
            "stopped"
            if self.done.is_set()
            else (
                "active"
                if elapsed < 4
                else (
                    "unknown"
                    if self.managed
                    else "dormant" if elapsed > 300 else "idle"
                )
            )
        )
        info = {"id": self.id, "name": self.name, "path": self.path, "state": state}
        r = getattr(self, "workspace", None)
        if r:
            info.update(
                agent=r["agent"],
                push=self.push,
                isolated=r["isolated"],
                branch=r["branch"],
                target=r["target"],
                repo=r["repo"],
                warning=r["warning"],
                review=r.get("review"),
                checking=self.review_lock.locked(),
            )
        return info

    async def attach(self, ws):

        async def output():
            pos = 0
            while True:
                with self.lock:
                    chunk = self.data[pos - self.offset :] if pos != self.offset else ""
                    pos = self.offset
                if chunk:
                    await ws.send_text(chunk)
                if self.done.is_set() and pos == self.offset:
                    await ws.close(code=1000)
                    return
                await asyncio.sleep(0.04)

        async def input_loop():
            while True:
                msg = await ws.receive_json()
                if "input" in msg:
                    self.proc.write(msg["input"])
                if "cols" in msg:
                    self.proc.setwinsize(
                        max(2, min(300, int(msg["rows"]))),
                        max(5, min(500, int(msg["cols"]))),
                    )

        jobs = [asyncio.create_task(f()) for f in (output, input_loop)]
        try:
            await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
