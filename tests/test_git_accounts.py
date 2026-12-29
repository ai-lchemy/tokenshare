"""Do not contact providers or touch the user's credentials."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import git_accounts as accounts
import state
from engine import Error


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(state, "HOME", self.root))
        self.enterContext(patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0"}))
        self.enterContext(
            patch.object(accounts, "helper", return_value="/tmp/git-credential-manager")
        )

    def test_reject_arbitrary_provider(self):
        with self.assertRaises(Error):
            accounts.connect("example.com")

    def test_failed_auth_does_not_enable(self):
        with patch.object(
            accounts, "credential", return_value=False
        ), self.assertRaises(Error):
            accounts.connect("GitHub")
        self.assertFalse(state.settings("oauth:github.com"))

    def test_provider_scope_and_status(self):
        with patch.object(accounts, "credential", return_value=True):
            for provider, host in accounts.HOSTS.items():
                self.assertTrue(accounts.connect(provider)["connected"])
                self.assertTrue(state.settings("oauth:" + host)["enabled"])
                result = subprocess.check_output(
                    [
                        "git",
                        "config",
                        "--get-urlmatch",
                        "credential.helper",
                        "https://" + host + "/owner/repo",
                    ],
                    cwd=self.root,
                    text=True,
                )
                self.assertEqual(result.strip(), "manager")
            self.assertTrue(
                all(x["connected"] for x in accounts.accounts()["providers"])
            )
            accounts.configure_process()
            self.assertEqual(os.environ["GIT_CONFIG_COUNT"], "6")

    def test_helper_secrets_stay_private(self):
        with patch(
            "git_accounts.subprocess.run",
            return_value=subprocess.CompletedProcess(
                [], 0, b"username=user\npassword=fake-secret\n", b""
            ),
        ):
            self.assertTrue(accounts.connect("GitHub")["connected"])
            self.assertNotIn("fake-secret", str(accounts.accounts()))
            self.assertEqual(state.settings("oauth:github.com"), {"enabled": True})

    def test_commit_identity_is_repo_local(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        values = {"email": "dev@example.invalid", "name": "Test"}
        self.assertEqual(accounts.identity(self.root, values), values)
        self.assertEqual(
            subprocess.check_output(
                ["git", "config", "--local", "user.email"], cwd=self.root, text=True
            ).strip(),
            values["email"],
        )
