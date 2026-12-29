"""End-to-end repository and worktree tests. No network or live accounts required."""

import concurrent.futures
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import agents
import review
import state
import workspaces as w
from engine import git, Error, uid


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(state, "HOME", self.root / "home"))
        self.enterContext(
            patch.dict(
                os.environ,
                GIT_AUTHOR_NAME="Tester",
                GIT_AUTHOR_EMAIL="test@example.invalid",
                GIT_COMMITTER_NAME="Tester",
                GIT_COMMITTER_EMAIL="test@example.invalid",
            )
        )
        self.remote = str(self.root / "origin.git")
        self.repo = self.root / "repo"
        git(self.root, "init", "--bare", self.remote)
        git(self.root, "clone", self.remote, str(self.repo))
        self.commit(
            self.repo,
            "tokenshare_tasklist.md",
            "# Tokenshare Tasklist\n## Pending Tasks\n## WIP Tasks\n## Completed Tasks\n",
        )
        git(self.repo, "push", "-u", "origin", "HEAD")
        git(self.repo, "remote", "set-head", "origin", "-a")
        git(self.repo, "switch", "-c", "feature")
        self.test = f'"{sys.executable}" -c "print(1)"'
        state.save("repos", {"paths": [str(self.repo)]})
        state.save(
            str(self.repo), dict(trusted=True, origin=self.remote, test=self.test)
        )
        self.main = self.reserve()
        self.enterContext(patch.dict(w.jobs, {self.main.workspace["id"]: self.main}))

    def reserve(self):
        r = w.reserve(self.repo, "Codex")
        w.persist(r)
        return SimpleNamespace(
            name="Codex",
            workspace=r,
            cancel=threading.Event(),
            done=threading.Event(),
            review_lock=threading.Lock(),
            push=False,
        )

    def commit(self, path, file, content="ok"):
        (Path(path) / file).write_text(content)
        git(path, "add", file)
        git(path, "commit", "-m", file)
        return git(path, "rev-parse", "HEAD")

    def submit(self, s, head):
        return w.action(
            s,
            "session complete",
            dict(request="Feature", head=head, criteria=["works"]),
        )

    def test_batch_retry(self):
        rows = [dict(title=name, body="test it", id=uid()) for name in ["one", "two"]]
        other = self.reserve()
        for _ in range(2):
            self.assertTrue(
                all(x.get("submitted") for x in w.action(other, "queue submit", rows))
            )
        self.assertEqual(len(w.action(self.main, "queue list", {})), 2)
        self.assertFalse(
            (self.repo / "tokenshare_tasklist.md").read_text().find("one") >= 0
        )

    def test_dirty_base(self):
        (self.repo / "local").write_text("mine")
        other = self.reserve()
        path = Path(other.workspace["path"])
        self.assertFalse((path / "local").exists())
        self.assertTrue(other.workspace["warning"])
        head = self.commit(path, "file")
        with self.assertRaisesRegex(Error, "Uncommitted"):
            self.submit(other, head)
        self.assertEqual((self.repo / "local").read_text(), "mine")

    @patch("review.verify", return_value="")
    def test_concurrent_and_push(self, verify):
        a, b = self.reserve(), self.reserve()
        work = [
            (s, self.commit(s.workspace["path"], file))
            for s, file in [(a, "a"), (b, "b")]
        ]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda args: self.submit(*args), work))
        self.assertTrue(
            all(r["result"] == "merged" and not r["pushed"] for r in results)
        )
        self.assertEqual(len([r for r in w.archives() if r["safe"]]), 2)
        a.push = True
        head = self.commit(a.workspace["path"], "again")
        self.assertTrue(self.submit(a, head)["pushed"])
        self.assertEqual(git(self.remote, "show", "feature:b"), "ok")
        self.assertEqual(verify.call_count, 3)

    def test_direct_retries(self):
        with patch("review.verify", side_effect=["retry"] * 6 + [""]) as verify:
            for i in range(7):
                head = self.commit(self.repo, str(i))
                result = self.submit(self.main, head)
                self.assertEqual(result["result"], "revise" if i < 6 else "verified")
                self.assertEqual(self.submit(self.main, head), result)
            self.assertEqual(verify.call_count, 7)

    def test_changed_destination(self):
        other = self.reserve()
        head = self.commit(other.workspace["path"], "other")

        def move(*args, **kw):
            self.commit(self.repo, "new")
            return ""

        with patch("review.verify", side_effect=move), self.assertRaisesRegex(
            Error, "Destination moved"
        ):
            self.submit(other, head)
        self.assertFalse((self.repo / "other").exists())

    def test_recovery(self):
        r = self.reserve().workspace
        self.assertTrue(w.inspect_tree(r)["safe"])
        preview = w.inspect_tree(r)
        path = Path(r["path"])
        (path / "mine").write_text("work")
        with self.assertRaises(Error):
            w.prune(preview)
        with self.assertRaises(Error):
            w.prune(w.inspect_tree(r))
        with self.assertRaises(Error):
            w.prune(dict(id=self.main.workspace["id"], force=True))
        w.prune(dict(w.inspect_tree(r), force=True))
        self.assertFalse(path.exists())
        self.assertTrue(self.repo.exists())

    def test_real_checks(self):
        base = self.main.workspace["base"]
        head = self.commit(self.repo, "feature")
        mock = self.root / "review.py"
        mock.write_text("""import json,sys,pathlib
assert pathlib.Path("feature").read_text()=="ok"
assert "criterion" in sys.stdin.read()
print(json.dumps([dict(index=1,result="fail",evidence="expected 2, got 1")]))
""")

        def check(test):
            return review.verify(
                self.repo,
                head,
                base,
                ["criterion"],
                test,
                "Codex",
                custom=f'"{sys.executable}" "{mock}"',
            )

        self.assertIn("expected 2", check(self.test))
        self.assertIn("Tests failed", check(f'"{sys.executable}" -c "exit(1)"'))
        mock.write_text('print("OK")')
        with self.assertRaises(Error):
            check(self.test)

    def test_skill_backup(self):
        file = self.root / "skills" / "SKILL.md"
        file.parent.mkdir()
        file.write_text("existing")
        with patch.object(agents, "destination", return_value=file), patch(
            "shutil.which", return_value=None
        ):
            agents.setup("Pi", "skill")
            self.assertEqual(file.read_bytes(), agents.SOURCE.read_bytes())
            self.assertEqual(next(file.parent.glob("*.bak")).read_text(), "existing")

    def test_direct_commit_with_unrelated_edits(self):
        (self.repo / "unrelated").write_text("preserve")
        head = self.commit(self.repo, "tested")
        with patch("review.verify", return_value=""):
            self.assertEqual(self.submit(self.main, head)["result"], "verified")
        self.assertEqual((self.repo / "unrelated").read_text(), "preserve")

    def test_detection_and_cancellation(self):
        self.commit(self.repo, "package.json", '{"scripts":{"test":"node --test"}}')
        self.assertEqual(review.detect(self.repo), ["npm test"])
        with self.assertRaisesRegex(Error, "stopped"):
            review.run_check(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                self.repo,
                "",
                lambda: True,
            )

    def test_conflict_retains_both(self):
        other = self.reserve()
        head = self.commit(other.workspace["path"], "both", "agent")
        self.commit(self.repo, "both", "original")
        with self.assertRaises(Error):
            self.submit(other, head)
        self.assertEqual((Path(other.workspace["path"]) / "both").read_text(), "agent")
        self.assertEqual((self.repo / "both").read_text(), "original")

    def test_rejected_push_retains_local(self):
        other = self.reserve()
        other.push = True
        self.commit(self.repo, "remote-only")
        git(self.repo, "push", "origin", "HEAD:feature")
        git(self.repo, "switch", "-c", "temp")
        git(self.repo, "branch", "-f", "feature", "HEAD^")
        git(self.repo, "switch", "feature")
        head = self.commit(other.workspace["path"], "isolated")
        with patch("review.verify", return_value=""):
            result = self.submit(other, head)
        self.assertFalse(result["pushed"])
        self.assertEqual((self.repo / "isolated").read_text(), "ok")
        self.assertEqual(git(self.remote, "show", "feature:remote-only"), "ok")

    def test_model_and_verdict(self):
        with patch("models.codex_models", return_value={"one": "One", "two": "Two"}):
            self.assertEqual(review.preferred("Codex", "", "one"), "two")
        for raw in [
            "[]",
            '[{"index":1,"result":"pass","evidence":""}]',
            '[{"index":1,"result":"blocked","evidence":"no browser"}]',
        ]:
            with self.assertRaises(Error):
                review.verdict(raw, ["can sign in"])

    def test_bridge_bound_to_session(self):
        import service
        from fastapi.testclient import TestClient

        s = self.main
        s.token = "test-grant"
        self.enterContext(patch.dict(service.sessions, {"test": s}))
        self.enterContext(patch.object(service, "origin", "http://testserver"))
        client = TestClient(service.app)
        h = {"Authorization": "Session test-grant"}
        self.assertEqual(client.post("/api/state", headers=h, json={}).status_code, 401)
        self.assertEqual(client.post("/agent", json={}).status_code, 403)
        self.assertEqual(
            client.post("/agent", headers=h, json={"action": "shell"}).status_code, 400
        )
        self.assertEqual(
            client.post("/agent", headers=h, json={"action": "session status"}).json()[
                "target"
            ],
            "feature",
        )
        s.done.set()
        self.assertEqual(
            client.post(
                "/agent", headers=h, json={"action": "session status"}
            ).status_code,
            403,
        )
