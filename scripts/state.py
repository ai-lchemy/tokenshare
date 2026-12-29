import contextlib
import json
import os
import re
import sqlite3
from pathlib import Path

from engine import digest, git

HOME = Path(os.getenv("TOKENSHARE_HOME", Path.home() / ".tokenshare"))


@contextlib.contextmanager
def db():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (
        contextlib.closing(sqlite3.connect(HOME / "state.db", timeout=10)) as conn,
        conn,
    ):
        conn.execute(
            "create table if not exists settings(name text primary key,value text)"
        )
        yield conn


def save(key, value):
    with db() as conn:
        conn.execute(
            "insert or replace into settings values(?,?)", (key, json.dumps(value))
        )


def settings(key):
    with db() as conn:
        row = conn.execute("select value from settings where name=?", (key,)).fetchone()
        return json.loads(row[0]) if row else {}


def allowed(project, item):
    cfg = settings(str(project.repo))
    if not cfg.get("trusted") or cfg.get("origin") != project.url:
        return False
    keys = {
        line.split()[-1].upper()
        for line in cfg.get("members", "").splitlines()
        if len(line.split()) == 2
    }
    if not keys:
        return False
    subject = "tokenshare: approve " + digest(project.url + "\n" + item["revision"])
    commit = git(
        project.repo,
        "log",
        "-1",
        "--format=%H",
        "--fixed-strings",
        "--grep=" + subject,
        project.ref,
    )
    if not commit or git(project.repo, "show", "-s", "--format=%s", commit) != subject:
        return False
    signature = git(project.repo, "show", "-s", "--format=%G? %GF", commit)
    return (
        signature.startswith(("G ", "U "))
        and signature[2:].upper() in keys
        and bool(re.fullmatch("[a-fA-F0-9]{40,64}", signature[2:]))
    )
