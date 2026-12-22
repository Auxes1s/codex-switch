#!/usr/bin/env python3
"""Menu, account and conversation logic without a terminal, so it also runs on Windows."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("menu", ROOT / "bin/codex-switch-menu.py")
menu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(menu)
ui, resume, dashboard = menu.ui, menu.resume, menu.dashboard
FIRST = "01a1d6f2-6db7-76b0-a8dc-0c68fdbea1bf"
SECOND = "01a1d6cc-c948-7112-b236-cb02006ecb71"


def pressing(*keys):
    """Replace the keyboard. A None among the keys is a pause, in which updates arrive."""
    remaining = list(keys)

    @contextlib.contextmanager
    def keyboard():
        yield lambda timeout=None: remaining.pop(0)

    return patch.multiple(ui, keyboard=keyboard, supports_arrows=lambda: True, interactive=lambda: True)


class MenuTests(unittest.TestCase):
    rows = [ui.Item(name, name.title(), f"about {name}") for name in ("apple", "banana", "cherry")]

    def choose(self, *keys, rows=None, **options):
        self.output = io.StringIO()
        with pressing(*keys), contextlib.redirect_stdout(self.output):
            return ui.choose("Pick", rows or self.rows, **options)

    def test_arrow_keys_move_wrap_and_choose(self):
        self.assertEqual(self.choose("down", "enter"), "banana")
        self.assertEqual(self.choose("up", "enter"), "cherry")
        self.assertEqual(self.choose("j", "j", "k", "enter"), "banana")
        self.assertEqual(self.choose("end", "enter"), "cherry")
        self.assertEqual(self.choose("pagedown", "home", "enter"), "apple")
        self.assertIsNone(self.choose("escape"))
        self.assertIsNone(self.choose("q"))
        self.assertTrue(self.output.getvalue().endswith("\033[?25h"), "the cursor stayed hidden")

    def test_typing_searches_and_escape_clears_before_leaving(self):
        self.assertEqual(self.choose("c", "h", "enter", search=True), "cherry")
        self.assertEqual(self.choose("x", "enter", "backspace", "down", "enter", search=True), "banana")
        self.assertEqual(self.choose("c", "h", "escape", "enter", search=True), "apple")
        self.assertIsNone(self.choose("q", "escape", "escape", search=True))

    def test_updates_keep_the_chosen_row(self):
        fresh = [None, [ui.Item("new", "New"), *self.rows]]
        self.assertEqual(self.choose("down", None, None, "enter", update=lambda: fresh.pop(0)), "banana")

    def test_long_lists_scroll_inside_the_window(self):
        rows = [ui.Item(number, f"Conversation {number} " + "x" * 200, "yesterday  ~/some/folder", "Group") for number in range(200)]
        size = os.terminal_size((60, 20))
        for position in (0, 7, 199):
            lines = ui.layout("Title", "note", rows, position, "", True, "back", size)
            self.assertLessEqual(len(lines), size.lines - 1)
            with patch.dict(os.environ, NO_COLOR="1"):
                lines = ui.layout("Title", "note", rows, position, "", True, "back", size)
            self.assertEqual(sum(line.startswith(f"{ui.POINTER} Conversation {position} ") for line in lines), 1)
            self.assertLessEqual(max(map(ui.cells, lines)), size.columns - 1)

    def test_windows_console_keys(self):
        typed = iter(["\xe0", "H", "\xe0", "P", "\x00", "I", "\r", "\x1b", "\x08", "a", "é"])
        console = types.SimpleNamespace(kbhit=lambda: True, getwch=lambda: next(typed))
        with patch.dict(sys.modules, msvcrt=console):
            keys = [ui.read_windows_key() for _ in range(8)]
        self.assertEqual(keys, ["up", "down", "pageup", "enter", "escape", "backspace", "a", "é"])
        with patch.dict(sys.modules, msvcrt=types.SimpleNamespace(kbhit=lambda: False)):
            self.assertIsNone(ui.read_windows_key(0.01))
        with patch.dict(sys.modules, msvcrt=types.SimpleNamespace(kbhit=lambda: True, getwch=lambda: "\x03")):
            self.assertRaises(KeyboardInterrupt, ui.read_windows_key)

    def test_nul_is_not_a_terminal_on_windows(self):
        claims_to_be_one = Mock(**{"isatty.return_value": True})
        for modes, expected in (((3, 7), True), ((None, 7), False), ((3, None), False)):
            with self.subTest(modes=modes), patch.object(ui.sys, "stdin", claims_to_be_one), \
                    patch.object(ui.sys, "stdout", claims_to_be_one), patch.object(ui.os, "name", "nt"), \
                    patch.object(ui, "console_mode", side_effect=modes):
                answer = ui.interactive()
            self.assertEqual(answer, expected)

    def test_old_windows_consoles_get_numbers_instead_of_arrows(self):
        for accepted in (True, False):
            with patch.object(ui, "interactive", return_value=True), patch.object(ui.os, "name", "nt"), \
                    patch.object(ui, "enable_windows_ansi", return_value=accepted):
                answer = ui.supports_arrows()
            self.assertEqual(answer, accepted)

    def test_questions_are_never_asked_outside_a_terminal(self):
        with patch.object(ui, "interactive", return_value=False), patch("builtins.input", side_effect=AssertionError):
            self.assertFalse(ui.confirm("Really?"))
            with self.assertRaisesRegex(ValueError, "--cwd <folder>"):
                ui.conversation_folder(None, os.path.join(tempfile.gettempdir(), "no such folder"))

    def test_text_helpers(self):
        self.assertEqual(ui.closest("wrok", ["personal", "work"]), ["work"])
        self.assertEqual(ui.closest("PER", ["personal", "work"]), ["personal"])
        self.assertEqual(ui.closest("--dashbord", ["dashboard"]), ["dashboard"])
        self.assertEqual(ui.closest("zebra", ["personal", "work"]), [])
        self.assertEqual(ui.did_you_mean("wrok", ["work"]), " Did you mean work?")
        self.assertEqual((ui.fit("shorten this", 8), ui.cells("日本")), ("shorten…", 4))
        self.assertNotIn("\x1b", ui.fit("\x1b[2Jtitle", 80))
        self.assertEqual(ui.quota_text([("5h", 82)], unknown=["weekly"]), "5h 82% left · weekly unknown")
        self.assertEqual(ui.quota_text([]), "quota unknown")
        self.assertEqual([ui.ago(time.time() - seconds) for seconds in (5, 300, 7300, 200000)], ["just now", "5m ago", "2h ago", "2d ago"])
        self.assertEqual(ui.ago(None), "unknown date")
        self.assertEqual(ui.short_path(Path.home() / "projects"), os.path.join("~", "projects"))

    def test_an_interrupted_program_never_counts_as_successful(self):
        def call(command):
            signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
            return 0

        with patch.object(ui.subprocess, "call", side_effect=call):
            self.assertEqual(ui.run_program(["login"]), 130)
        with patch.object(ui.subprocess, "call", return_value=0):
            self.assertEqual(ui.run_program(["login"]), 0)


class CodexTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.shop = self.root / "shop"
        self.shop.mkdir()
        self.active = self.root / ".codex"
        self.active.mkdir()
        for name in ("personal", "work"):
            (self.root / f".codex-{name}").mkdir()
            (self.root / f".codex-{name}" / "auth.json").write_text("{}")
        (self.active / ".codex-switch-active").write_text("work\n")
        self.tool = menu.CodexTool(self.active, "codex")
        self.threads = [
            {"id": SECOND, "name": "Plan the newsletter", "cwd": str(self.root), "updated_at": 200},
            {"id": FIRST, "name": "Fix checkout rounding", "cwd": str(self.shop), "updated_at": 100},
        ]

    def profiles(self, **used):
        """Dashboard data for accounts given as (5-hour, weekly) percent used."""
        now = time.time()
        return [dashboard.normalize_profile_data(name, {"status": "ok", "email": name + "@example.com", "rate_limits": {
            "ordinaryUsageAllowed": None not in values and max(values, default=0) < 100, "rateLimits": {
                key: {"usedPercent": value, "windowDurationMins": minutes, "resetsAt": now + 7770}  # 2h 9m 30s
                for key, value, minutes in zip(("primary", "secondary"), values, (300, 10080))}}}, "work", str(self.root), now)
                for name, values in used.items()]

    @contextlib.contextmanager
    def in_folder(self, folder):
        previous = os.getcwd()
        os.chdir(folder)
        try:
            yield
        finally:
            os.chdir(previous)

    def continue_with(self, *arguments, **used):
        """Run `continue` against synthetic quota. Returns what it ran and printed."""
        real_fetch, profiles, runs = dashboard.fetch_all_profiles_dashboard, self.profiles(**used), []

        def fetch(home, *args, **options):
            self.assertTrue(options.get("no_cache"), "a cached quota can hide a new limit")
            with patch.object(dashboard, "normalize_profile_data", side_effect=lambda name, *rest: next(p for p in profiles if p["name"] == name)), \
                    patch.object(dashboard, "query_codex_profile", return_value={"status": "ok"}):
                return real_fetch(home, *args, **options)

        output = io.StringIO()
        with self.in_folder(self.shop), contextlib.redirect_stdout(output), \
                patch.object(resume, "list_conversations", return_value=self.threads), \
                patch.object(dashboard, "fetch_all_profiles_dashboard", side_effect=fetch), \
                patch.object(self.tool, "run", side_effect=lambda *command, **_: runs.append(command) or 0), \
                patch.object(resume, "launch_resume", side_effect=lambda *command, **options: runs.append((command, options)) or 0):
            self.tool.continue_conversation(list(arguments))
        return runs, output.getvalue()

    def test_continue_selects_the_best_account_and_this_folders_conversation(self):
        runs, output = self.continue_with(work=(100, 40), personal=(5, 12))
        (switch, (command, options)) = runs
        self.assertEqual(switch, ("switch", "personal"))
        self.assertEqual((command[1], command[3]), ("personal", FIRST))
        self.assertEqual(options, {"fork": False, "folder": str(self.shop)})
        self.assertIn('Continuing "Fix checkout rounding" as personal (88% quota left).', output)

    def test_continue_stays_when_the_account_still_has_the_most_quota(self):
        runs, _ = self.continue_with(SECOND, "--fork", "--", "--model", "x", work=(5, 5), personal=(50, 50))
        ((command, options),) = runs
        self.assertEqual((command[1], command[3], command[4]), ("work", SECOND, ["--model", "x"]))
        self.assertEqual(options, {"fork": True, "folder": str(self.root)})

    def test_continue_refuses_to_guess_when_every_account_is_limited(self):
        with self.assertRaisesRegex(ValueError, "every account is at its limit; .* resets in 2h"):
            self.continue_with(work=(100, 40), personal=(100, 12))

    def test_an_unconfirmed_account_is_neither_chosen_nor_called_limited(self):
        """Codex can report percentages without saying whether the account may be used."""
        real_profiles = self.profiles

        def profiles(**used):
            found = real_profiles(**used)
            for profile in found:
                if profile["name"] == "personal":
                    profile["readiness"] = "offline"
            return found

        with patch.object(self, "profiles", side_effect=profiles):
            with self.assertRaisesRegex(ValueError, "no other account is known to be ready; work resets in 2h"):
                self.continue_with(work=(100, 40), personal=(5, 12))
            unconfirmed, = [menu.describe(profile) for profile in profiles(personal=(5, 12))]
        self.assertEqual((unconfirmed.state, unconfirmed.needs_login), ("5h 95% left · weekly 88% left · not confirmed", False))

    def test_unknown_quota_ranks_last_and_the_tightest_limit_counts(self):
        ranked = sorted(self.profiles(unknown=(), weekly=(0, 97), steady=(40, 40), low=(85, 10)), key=dashboard.quota_rank)
        self.assertEqual([profile["name"] for profile in ranked], ["steady", "low", "weekly", "unknown"])
        self.assertIsNone(dashboard.quota_left(ranked[-1]))

    def test_rows_describe_each_state(self):
        profiles = self.profiles(work=(18, 32), personal=(100, 4), unknown=())
        self.assertEqual([menu.describe(profile).state for profile in profiles],
                         ["5h 82% left · weekly 68% left", "at its limit, resets in 2h 9m", "quota unknown"])
        for state, words, needs_login in (("signed_out", "signed out", True), ("auth_expired", "sign-in expired", True),
                                          ("offline", "quota could not be checked", False)):
            row = menu.describe(dict(profiles[0], readiness=state, primary=None, secondary=None))
            self.assertEqual((row.state, row.needs_login), (words, needs_login))

    def test_background_quota_check_fills_the_rows_once(self):
        report = json.dumps({"profiles": self.profiles(work=(18, 32), personal=(100, 4))}).encode()
        process = Mock(**{"poll.side_effect": [None, 0]})

        def start(command, stdout, **options):
            stdout.write(report)
            return process

        with patch.object(menu.subprocess, "Popen", side_effect=start) as spawn:
            check = self.tool.updates()
            self.assertEqual([row.state for row in self.tool.accounts()], ["checking quota…"] * 2)
            self.assertIsNone(check())
            self.assertIs(self.tool.updates().__func__, check.__func__)
            self.assertEqual([row.state for row in check()], ["5h 82% left · weekly 68% left", "at its limit, resets in 2h 9m"])
            self.assertIsNone(self.tool.updates())
            spawn.assert_called_once()

    def test_fix_reruns_the_corrected_command(self):
        cases = (
            (["wrok"], "unknown", "wrok", "work", ("work",)),
            (["resume", "wrok", "--last"], "unknown", "wrok", "work", ("resume", "work", "--last")),
            (["resme", "work"], "command", "resme", "resume", ("resume", "work")),
        )
        for command, problem, name, answer, expected in cases:
            with self.subTest(command=command), patch.object(ui, "choose", return_value=answer), \
                    patch.object(self.tool, "run", return_value=0) as run:
                self.assertEqual(menu.fix(self.tool, problem, name, command), 0)
                run.assert_called_once_with(*expected)
        with patch.object(ui, "choose", return_value=None):
            self.assertEqual(menu.fix(self.tool, "unknown", "wrok", ["wrok"]), menu.NOT_FIXED)
            self.assertEqual(menu.fix(self.tool, "prompt", "wrok", ["run", "wrok"]), 1)
        (self.root / ".codex-everyone").mkdir()
        for command in (["run", "exec"], ["run", "e", "hello"]):  # Codex commands are never questioned.
            self.assertEqual(menu.fix(self.tool, "prompt", command[1], command), menu.NOT_FIXED)
        for command, page in (("switch", "switch_account"), ("login", "sign_in"), ("auth", "sign_in")):
            for answer, status in ((0, 0), (None, menu.NOT_FIXED)):
                with self.subTest(command=command, answer=answer), patch.object(ui, page, return_value=answer) as shown:
                    self.assertEqual(menu.fix(self.tool, "no-name", "", [command]), status)
                    shown.assert_called_once_with(self.tool)

    def test_signing_in_for_one_command_keeps_the_active_account(self):
        for command, variables in ((["resume", "work"], {"CODEX_SWITCH_KEEP_ACTIVE": "1"}), (["work"], {})):
            with self.subTest(command=command), patch.object(ui, "confirm", return_value=True), \
                    patch.object(self.tool, "run", return_value=0) as run:
                self.assertEqual(menu.fix(self.tool, "signed-out", "work", command), 0)
                self.assertEqual(run.call_args_list[0].args, ("login", "work"))
                self.assertEqual(run.call_args_list[0].kwargs, variables)

    def test_menu_and_fixes_need_a_terminal(self):
        with patch.object(ui, "interactive", return_value=False):
            self.assertEqual(menu.main([str(self.active), "codex", "menu"]), menu.NOT_FIXED)
            self.assertEqual(menu.main([str(self.active), "codex", "fix", "unknown", "wrok", "wrok"]), menu.NOT_FIXED)

    def test_new_account_names(self):
        self.assertIsNone(self.tool.name_problem("client.a"))
        for name, reason in (("work", "already"), ("next", "command"), ("continue", "command"), ("a b", "Use letters"), ("../x", "Use letters")):
            self.assertIn(reason, self.tool.name_problem(name))


if __name__ == "__main__":
    unittest.main()
