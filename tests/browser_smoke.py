"""Run after npm run build with Playwright and Chrome installed."""

import os
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "scripts"))
with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
    os.environ["TOKENSHARE_HOME"] = d
    for key, value in {
        "GIT_AUTHOR_NAME": "Smoke",
        "GIT_COMMITTER_NAME": "Smoke",
        "GIT_AUTHOR_EMAIL": "smoke@example.invalid",
        "GIT_COMMITTER_EMAIL": "smoke@example.invalid",
    }.items():
        os.environ[key] = value
    remote = Path(d) / "project.git"
    subprocess.run(["git", "init", "--bare", remote], check=True)
    seed = Path(d) / "seed"
    subprocess.run(["git", "clone", remote, seed], check=True)
    subprocess.run(
        ["git", "commit", "--allow-empty", "-m", "seed"], cwd=seed, check=True
    )
    subprocess.run(["git", "push", "origin", "HEAD"], cwd=seed, check=True)
    import service

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    args = SimpleNamespace(
        workspace=Path(d),
        config=Path(d) / "missing",
        poll_seconds=60,
        no_browser=True,
        port=port,
    )
    threading.Thread(target=service.serve, args=(args,), daemon=True).start()
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(6000)
    page.on("pageerror", lambda exc: print(exc.stack[:700]))
    page.goto(service.origin + "/#" + service.secret)
    page.get_by_text("Connected", exact=False).first.wait_for()
    page.locator(".agent-grid article").nth(3).wait_for(timeout=40000)
    assert page.locator(".agent-grid article").count() == 4
    assert page.locator("aside").get_by_text("Planner", exact=True).count() == 0
    page.get_by_text("Recovery", exact=True).first.click()
    page.get_by_text("No archived worktrees in this range.").wait_for()
    page.keyboard.press("Escape")
    Path(".tokenshare").mkdir(exist_ok=True)
    page.screenshot(path=".tokenshare/workspace.png")
    assert page.request.post(service.origin + "/api/shell", data={}).status == 401
    page.get_by_title("Theme", exact=True).click()
    page.get_by_text("Midnight", exact=False).click()
    page.keyboard.press("Escape")
    page.get_by_text("Connect repo", exact=True).first.click()
    page.locator(".dialog input").fill(str(remote))
    page.locator(".dialog button.primary").click()
    page.locator(".dialog").wait_for(state="hidden")
    page.wait_for_timeout(1200)

    page.locator("aside button").nth(1).click()
    page.on("dialog", lambda dialog: dialog.accept())
    page.get_by_text("Create automatically").first.click(timeout=12000)
    page.get_by_text("Create automatically").first.wait_for(
        state="hidden", timeout=12000
    )
    page.get_by_text("PENDING", exact=False).first.wait_for(timeout=12000)
    page.get_by_role("button", name="Task", exact=True).first.click()
    page.get_by_placeholder("Task title").first.fill("Review feature")
    page.get_by_placeholder("Requirements and tests").first.fill("Check output.")
    page.get_by_text("Queue task", exact=True).first.click()
    page.get_by_text("Review feature").first.wait_for(timeout=12000)
    page.locator("aside").get_by_text("Overview").click()
    page.get_by_text("Open terminal", exact=False).first.click()
    page.locator(".dialog").get_by_text(
        "PowerShell" if os.name == "nt" else "Bash", exact=False
    ).first.click()
    page.wait_for_timeout(1900)

    page.locator(".xterm-screen").first.click()
    page.keyboard.type("echo SESSION_OK")
    page.keyboard.press("Enter")
    page.wait_for_timeout(1300)
    sess = next(iter(service.sessions.values()))
    assert "SESSION_OK" in sess.data
    page.reload()
    page.locator(".xterm-screen").first.wait_for()
    page.wait_for_timeout(700)
    assert len(service.sessions) == 1
    page.locator(".dv-default-tab-content").filter(has_text=sess.name).first.click(
        button="right"
    )
    page.locator(".tab-menu").get_by_text("Detach").click()
    assert not sess.done.is_set()
    page.locator(".session-row").first.get_by_title("Close session").click()
    assert sess.done.wait(5)
    browser.close()
    print("Browser smoke passed")
