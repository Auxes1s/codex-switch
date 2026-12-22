#!/usr/bin/env python3
"""Both commands as people use them: in a real terminal, with synthetic accounts.

Every test in `Flows` runs for codex-switch and for claude-switch, so that the two
stay alike. The stand-ins for Codex and Claude Code are described in sandbox.py.
"""

import collections
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox import Sandbox  # noqa: E402
from terminal import Terminal  # noqa: E402


class Flows:
    """Flows that both commands share. Subclasses set up accounts and conversations."""

    command = app = ""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="switch-flows-")
        self.addCleanup(temporary.cleanup)
        self.box = Sandbox(temporary.name)
        self.project, self.notes = self.box.project, self.box.notes

    def tearDown(self):
        """Whatever a test did, every login is still in one profile only."""
        found = collections.defaultdict(set)
        for path in self.box.home.rglob("*"):
            if path.is_file() and not path.is_symlink():
                for token in re.findall(r"fake-[0-9.]+", path.read_text(errors="replace")):
                    found[token].add(str(path.relative_to(self.box.home)))
        shared = {token: paths for token, paths in found.items() if len(paths) > 1}
        self.assertEqual(shared, {}, "a credential was copied")

    def terminal(self, *arguments, cwd=None, **variables):
        return Terminal([self.command, *arguments], dict(self.box.env, **variables), cwd or self.project)

    def script(self, *arguments, **options):
        return self.box.run(self.command, *arguments, **options)

    def launches(self):
        """Launches of the app itself, without sign-ins and status checks."""
        return [event for event in self.box.events(self.app_program) if not {"login", "logout"} & set(event["args"])]

    def assert_launched(self, account, conversation=None, folder=None, fork=False):
        launch = self.launches()[-1]
        self.assertEqual(launch["account"], account)
        self.assertEqual(launch["cwd"], str(folder or self.project))
        if conversation:
            self.assertEqual(self.conversation_in(launch["args"]), (conversation, fork))
        else:
            self.assertEqual(launch["args"], [])

    # 1. The menu ----------------------------------------------------------

    def test_menu_switches_account_and_offers_to_launch(self):
        self.accounts("personal", "work", active="work")
        with self.terminal() as screen:
            screen.wait_for("Active account: work", "Resume a conversation", "Sign in", "Check quota")
            screen.select("Switch account")
            screen.wait_for("personal@example.com")
            screen.select("personal")
            screen.wait_for(f"Open {self.app} as personal?")
            self.assertEqual(self.active(), "personal")
            screen.select(f"Open {self.app}")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("personal")

    def test_menu_can_switch_without_launching(self):
        self.accounts("personal", "work", active="work")
        with self.terminal() as screen:
            screen.select("Switch account")
            screen.select("personal")
            screen.select("Not now")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "personal")
        self.assertEqual(self.launches(), [])

    def test_menu_resumes_a_conversation(self):
        self.accounts("personal", "work", active="work")
        here, _ = self.conversations(("Fix checkout rounding", self.project, 3), ("Plan the newsletter", self.notes, 1))
        with self.terminal() as screen:
            screen.select("Resume a conversation")
            text = screen.wait_for("This folder", "Other folders", "3m ago", "~/projects/notes")
            self.assertLess(text.index("Fix checkout rounding"), text.index("Plan the newsletter"))
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", here)

    def test_menu_signs_in_to_a_new_account(self):
        self.accounts("work")
        with self.terminal() as screen:
            screen.select("Sign in")
            screen.select("Sign in to another account")
            screen.wait_for(f"Name this {self.app} account")
            screen.press("work", "enter")
            screen.wait_for("There is already an account called work.")
            screen.press("client", "enter")
            screen.wait_for("Press Enter to finish in the browser")
            screen.press("enter")
            screen.select("Not now")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "client")

    def test_menu_checks_quota_and_offers_the_best_account(self):
        self.accounts("personal", "work", active="work")
        self.quota(work=(90, 50), personal=(5, 10))
        with self.terminal() as screen:
            screen.select("Check quota")
            screen.wait_for("DASHBOARD", "What next?", "recommended")
            screen.select("Switch to personal")
            screen.select("Not now")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "personal")

    def test_menu_without_accounts_starts_with_signing_in(self):
        with self.terminal() as screen:
            screen.wait_for("No accounts are set up yet.")
            screen.select("Sign in to an account")
            screen.wait_for("Name this")
            screen.press("work", "enter")
            screen.wait_for("Press Enter to finish in the browser")
            screen.press("enter")
            screen.select(f"Open {self.app}")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "work")
        self.assert_launched("work")

    def test_leaving_the_menu_changes_nothing(self):
        self.accounts("personal", "work", active="work")
        for key, status in (("esc", 0), ("q", 0), ("ctrl-c", 130)):
            with self.subTest(key=key), self.terminal() as screen:
                screen.select("Switch account")
                screen.wait_for("personal@example.com")
                screen.press("esc")
                screen.wait_for("Active account: work")
                screen.press(key)
                self.assertEqual(screen.finish(), status)
                self.assertTrue(screen.raw.endswith("\x1b[?25h") or "\x1b[?25h" in screen.raw[-40:], "cursor stayed hidden")
        self.assertEqual(self.active(), "work")
        self.assertEqual(self.launches(), [])

    def test_menu_works_without_cursor_control(self):
        self.accounts("personal", "work", active="work")
        with self.terminal(TERM="dumb") as screen:
            screen.wait_for("1. Switch account", "Enter a number to choose")
            screen.press("1", "enter")
            screen.wait_for("1. personal")
            screen.press("1", "enter")
            screen.wait_for("3. Not now")
            screen.press("3", "enter")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "personal")

    # 2. After a limit -----------------------------------------------------

    def test_continue_moves_the_last_conversation_to_the_best_account(self):
        self.accounts("personal", "spare", "work", active="work")
        self.quota(work=(100, 40), personal=(60, 20), spare=(5, 10))
        here, _ = self.conversations(("Fix checkout rounding", self.project, 3), ("Plan the newsletter", self.notes, 1), account="work")
        with self.terminal("continue") as screen:
            self.assertEqual(screen.finish(), 0)
            self.assertRegex(screen.text(), self.limit_message)
            self.assertIn('Continuing "Fix checkout rounding" as spare (90%', screen.text())
        self.assertEqual(self.active(), "spare")
        self.assert_launched("spare", here)

    def test_continue_from_the_menu(self):
        self.accounts("personal", "work", active="work")
        self.quota(work=(100, 40), personal=(5, 10))
        here, = self.conversations(("Fix checkout rounding", self.project, 3), account="work")
        with self.terminal() as screen:
            screen.select("Continue on the best account")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "personal")
        self.assert_launched("personal", here)

    def test_continue_accepts_an_id_fork_and_folder(self):
        self.accounts("personal", "work", active="work")
        self.quota(work=(100, 40), personal=(5, 10))
        _, other = self.conversations(("Fix checkout rounding", self.project, 3), ("Plan the newsletter", self.notes, 1), account="work")
        self.script("continue", self.identifier(other), "--fork", "--cwd", self.project)
        self.assert_launched("personal", other, self.project, fork=True)

    def test_continue_explains_when_every_account_is_limited(self):
        self.accounts("personal", "work", active="work")
        self.quota(work=(100, 40), personal=(100, 10))
        here, = self.conversations(("Fix checkout rounding", self.project, 3), account="work")
        refused = self.script("continue", status=1)
        self.assertRegex(refused.stderr, r"(every account is at its limit|no other account is ready); \w+ resets in 2h")
        self.assertEqual((self.active(), self.launches()), ("work", []))
        with self.terminal("continue") as screen:
            screen.wait_for("Where should this conversation continue?", "at its limit, resets in 2h")
            screen.select("personal")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "personal")
        self.assert_launched("personal", here)

    # 3. Resume ------------------------------------------------------------

    def test_lists_put_this_folder_first_but_json_stays_newest_first(self):
        self.accounts("work")
        self.conversations(("Fix checkout rounding", self.project, 60), ("Plan the newsletter", self.notes, 1), ("Add gift cards", self.project, 90))
        listing = self.script("resume", "--list").stdout
        order = [listing.index(text) for text in ("This folder", "Fix checkout rounding", "Add gift cards", "Other folders", "Plan the newsletter")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(listing, self.script("resume").stdout)
        report = json.loads(self.script("resume", "--json").stdout)
        rows = report[self.json_rows]
        self.assertEqual([row[self.json_title] for row in rows], ["Plan the newsletter", "Fix checkout rounding", "Add gift cards"])
        self.assertEqual(set(report), {"profile", self.json_rows})
        self.assertEqual(set(rows[0]), self.json_fields)

    def test_last_picks_from_this_folder(self):
        self.accounts("work")
        here, other = self.conversations(("Fix checkout rounding", self.project, 60), ("Plan the newsletter", self.notes, 1))
        self.script("resume", "--last")
        self.assert_launched("work", here)
        self.script("resume", "--last", "--all")
        self.assert_launched("work", other, self.notes)
        empty = self.box.home / "empty"
        empty.mkdir()
        count = len(self.launches())
        self.assertIn("Add --all", self.script("resume", "--last", cwd=empty, status=1).stderr)
        self.assertEqual(len(self.launches()), count)
        # A linked path is still the same folder.
        link = self.box.home / "link"
        link.symlink_to(self.project)
        self.script("resume", "--last", cwd=link)
        self.assert_launched("work", here)

    def test_last_in_an_empty_folder_offers_other_conversations(self):
        self.accounts("work")
        other, = self.conversations(("Plan the newsletter", self.notes, 1))
        with self.terminal("resume", "--last") as screen:
            screen.wait_for("No matching conversations in this folder", "Plan the newsletter")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", other, self.notes)

    def test_resume_accepts_an_id_fork_and_folder(self):
        self.accounts("personal", "work", active="work")
        here, other = self.conversations(("Fix checkout rounding", self.project, 60), ("Plan the newsletter", self.notes, 1))
        self.script("resume", self.identifier(other))
        self.assert_launched("work", other, self.notes)
        self.script("resume", "personal", self.identifier(here), "--fork", "--cwd", self.notes)
        self.assert_launched("personal", here, self.notes, fork=True)
        self.assertEqual(self.active(), "work")

    def test_conversation_text_cannot_control_the_terminal(self):
        self.accounts("work")
        odd = self.box.home / "odd  \x1b[31mfolder"
        odd.mkdir()
        conversation, = self.conversations(("Harmless\x1b[2J title", odd, 3))
        with self.terminal("resume") as screen:
            screen.wait_for("Harmless", "Other folders", "folder")
            self.assertNotIn("\x1b[31mfolder", screen.raw)
            self.assertNotIn("\x1b[2J", screen.raw)
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", conversation, odd)  # Shown safely, but used exactly.

    def test_picker_searches_as_you_type(self):
        self.accounts("work")
        titles = [(f"Routine cleanup {number}", self.project, number + 5) for number in range(40)]
        *_, other = self.conversations(*titles, ("Plan the newsletter", self.notes, 1))
        with self.terminal("resume") as screen:
            screen.wait_for("Routine cleanup 0", "1 of 41")
            screen.press("up")
            screen.wait_for("41 of 41")
            screen.press("newslettex", "backspace", "r")
            screen.wait_for("Search: newsletter")
            screen.wait_gone("Routine cleanup")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", other, self.notes)

    # 4. Fixes on the spot -------------------------------------------------

    def test_switching_to_a_signed_out_account_offers_to_sign_in(self):
        self.accounts("work", signed_out=("client",))
        with self.terminal("client") as screen:
            screen.wait_for("client is signed out. Sign in now? [Y/n]")
            screen.press("enter")
            screen.wait_for("Press Enter to finish in the browser")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "client")

    def test_resuming_as_a_signed_out_account_signs_in_and_goes_on(self):
        self.accounts("work", signed_out=("client",))
        here, = self.conversations(("Fix checkout rounding", self.project, 3), account="work")
        with self.terminal("resume", "client", "--last") as screen:
            screen.wait_for("client is signed out. Sign in now?")
            screen.press("y")
            screen.wait_for("Press Enter to finish in the browser")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("client", here)
        self.assertEqual(self.active(), "work")

    def test_mistyped_names_offer_the_closest_one(self):
        self.accounts("personal", "work", active="personal")
        here, = self.conversations(("Fix checkout rounding", self.project, 3))
        with self.terminal("wrok") as screen:
            screen.wait_for("There is no account or command called wrok.")
            self.assertRegex(screen.pointed_row(), "^work +closest match")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "work")
        with self.terminal("resume", "persnal", "--last") as screen:
            screen.wait_for("There is no account called persnal.")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("personal", here)
        with self.terminal("resme", "work", "--last") as screen:
            screen.wait_for("There is no command called resme.", f"{self.command} resume")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", here)
        with self.terminal("dashbord") as screen:
            screen.select(f"{self.command} dashboard")
            self.assertEqual(screen.finish(), 0)
            self.assertIn("DASHBOARD", screen.text())

    def test_a_declined_fix_reports_the_problem(self):
        self.accounts("work")
        with self.terminal("wrok") as screen:
            screen.wait_for("There is no account or command called wrok.")
            screen.press("esc")
            self.assertEqual(screen.finish(), 1)
            self.assertIn("wrok. Did you mean work?", screen.text())
        self.assertEqual(self.active(), "work")

    def test_missing_project_folder_offers_another(self):
        self.accounts("work")
        old, moved = self.box.home / "old" / "shop", self.project
        old.mkdir(parents=True)
        gone, _ = self.conversations(("Fix checkout rounding", old, 3), ("Add gift cards", moved, 90))
        shutil.rmtree(old)
        refused = self.script("resume", self.identifier(gone), status=1, cwd=self.notes)
        self.assertIn("--cwd <folder>", refused.stderr)
        with self.terminal("resume", self.identifier(gone), cwd=self.notes) as screen:
            screen.wait_for("This conversation's folder is gone.", "~/old/shop", "Use this folder")
            self.assertIn("Use the folder with the same name", screen.pointed_row())
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", gone, moved)
        with self.terminal("resume", self.identifier(gone), cwd=self.notes) as screen:
            screen.select("Choose another folder")
            screen.wait_for("Folder:")
            screen.press("~/nowhere", "enter")
            screen.wait_for("That folder does not exist.")
            screen.press("~/projects/no", "tab")
            screen.wait_for("~/projects/notes/" if "~/projects/notes/" in screen.text() else "notes/")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", gone, self.notes)

    def test_a_wrong_folder_option_offers_the_conversations_own_folder(self):
        self.accounts("work")
        here, _ = self.conversations(("Fix checkout rounding", self.project, 3), ("Plan the newsletter", self.notes, 1))
        with self.terminal("resume", self.identifier(here), "--cwd", "../shpo", cwd=self.notes) as screen:
            screen.wait_for("That folder does not exist.", "~/projects/shpo", "Use this folder")
            self.assertIn("Use the conversation's own folder", screen.pointed_row())
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", here, self.project)

    def test_the_shell_can_still_be_in_the_deleted_folder(self):
        self.accounts("work")
        gone = self.box.home / "gone"
        gone.mkdir()
        conversation, other = self.conversations(("Fix checkout rounding", gone, 3), ("Plan the newsletter", self.notes, 1))
        command = f"cd ~/gone && rmdir ~/gone && exec {self.command} resume {self.identifier(conversation)}"
        with Terminal(["/bin/sh", "-c", command], self.box.env, self.project) as screen:
            screen.wait_for("This conversation's folder is gone.", "Choose another folder")
            self.assertNotIn("Use this folder", screen.text())
            screen.press("enter")
            screen.wait_for("Folder:")
            screen.press("~/projects/notes", "enter")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", conversation, self.notes)

    def test_switch_and_login_without_a_name_show_the_accounts(self):
        self.accounts("personal", "work", active="work", signed_out=("client",))
        with self.terminal("switch") as screen:
            screen.wait_for("Switch account", "personal@example.com")
            screen.select("personal")
            screen.select("Not now")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "personal")
        with self.terminal("login") as screen:
            screen.wait_for("Pick a new account, or one to sign in to again.")
            screen.select("client")
            screen.wait_for("Press Enter to finish in the browser")
            screen.press("enter")
            screen.select("Not now")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.active(), "client")
        for command in ("switch", "login"):
            with self.terminal(command) as screen:
                screen.wait_for("esc back")
                screen.press("esc")
                self.assertNotEqual(screen.finish(), 0)  # Cancelled, so the usual error follows.
            self.assertNotEqual(self.script(command, status=None).returncode, 0)
        self.assertEqual(self.active(), "client")

    def test_an_account_can_be_called_menu(self):
        self.accounts("menu", "work", active="work")
        self.script("menu")
        self.assertEqual(self.active(), "menu")

    def test_cancelled_logins_change_nothing(self):
        self.accounts("personal", "work", active="work", signed_out=("client",))
        before = {name: self.login_file(name).read_bytes() for name in ("personal", "work")}
        for account in ("work", "personal", "client", "brand-new"):
            for way in ("ctrl-c", "ctrl-d"):
                with self.subTest(account=account, way=way), self.terminal("login", account) as screen:
                    screen.wait_for("Press Enter to finish in the browser")
                    screen.press(way)
                    self.assertNotEqual(screen.finish(), 0)
                    self.assertIn("nothing changed. The active account is still work.", " ".join(screen.text().split()))
                self.assertEqual(self.active(), "work")
        self.assertEqual({name: self.login_file(name).read_bytes() for name in before}, before)
        self.assertNotIn("brand-new", self.script("list").stdout)
        self.assertIn("client", self.script("list").stdout)

    def test_first_login_cancelled_leaves_no_account(self):
        with self.terminal("login", "work") as screen:
            screen.wait_for("Press Enter to finish in the browser")
            screen.press("ctrl-c")
            self.assertNotEqual(screen.finish(), 0)
        self.assertIsNone(self.active())
        self.assertEqual(self.script("list").stdout, "")

    def test_no_active_account_offers_the_accounts(self):
        self.accounts("personal", "work", active="work")
        self.forget_active()
        with self.terminal("run", "--", "hello") as screen:
            screen.wait_for("Which account?")
            screen.select("personal")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.launches()[-1]["account"], "personal")
        self.assertEqual(self.launches()[-1]["args"], ["hello"])

    # 5. Predictable accounts ----------------------------------------------

    def test_run_with_an_account_keeps_the_active_one(self):
        self.accounts("personal", "work", active="work")
        for arguments in (["run", "personal"], ["run", "personal", "--", "--version"], ["run", "personal", "exec", "hi"]):
            self.script(*arguments)
            self.assertEqual(self.launches()[-1]["account"], "personal")
            self.assertEqual(self.active(), "work")
        self.assertEqual(self.launches()[-2]["args"], ["--version"])
        self.script("run", "--", "hi")
        self.assertEqual(self.launches()[-1]["account"], "work")

    def test_next_never_assumes_that_unknown_quota_is_full(self):
        self.accounts("mystery", "personal", "work", active="work")
        self.quota(work=(92, 30), personal=(55, 30))
        moved = json.loads(self.script("next", "--json").stdout)
        self.assertEqual((moved["active_profile"], moved["switched"]), ("personal", True))
        self.assertIn("45%", moved["detail"])
        # A known quota that is running low still beats an unknown one.
        self.quota(work=(92, 30), personal=(100, 30))
        self.script("work")
        self.assertEqual(json.loads(self.script("next", "--json").stdout)["active_profile"], "work")
        # Unknown is not "used up" either: it comes before accounts at their limit.
        self.quota(work=(100, 30), personal=(100, 30))
        moved = json.loads(self.script("next", "--json").stdout)
        self.assertEqual((moved["active_profile"], moved["detail"]), ("mystery", "quota unknown"))

    def test_next_stays_put_when_nothing_is_known(self):
        self.accounts("mystery", "work", active="work")
        self.quota()
        self.assertIn("staying on 'work'; quota is unknown", self.script("next").stdout)
        self.assertEqual(self.active(), "work")
        self.assertIn("quota is unknown for every account that is ready", self.script("dashboard").stdout)

    # Scripts --------------------------------------------------------------

    def test_nothing_prompts_outside_a_terminal(self):
        self.accounts("work", signed_out=("client",))
        self.conversations(("Fix checkout rounding", self.box.home / "gone", 3))
        for arguments, expected in (
            ([], ""), (["wrok"], "Did you mean work?"), (["resme", "--last"], "Did you mean resume"),
            (["resume", "wrok"], "Did you mean work?"), (["resume", "--last"], "Add --all"),
            (["resume", "--last", "--all"], "--cwd"), (["continue"], "Add --all"), (["status", "client"], "signed out"),
        ):
            with self.subTest(arguments=arguments):
                result = self.script(*arguments, status=None)
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn(expected.lower(), output.lower().replace("not logged in", "signed out"))
                self.assertNotRegex(output, r"\[Y/n\]|Enter a number|\x1b\[")
        self.assertEqual((self.active(), self.launches()), ("work", []))

    def test_errors_say_what_to_do_next(self):
        self.accounts("personal", "work", active="work")
        for command in ("remove", "logout", "switch", "login"):
            result = self.script(command, status=None)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(f"{command} requires", result.stderr)
            self.assertIn("personal, work", result.stderr)
        self.assertIn("letters, numbers", self.script("add", "a b", status=None).stderr + self.script("login", "a b", status=None).stderr)
        self.forget_active()
        self.assertIn(f"{self.command} <profile>", self.script("current", status=None).stderr)

    def test_completion_suggests_commands_accounts_and_options(self):
        self.accounts("personal", "work")
        first = dict(line.split("\t") for line in self.script("__complete", "").stdout.splitlines())
        self.assertLessEqual({"continue", "resume", "switch", "next", "login", "dashboard", "run", "personal", "work"}, set(first))
        self.assertTrue(all(first.values()), first)
        names = [line.split("\t")[0] for line in self.script("__complete", "resume", "").stdout.splitlines()]
        self.assertEqual(names, ["personal", "work"])
        options = [line.split("\t")[0] for line in self.script("__complete", "resume", "work", "--").stdout.splitlines()]
        self.assertLessEqual({"--last", "--all", "--fork", "--cwd", "--search"}, set(options))
        self.assertEqual(self.script("__complete", "resume", "--cwd", "").stdout, "")


@unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
class CodexFlows(Flows, unittest.TestCase):
    command, app, app_program = "codex-switch", "Codex", "codex"
    limit_message = "work is at its limit, resets in 2h"
    json_rows, json_title, json_fields = "conversations", "name", {"id", "name", "cwd", "updated_at"}

    def accounts(self, *names, active=None, signed_out=()):
        self.box.codex_accounts(*names, active=active, signed_out=signed_out)

    def active(self):
        return self.box.codex_active()

    def forget_active(self):
        (self.box.home / ".codex" / ".codex-switch-active").unlink()

    def quota(self, **accounts):
        self.box.codex_quota(**accounts)

    def login_file(self, name):
        return self.box.codex_auth(name)

    def conversations(self, *threads, account=None):
        return self.box.codex_threads(*threads)

    def identifier(self, conversation):
        return conversation

    def conversation_in(self, arguments):
        self.assertEqual(arguments[2], "-C")  # Codex never has to ask for the folder.
        return arguments[1], {"resume": False, "fork": True}[arguments[0]]

    def test_quota_fills_in_while_the_menu_is_open(self):
        self.accounts("personal", "work", active="work")
        self.quota(work=(100, 40), personal=(5, 12))
        with self.terminal(SANDBOX_QUOTA_DELAY="1") as screen:
            screen.select("Switch account")
            screen.wait_for("checking quota…")
            screen.wait_for("5h 95% left · weekly 88% left", "at its limit, resets in 2h")
            screen.press("esc")
            screen.wait_for("Active account: work")
            screen.press("esc")
            self.assertEqual(screen.finish(), 0)

    def test_two_quick_escapes_clear_the_search_and_leave(self):
        self.accounts("work")
        self.conversations(("Fix checkout rounding", self.project, 3))
        with self.terminal("resume") as screen:
            screen.wait_for("Fix checkout rounding")
            screen.press("nothing like it")
            screen.wait_for("Nothing matches.")
            screen.press("\x1b\x1b")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.launches(), [])

    def test_failed_launch_with_an_expired_login_offers_to_sign_in(self):
        self.accounts("personal", "work", active="personal")
        self.quota(work={"expired": True})
        with self.terminal("run", "work", "exec", "hi") as screen:
            screen.wait_for("Codex authentication failed for profile 'work'.", "work is signed out. Sign in now?")
            self.quota()
            screen.press("enter")
            screen.wait_for("Press Enter to finish in the browser")
            screen.press("enter")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual((self.launches()[-1]["account"], self.launches()[-1]["args"]), ("work", ["exec", "hi"]))
        self.assertEqual(self.active(), "personal")

    def test_run_asks_before_sending_a_mistyped_account_as_a_prompt(self):
        self.accounts("personal", "work", active="personal")
        with self.terminal("run", "wrok") as screen:
            screen.wait_for("There is no account called wrok.")
            screen.select("Run Codex as work")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("work")
        with self.terminal("run", "wrok") as screen:
            screen.select("Send “wrok” to Codex as a prompt")
            self.assertEqual(screen.finish(), 0)
        self.assertEqual(self.launches()[-1]["args"], ["wrok"])
        self.script("add", "everyone")
        for arguments in (["exec"], ["e", "hello"], ["something-else"]):  # Commands, and nothing similar.
            with self.terminal("run", "personal", "--", *arguments) as screen:
                self.assertEqual(screen.finish(), 0)
            self.script("personal")
            with self.terminal("run", *arguments) as screen:
                self.assertEqual(screen.finish(), 0)
            self.assertEqual(self.launches()[-1]["args"], arguments)

    def test_switching_does_not_wait_for_the_quota_check(self):
        self.accounts("personal", "work", active="work")
        self.quota(work=(100, 40), personal=(5, 12))
        with self.terminal(SANDBOX_QUOTA_DELAY="4") as screen:
            screen.select("Switch account")
            screen.wait_for("checking quota…")
            started = time.monotonic()
            screen.select("personal")
            screen.wait_for("Open Codex as personal?")
            self.assertLess(time.monotonic() - started, 3)
            screen.select("Open Codex")  # Codex does wait: both could renew the same login.
            screen.wait_for("Finishing the quota check…")
            self.assertEqual(screen.finish(), 0)
        self.assert_launched("personal")

    def test_the_tightest_limit_decides_which_account_is_best(self):
        self.accounts("personal", "work", active="work")
        self.quota(personal=(0, 99), work=(40, 40))
        self.assertIn("already on best profile 'work' (60% quota left)", self.script("next").stdout)

    def test_login_help_and_status_select_nothing(self):
        self.accounts("personal", "work", active="work")
        self.assertIn("Logged in", self.script("login", "personal", "status").stdout)
        self.assertEqual(self.active(), "work")


