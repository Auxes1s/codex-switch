#!/usr/bin/env python3
"""The installer in a throwaway home: what it sets up, and that it asks first."""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))
if os.name != "nt":
    from sandbox import REPO, Sandbox
    from terminal import Terminal

FISH = os.environ.get("SWITCH_TEST_FISH") or shutil.which("fish")


@unittest.skipIf(os.name == "nt", "install.ps1 is covered by codex-switch.test.ps1")
class InstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="switch-install-")
        self.addCleanup(temporary.cleanup)
        self.box = box = Sandbox(temporary.name)
        # The commands must come from the installation, not from this checkout.
        box.env["PATH"] = os.pathsep.join([str(box.root / "programs"), str(Path(sys.executable).parent), "/usr/bin", "/bin"])
        box.env["SHELL"] = "/bin/zsh"
        self.bin = box.home / ".local" / "bin"
        self.zshrc = box.home / ".zshrc"
        self.settings = box.home / ".claude" / "settings.json"
        self.settings.parent.mkdir()
        self.zshrc.write_text("# mine\nexport KEEP=this")
        self.settings.write_text(json.dumps({"model": "opus", "outputStyle": "café ☕", "statusLine": {
            "type": "command", "command": "echo mine", "padding": 1}}, ensure_ascii=False))
        self.settings.chmod(0o640)
        self.before = self.contents()

    def contents(self):
        return {path: path.read_bytes() for path in (self.zshrc, self.settings)}

    def install(self, *arguments, status=0, **variables):
        return self.box.run(REPO / "install.sh", *arguments, status=status, **variables).stdout

    def install_in_terminal(self, *answers):
        """Answer each question in order, and return what was shown."""
        with Terminal([REPO / "install.sh"], self.box.env, REPO, rows=60, columns=130) as screen:
            for question, key in answers:
                screen.wait_for(question)
                screen.press(*key)
            self.assertEqual(screen.finish(), 0, screen.text())
            return screen.text()

    def status_line(self, payload=None, **variables):
        """Run the configured status line the way Claude Code does."""
        command = json.loads(self.settings.read_text())["statusLine"]["command"]
        return subprocess.run(["/bin/sh", "-c", command], input=json.dumps(payload or {}), env=dict(self.box.env, **variables),
                              capture_output=True, text=True, timeout=30).stdout

    def test_one_command_sets_up_everything_after_asking(self):
        shown = self.install_in_terminal(
            ("Should plain `codex` use the account you select?", ["y", "enter"]), ("Add it now?", ["enter"]), ("Edit that file?", ["enter"]))
        self.assertIn("Installed codex-switch and claude-switch to", shown)
        self.assertIn('export PATH="$HOME/.local/bin:$PATH"', shown)
        self.assertTrue(self.zshrc.read_text().startswith("# mine\nexport KEEP=this\n"))
        settings = json.loads(self.settings.read_text())
        self.assertEqual((settings["model"], settings["statusLine"]["padding"]), ("opus", 1))
        self.assertIn('"café ☕"', self.settings.read_text(encoding="utf-8"))
        self.assertEqual(self.settings.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.status_line(), "mine\n")
        if not Path("/bin/zsh").exists():
            return
        # A new terminal has both commands, Tab completion and routed `codex`.
        self.box.env["PATH"] = os.pathsep.join([str(self.box.root / "programs"), "/usr/bin", "/bin"])
        with Terminal(["/bin/zsh", "-i"], self.box.env, self.box.project) as screen:
            screen.press("PS1='ready> '; clear", "enter")
            screen.wait_for("ready>")
            screen.press("codex-switch login work", "enter")
            screen.wait_for("Press Enter to finish")
            screen.press("enter")
            screen.wait_for("Signed in and selected Codex profile: work")
            screen.press("codex hello", "enter")
            screen.wait_for("Codex opens as work")
            for typed, completed in (("codex-switch cont", "codex-switch continue"), ("codex-switch switch wo", "codex-switch switch work"),
                                     ("claude-switch resume --la", "claude-switch resume --last")):
                screen.press("\x15clear", "enter")
                screen.press(typed, "tab")
                screen.wait_for(completed)

    def test_declined_edits_leave_every_file_alone(self):
        shown = self.install_in_terminal(
            ("Should plain `codex` use the account you select?", ["n", "enter"]), ("Add it now?", ["n", "enter"]), ("Edit that file?", ["n"]))
        self.assertNotIn("codex-switch shell-init", shown)
        self.assertEqual(self.contents(), self.before)
        self.assertEqual(sorted(path.name for path in self.box.home.iterdir()), [".claude", ".local", ".zshrc", "projects"])
        self.assertTrue(os.access(self.bin / "codex-switch", os.X_OK) and os.access(self.bin / "claude-switch", os.X_OK))

    def test_interrupting_the_installer_edits_nothing(self):
        with Terminal([REPO / "install.sh"], self.box.env, REPO) as screen:
            screen.wait_for("Should plain `codex`")
            screen.press("ctrl-c")
            self.assertIn(screen.finish(), (130, -signal.SIGINT))
        self.assertEqual(self.contents(), self.before)

    def test_outside_a_terminal_nothing_is_edited(self):
        shown = self.install()
        self.assertIn('eval "$(codex-switch shell-init)"', shown)
        self.assertIn("claude-switch usage-config --install", shown)
        self.assertEqual(self.contents(), self.before)
        refused = self.box.run(self.bin / "claude-switch", "usage-config", "--install", status=1)
        self.assertIn("Left unchanged", refused.stdout)
        self.assertEqual(self.contents(), self.before)

    def test_yes_makes_the_edits_once(self):
        self.install("--yes")
        after = self.contents()
        self.assertNotEqual(after, self.before)
        again = self.install("--yes")
        self.assertIn("already set up", again)
        self.assertIn("already on", again)
        self.assertEqual(self.contents(), after)
        self.assertEqual(sorted(path.name for path in self.bin.iterdir() if path.name != "__pycache__"), sorted([
            "claude-switch", "codex-switch", "codex-switch-dashboard.py", "codex-switch-diagnose.py", "codex-switch-menu.py",
            "codex-switch-migrate.py", "codex-switch-resume.py", "switch-completion.bash", "switch-completion.fish",
            "switch-completion.zsh", "switch-ui.py"]))

    def test_each_command_can_be_installed_alone(self):
        self.assertIn("Run claude-switch to open the menu.", self.install("--claude"))
        self.assertFalse((self.bin / "codex-switch").exists())
        self.assertIn("continue", self.box.run(self.bin / "claude-switch", "--help").stdout)
        shutil.rmtree(self.bin)
        self.assertIn("Run codex-switch to open the menu.", self.install("--codex"))
        self.assertFalse((self.bin / "claude-switch").exists())
        self.install("--both", status=64)

    def test_unusual_install_folder_is_quoted(self):
        folder = self.box.home / 'my "own" $tools `here`'
        self.install("--yes", CODEX_SWITCH_INSTALL_DIR=str(folder))
        if Path("/bin/zsh").exists():
            found = self.box.run("/bin/zsh", "-i", "-c", "whence -p codex-switch claude-switch").stdout.split("\n")
            self.assertEqual(found[:2], [str(folder / "codex-switch"), str(folder / "claude-switch")])

    def test_bash_setup_and_completion(self):
        self.box.env["SHELL"] = "/bin/bash"
        profile = self.box.home / (".profile" if sys.platform == "darwin" else ".bashrc")
        profile.write_text("# existing\n")
        self.install("--yes")
        self.assertIn("switch-completion.bash", profile.read_text())
        self.assertFalse((self.box.home / ".bash_profile").exists(), "a new file would hide the existing .profile")
        with Terminal(["/bin/bash", "--login" if sys.platform == "darwin" else "-i"], self.box.env, self.box.project) as screen:
            screen.press("PS1='ready> '; clear", "enter")
            screen.wait_for("ready>")
            screen.press("codex-switch login work", "enter")
            screen.wait_for("Press Enter to finish")
            screen.press("enter")
            screen.wait_for("Signed in and selected")
            for typed, completed in (("codex-switch resume wo", "codex-switch resume work"), ("claude-switch cont", "claude-switch continue")):
                screen.press("\x15clear", "enter")
                screen.press(typed, "tab")
                screen.wait_for(completed)

    @unittest.skipUnless(FISH, "fish is not installed")
    def test_fish_setup_routing_and_completion(self):
        self.box.env["SHELL"] = FISH
        self.install("--yes")
        self.assertTrue((self.box.home / ".config/fish/conf.d/codex-switch.fish").is_file())
        self.box.run(self.bin / "codex-switch", "login", "work")

        def fish(code):
            return self.box.run(FISH, "-c", code).stdout.splitlines()

        self.assertIn("Codex opens as work", fish("codex hello")[0])
        self.assertEqual(fish("complete -C 'codex-switch resume wo'"), ["work\taccount"])
        self.assertIn("continue", [line.split("\t")[0] for line in fish("complete -C 'claude-switch '")])

    def test_quota_tracking_records_managed_sessions_and_leaves_plain_ones_alone(self):
        self.settings.write_text("{}")
        self.install("--yes")
        claude_switch = self.bin / "claude-switch"
        self.box.run(claude_switch, "add", "default", "--default")
        self.box.run(claude_switch, "login", "work")
        payload = {"rate_limits": {"five_hour": {"used_percentage": 37, "resets_at": int(time.time()) + 3600}}}
        self.assertEqual(self.status_line(payload), "", "plain claude shows a new status line")
        generation = self.box.claude_registry()["profiles"]["work"]["generation"]
        shown = self.status_line(payload, CLAUDE_SWITCH_PROFILE="work", CLAUDE_SWITCH_GENERATION=generation)
        self.assertEqual(shown, "work | 5h 37%\n")
        rows = {row["profile"]: row["rate_limits"] for row in json.loads(self.box.run(claude_switch, "dashboard", "--json").stdout)}
        self.assertEqual(rows["work"]["five_hour"]["used_percentage"], 37)
        self.assertEqual(rows["default"], {})

    def test_quota_tracking_covers_every_settings_file_without_splitting_shared_ones(self):
        self.install()
        claude_switch = self.bin / "claude-switch"
        self.box.run(claude_switch, "login", "alone")
        own = self.box.claude_state / "profiles" / "alone" / "settings.json"
        self.box.run(claude_switch, "usage-config", "--install", "--yes")
        self.assertIn("--managed-only", own.read_text())
        self.assertEqual(self.contents(), self.before)  # ~/.claude belongs to no account yet.
        # Once ~/.claude is an account, new profiles share its settings file.
        self.box.run(claude_switch, "add", "default", "--default")
        self.settings.unlink()
        self.box.run(claude_switch, "login", "work")
        self.box.run(claude_switch, "usage-config", "--install", "--yes")
        shared = self.box.claude_state / "profiles" / "work" / "settings.json"
        self.assertEqual(shared.resolve(), self.settings.resolve())
        self.assertIn("statusline", shared.read_text())

    def test_reinstalling_elsewhere_does_not_chain_the_recorder_to_itself(self):
        self.install("--yes")
        other = self.box.home / "elsewhere"
        self.install("--yes", CODEX_SWITCH_INSTALL_DIR=str(other))
        command = json.loads(self.settings.read_text())["statusLine"]["command"]
        self.assertEqual(command, f"{other / 'claude-switch'} statusline '--chain=echo mine'")

    def test_menu_offers_quota_tracking_when_it_is_off(self):
        self.install()
        self.box.env["PATH"] = os.pathsep.join([str(self.bin), self.box.env["PATH"]])
        self.box.run("claude-switch", "add", "default", "--default")
        with Terminal(["claude-switch"], self.box.env, self.box.project, rows=50) as screen:
            screen.select("Check quota")
            screen.select("Turn on quota tracking")
            screen.wait_for("Edit that file? [Y/n]")
            screen.press("y")
            screen.wait_for("Quota tracking is on.", "Active account: default")
            screen.select("Check quota")
            screen.wait_for("What next?")
            self.assertNotIn("Turn on quota tracking", screen.text())
            screen.press("esc")
            self.assertEqual(screen.finish(), 0)


if __name__ == "__main__":
    unittest.main()
