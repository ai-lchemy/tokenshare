import concurrent.futures
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import state
from engine import Error, Project, git, uid

EMPTY = "# Tokenshare Tasklist\n## Pending Tasks\n## WIP Tasks\n## Completed Tasks\n"


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(state, "HOME", self.root / "settings"))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "GIT_AUTHOR_NAME": "Test",
                    "GIT_AUTHOR_EMAIL": "test@example.invalid",
                    "GIT_COMMITTER_NAME": "Test",
                    "GIT_COMMITTER_EMAIL": "test@example.invalid",
                },
            )
        )
        self.remote = str(self.root / "origin.git")
        git(self.root, "init", "--bare", self.remote)
        self.repo = self.root / "repo"
        git(self.root, "clone", self.remote, str(self.repo))
        (self.repo / "tokenshare_tasklist.md").write_text(EMPTY)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "initial")
        git(self.repo, "push", "-u", "origin", "HEAD")
        git(self.repo, "remote", "set-head", "origin", "-a")
        self.p = Project(self.repo)
        self.reviewer = self.root / "reviewer.py"
        self.reviewer.write_text("""import sys,json
assert 'criterion' in sys.stdin.read()
print(json.dumps([dict(index=1,result="pass",evidence="fixture reviewed")]))
""")
        self.command = f'"{sys.executable}" "{self.reviewer}"'

        self.id = uid()
        self.p.submit("Same title", "First", self.id)
        self.item = self.p.list()[0]

    def test_submit_duplicate_and_tamper(self):
        self.p.submit("Same title", "First", self.id)
        self.p.submit("Same title", "Second", uid())
        self.assertEqual(len(self.p.list()), 2)
        with self.assertRaises(Error):
            self.p.submit("Change", "Now", self.id)
        with self.assertRaises(Error):
            self.p.submit("Invalid", "## WIP Tasks", uid())
        state.save(
            str(self.repo),
            {"origin": self.p.url, "trusted": True, "members": "test " + "A" * 40},
        )
        self.assertFalse(state.allowed(self.p, self.item))
        with self.assertRaises(Error):
            self.p.update(dict(self.item, revision="stale"), uid(), "implementing")

    def test_race_and_recovery(self):
        other = self.root / "other"
        git(self.root, "clone", self.remote, str(other))

        def claim(p):
            try:
                p.update(self.item, uid(), "implementing")
            except Error:
                return False
            return True

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(claim, [self.p, Project(other)])), 1)
        self.assertFalse(claim(Project(self.repo)))
        self.assertEqual(self.p.list()[0]["state"], "WIP")

    def test_integrates_tested_code(self):
        def agent(path, prompt, phase):
            if phase == "implementing":
                (path / "feature.txt").write_text("working")

        self.p.execute(
            self.item,
            agent,
            f"\"{sys.executable}\" -c \"import pathlib; assert pathlib.Path('feature.txt').read_text()=='working'\"",
            lambda: True,
            reviewer_command=self.command,
        )
        self.assertEqual(self.p.list()[0]["state"], "Done")
        self.assertEqual(
            git(self.repo, "show", self.p.base + ":feature.txt"), "working"
        )

    def test_revoke_before_launch(self):
        approvals = iter([True, False])
        with self.assertRaisesRegex(Error, "Authorization changed"):
            self.p.execute(
                self.item,
                lambda *a: self.fail("agent ran"),
                "unused",
                lambda: next(approvals),
            )
        self.assertEqual(self.p.list()[0]["state"], "WIP")

    def test_recovery_after_merge_before_done(self):
        def agent(path, prompt, phase):
            (path / "merged.txt").write_text("ok")

        update = self.p.update

        def interrupted(item, claim, phase):
            if phase == "complete":
                raise RuntimeError("simulated disconnect")
            return update(item, claim, phase)

        with (
            patch.object(self.p, "update", interrupted),
            self.assertRaisesRegex(RuntimeError, "disconnect"),
        ):
            self.p.execute(
                self.item,
                agent,
                f'"{sys.executable}" -c "print(1)"',
                lambda: True,
                reviewer_command=self.command,
            )
        restored = Project(self.repo)
        row = restored.list()[0]
        self.assertEqual(row["state"], "WIP")
        self.assertTrue(restored.reconcile(row))
        self.assertEqual(restored.list()[0]["state"], "Done")

    def test_failed_checks_do_not_publish(self):
        def agent(path, prompt, phase):
            if phase == "revising":
                raise Error("Tests failed")
            (path / "broken.txt").write_text("no")

        with self.assertRaisesRegex(Error, "Tests failed"):
            self.p.execute(
                self.item, agent, f'"{sys.executable}" -c "exit(1)"', lambda: True
            )
        self.assertEqual(self.p.list()[0]["state"], "WIP")
        self.assertNotIn(
            "broken.txt", git(self.repo, "ls-tree", "--name-only", self.p.base)
        )
