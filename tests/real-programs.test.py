#!/usr/bin/env python3
"""Opt-in check of both switchers with the real Codex and Claude Code in a terminal.

Set CODEX_SWITCH_TEST_CODEX_BIN and CLAUDE_SWITCH_TEST_CLAUDE_BIN to absolute paths; a test
class without its program is skipped. Real accounts, credentials and services are never
used, see real.py. Sending a message fails on purpose, because there is no network.
"""

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))
from real import RealClaude, RealCodex  # noqa: E402


class RealProgramTests:
    def setUp(self):
        binary = os.environ.get(self.variable)
        if not binary:
            self.skipTest(f"set {self.variable} to an absolute path")
        temporary = tempfile.TemporaryDirectory(prefix="switch-real-", ignore_cleanup_errors=True) \
            if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory(prefix="switch-real-")
        self.addCleanup(temporary.cleanup)
        self.box = self.home(temporary.name, binary)
        self.addCleanup(self.box.close)

    def assert_opens(self, screen, folder="~/shop"):
        """The program itself shows the conversation, in the right folder."""
        screen.wait_for(self.box.app, self.box.title, folder, timeout=40)

    def leave(self, screen):
        """Press Ctrl-C until the program closes. Both ask for it twice."""
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            screen.press("ctrl-c")
            if not all(screen.read(0.1) for _ in range(5)):
                break
        screen.finish()

    def test_continue_after_a_limit(self):
        before = self.box.logins()
        with self.box.terminal("continue") as screen:
            self.assert_opens(screen)
            self.assertIn(self.box.limit_message, screen.raw)
            self.assertRegex(screen.raw, f'Continuing "{self.box.title}" as personal')
            self.leave(screen)
        self.assertEqual(self.box.run("current"), "personal")
        self.assertEqual(self.box.logins(), before)

    def test_menu_resumes_the_conversation(self):
        with self.box.terminal() as screen:
            screen.select("Resume a conversation")
            screen.wait_for("This folder", self.box.title)
            screen.press("enter")
            self.assert_opens(screen)
            self.leave(screen)

    def test_last_and_id_open_in_the_folder_of_the_conversation(self):
        for arguments, folder in ((["resume", "--last"], self.box.project), (["resume", self.box.conversation], self.box.notes)):
            with self.subTest(arguments=arguments), self.box.terminal(*arguments, cwd=folder) as screen:
                self.assert_opens(screen)
                self.leave(screen)

    def test_another_account_and_folder_keep_the_active_account(self):
        with self.box.terminal("resume", "personal", self.box.conversation, "--cwd", "../notes") as screen:
            self.assert_opens(screen, "~/notes")
            self.leave(screen)
        self.assertEqual(self.box.run("current"), "work")

    def test_fork_leaves_the_original_alone(self):
        self.assertEqual(self.box.saved_conversations(), 1)
        with self.box.terminal("resume", self.box.conversation, "--fork") as screen:
            self.assert_opens(screen)
            screen.press("a copy please", "enter")
            deadline = time.monotonic() + 30
            while self.box.saved_conversations() < 2 and time.monotonic() < deadline:
                screen.read(0.2)
            self.leave(screen)
        self.assertEqual(self.box.saved_conversations(), 2)

    def test_login_that_does_not_finish_changes_nothing(self):
        before = self.box.logins()
        for account in ("work", "personal", "brand-new"):
            with self.subTest(account=account), self.box.terminal("login", account, *self.login_options) as screen:
                if self.login_prompt:
                    screen.wait_for(self.login_prompt, timeout=40)
                    screen.press("ctrl-c")
                self.assertNotEqual(screen.finish(timeout=60), 0)
                self.assertIn("nothing changed. The active account is still work.", " ".join(screen.text().split()))
        self.assertEqual((self.box.logins(), self.box.run("current")), (before, "work"))
        self.assertNotIn("brand-new", self.box.run("list"))


@unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
class RealCodexTests(RealProgramTests, unittest.TestCase):
    variable, home = "CODEX_SWITCH_TEST_CODEX_BIN", RealCodex
    login_options, login_prompt = ("--device-auth",), None  # Fails by itself without a network, and opens no browser.


@unittest.skipIf(os.name == "nt", "claude-switch needs macOS or Linux")
class RealClaudeTests(RealProgramTests, unittest.TestCase):
    variable, home = "CLAUDE_SWITCH_TEST_CLAUDE_BIN", RealClaude
    login_options, login_prompt = (), "Paste code here"


if __name__ == "__main__":
    unittest.main()