@unittest.skipIf(os.name == "nt", "claude-switch needs macOS or Linux")
class ClaudeFlows(Flows, unittest.TestCase):
    command, app, app_program = "claude-switch", "Claude Code", "claude"
    limit_message = "work is at its limit, resets in 2h"
    json_rows, json_title = "sessions", "title"
    json_fields = {"id", "title", "cwd", "path", "sources", "updated_at"}

    def accounts(self, *names, active=None, signed_out=()):
        self.box.claude_accounts(*names, active=active, signed_out=signed_out)

    def active(self):
        return self.box.claude_active()

    def forget_active(self):
        registry = self.box.claude_registry()
        (self.box.claude_state / "profiles.json").write_text(json.dumps(dict(registry, active=None)))

    def quota(self, **accounts):
        self.box.claude_quota(**accounts)

    def login_file(self, name):
        return self.box.claude_login(name)

    def conversations(self, *threads, account="work"):
        return [str(self.box.claude_conversation(*thread, account=account)[1]) for thread in threads]

    def identifier(self, conversation):
        return Path(conversation).stem

    def conversation_in(self, arguments):
        self.assertEqual(arguments[0], "--resume")
        return arguments[1], "--fork-session" in arguments

    def test_limit_in_the_conversation_is_enough_to_move_on(self):
        """No quota is known, and the limited account is not even the active one."""
        self.accounts("personal", "work", active="personal")
        conversation, path = self.box.claude_conversation("Fix checkout rounding", self.project, 3, account="work", limit="five_hour")
        with self.terminal("continue") as screen:
            self.assertEqual(screen.finish(), 0)
            self.assertIn("work reached its 5-hour limit, which resets in 2h", screen.text())
            self.assertIn('Continuing "Fix checkout rounding" as personal (quota unknown).', screen.text())
        self.assert_launched("personal", str(path))
        # The limit is remembered, so nothing moves back to that account too early.
        rows = {row["profile"]: row for row in json.loads(self.script("dashboard", "--json").stdout)}
        self.assertEqual((rows["work"]["readiness"], rows["personal"]["readiness"]), ("rate_limited", "ready"))
        self.script("continue")
        self.assert_launched("personal", str(path))

    def test_limit_moves_past_another_profile_of_the_same_account(self):
        self.accounts("spare", "work", active="work")
        self.box.run("claude-switch", "login", "again", SANDBOX_LOGIN_EMAIL="work@example.com")
        self.script("work")
        _, path = self.box.claude_conversation("Fix checkout rounding", self.project, 3, account="work", limit="seven_day")
        self.script("continue")
        self.assert_launched("spare", str(path))

    def test_model_limit_moves_on_without_marking_the_account_as_used_up(self):
        self.accounts("personal", "work", active="work")
        self.quota(work=(10, 10), personal=(60, 60))
        _, path = self.box.claude_conversation("Fix checkout rounding", self.project, 3, account="work", limit="seven_day_overage_included")
        self.script("continue")
        self.assert_launched("personal", str(path))
        rows = {row["profile"]: row["readiness"] for row in json.loads(self.script("dashboard", "--json").stdout)}
        self.assertEqual(rows["work"], "ready")

    def test_a_limit_that_has_reset_no_longer_counts(self):
        self.accounts("personal", "work", active="work")
        self.quota(work=(3, 10), personal=(60, 60))
        _, path = self.box.claude_conversation("Fix checkout rounding", self.project, 400, account="work", limit="five_hour", resets=-60)
        self.script("continue")
        self.assert_launched("work", str(path))

    def test_without_claude_code_says_how_to_go_on(self):
        self.accounts("work")
        result = self.script("status", status=None, CLAUDE_SWITCH_CLAUDE_BIN=str(self.box.root / "missing"))
        self.assertIn("Install Claude Code, or set CLAUDE_SWITCH_CLAUDE_BIN", result.stderr)

    def test_a_newer_reading_overrules_an_older_limit(self):
        self.accounts("personal", "work", active="work")
        _, path = self.box.claude_conversation("Fix checkout rounding", self.project, 30, account="work", limit="five_hour")
        self.quota(work=(5, 10), personal=(60, 60))  # Seen a minute ago, after the limit.
        self.assertNotIn("reached its", self.script("continue").stdout)
        self.assert_launched("work", str(path))

    def test_open_conversation_offers_to_continue_in_a_copy(self):
        self.accounts("work")
        conversation, = self.conversations(("Fix checkout rounding", self.project, 3))
        locks = self.box.claude_state / "resumes"
        locks.mkdir()
        with (locks / self.identifier(conversation)).open("wb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            with self.terminal("resume", "--last") as screen:
                screen.wait_for("open in another window. Continue in a copy?")
                screen.press("enter")
                self.assertEqual(screen.finish(), 0)
        self.assert_launched("work", conversation, fork=True)

    def test_plain_claude_login_can_be_added_and_its_quota_is_known(self):
        self.box.run("claude", "auth", "login")
        now = int(time.time())
        identity = self.box.home / ".claude.json"
        saved = json.loads(identity.read_text())
        saved["cachedUsageUtilization"] = {
            "accountUuid": saved["oauthAccount"]["accountUuid"], "fetchedAtMs": (now - 120) * 1000,
            "utilization": {"five_hour": {"utilization": 30, "resets_at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now + 3700))},
                            "seven_day": None}}
        identity.write_text(json.dumps(saved))
        with self.terminal() as screen:
            screen.select("Use my current Claude login")
            screen.select("Not now")
            self.assertEqual(screen.finish(), 0)
        row, = json.loads(self.script("dashboard", "--json").stdout)
        self.assertEqual((row["profile"], row["active"], row["rate_limits"]["five_hour"]["used_percentage"]), ("default", True, 30))
        # Someone else's reading must never be shown for this account.
        saved["cachedUsageUtilization"]["accountUuid"] = "another-account"
        identity.write_text(json.dumps(saved))
        self.assertEqual(json.loads(self.script("dashboard", "--json").stdout)[0]["rate_limits"], {})

    def test_partly_known_quota_ranks_between_healthy_and_low(self):
        self.accounts("partial", "work", active="partial")
        self.quota(partial=(None, 5), work=(30, 30))
        self.assertEqual(json.loads(self.script("next", "--json").stdout)["active_profile"], "work")
        self.quota(partial=(None, 5), work=(95, 30))
        self.assertEqual(json.loads(self.script("next", "--json").stdout)["active_profile"], "partial")


if __name__ == "__main__":
    unittest.main()
