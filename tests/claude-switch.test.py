#!/usr/bin/env python3
"""Exercise Claude profile launches, local resume, and cached usage."""

from contextlib import redirect_stdout
import fcntl
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid


REPO = Path(__file__).resolve().parents[1]
SWITCH = REPO / "bin/claude-switch"
SPEC = importlib.util.spec_from_loader("claude_switch", importlib.machinery.SourceFileLoader(
    "claude_switch", str(SWITCH)))
switch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(switch)


CLAUDE_STUB = """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
directory = Path(os.environ["CLAUDE_CONFIG_DIR"])
profile = os.environ["CLAUDE_SWITCH_PROFILE"]
with open(os.environ["CLAUDE_SWITCH_TEST_EVENTS"], "a") as out:
    print(json.dumps({"args": args, "config": str(directory), "profile": profile, "cwd": os.getcwd(),
                      "overrides": any(os.environ.get(key) for key in
                                       ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_VERTEX"))}), file=out)
account = directory / "test-account.json"
if args[:2] == ["auth", "login"]:
    assert "--claudeai" in args
    account.write_text(json.dumps({"authMethod": "claude.ai", "email": profile + "@example.test"}))
elif args[:2] == ["auth", "logout"]:
    account.unlink(missing_ok=True)
elif "auth" in args:
    identity = json.loads(account.read_text()) if account.is_file() else {"authMethod": "none"}
    provider = "api_key" if any("test-provider-override" in arg for arg in args) else identity["authMethod"]
    print(json.dumps(dict(identity, configDirectory=str(directory), apiProvider="firstParty",
                          loggedIn=account.is_file(), authMethod=provider)))
    sys.exit(0 if account.is_file() else 1)
elif os.environ.get("CLAUDE_SWITCH_TEST_EXIT"):
    sys.exit(int(os.environ["CLAUDE_SWITCH_TEST_EXIT"]))
"""


class ClaudeSwitchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="claude-switch-tests-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.state = self.root / "switch state"
        self.events = self.root / "events.jsonl"
        self.project = self.root / "project with spaces"
        self.project.mkdir()
        self.binary = self.root / "fake claude"
        self.binary.write_text(CLAUDE_STUB)
        self.binary.chmod(0o700)
        self.env = dict(os.environ, CLAUDE_SWITCH_STATE_DIR=str(self.state),
                        CLAUDE_SWITCH_CLAUDE_BIN=str(self.binary), CLAUDE_SWITCH_TEST_EVENTS=str(self.events),
                        CLAUDE_CONFIG_DIR=str(self.root / "unrelated"), ANTHROPIC_API_KEY="ambient-key",
                        CLAUDE_CODE_OAUTH_TOKEN="ambient-token", CLAUDE_CODE_USE_VERTEX="1")

    def call(self, *args, capture_exit=0, env=None, command=SWITCH, input_text=None):
        result = subprocess.run([str(command), *args], env=self.env if env is None else env,
                                cwd=self.root, capture_output=True, input=input_text, text=True, timeout=10)
        self.assertEqual(result.returncode, capture_exit, result.stdout + result.stderr)
        return result

    def profile_directory(self, name):
        return self.state / "profiles" / name

    def registry(self):
        return json.loads((self.state / "profiles.json").read_text())

    def requests(self):
        return [json.loads(line) for line in self.events.read_text().splitlines()]

    def transcript(self, name, title, *, session_id=None, directory=None, noise=False):
        session_id = session_id or str(uuid.uuid4())
        path = self.profile_directory(name) / "projects" / "encoded-project" / (session_id + ".jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        entries = [{"type": "user", "cwd": str(directory or self.project), "sessionId": session_id,
                    "message": {"role": "user", "content": [{"type": "text", "text": "Opening question"}]}}]
        if noise:
            entries.append({"type": "progress", "size": "x" * (180 * 1024)})
        entries.append({"type": "custom-title", "customTitle": title, "sessionId": session_id})
        path.write_text("".join(json.dumps(entry) + "\n" for entry in entries) + "{incomplete")
        return session_id, path

    def test_default_profile_leaves_native_config_variable_unset(self):
        with patch.dict(os.environ, self.env), patch.object(Path, "home", return_value=self.root):
            store = switch.Store()
            store.add("personal", default=True)
            name, profile = switch.select(store.read(), None)
            self.assertNotIn("CLAUDE_CONFIG_DIR", switch.native_environment(store, name, profile))
            self.assertEqual(switch.config_directory(profile), self.root / ".claude")
            self.assertIsNone(self.registry()["profiles"]["personal"]["config_dir"])

    def test_named_logins_select_independent_native_configs_and_preserve_arguments(self):
        self.call("login", "personal", "--email", "example@example.test")
        self.call("login", "second")
        self.call("use", "personal")
        self.call("run", "second", "--", "--model", "sonnet", "prompt with spaces",
                  env=dict(self.env, CLAUDE_SWITCH_TEST_EXIT="23"), capture_exit=23)
        self.call("run", "--", "default profile")
        self.assertEqual(self.call("current").stdout.strip(), "personal")
        self.assertTrue(all(not row["overrides"] for row in self.requests()))
        self.assertEqual(self.requests()[0]["args"], ["auth", "login", "--claudeai", "--email", "example@example.test"])
        self.assertEqual(self.requests()[-3]["args"], ["--model", "sonnet", "prompt with spaces"])
        self.assertEqual(self.requests()[-3]["config"], str(self.profile_directory("second")))
        self.assertEqual(self.requests()[-1]["config"], str(self.profile_directory("personal")))
        status = json.loads(self.call("status", "second", "--json").stdout)
        self.assertEqual(status["email"], "second@example.test")

    def test_attach_an_existing_root_and_reject_duplicate_or_linked_auth(self):
        directory = self.root / "existing config"
        directory.mkdir()
        self.call("add", "work", "--config-dir", str(directory))
        alias = self.root / "config alias"
        alias.symlink_to(directory)
        duplicate = self.call("add", "other", "--config-dir", str(alias), capture_exit=1)
        self.assertIn("already assigned", duplicate.stderr)
        self.assertEqual(self.registry()["profiles"]["work"]["config_dir"], str(directory))
        (directory / ".credentials.json").symlink_to(self.root / "other account")
        refused = self.call("status", "work", capture_exit=1)
        self.assertIn("linked", refused.stderr)
        self.assertFalse(self.events.exists())

    def test_guards_signed_out_and_overridden_subscription_launches(self):
        self.call("add", "work")
        refused = self.call("run", "work", capture_exit=1)
        self.assertIn("signed out", refused.stderr)
        self.call("login", "work")
        refused = self.call("run", "work", "--", "--settings=test-provider-override", capture_exit=1)
        self.assertIn("api_key", refused.stderr)
        self.assertEqual(self.requests()[-1]["args"], ["--settings=test-provider-override", "auth", "status", "--json"])

    def test_running_while_a_login_is_changing_is_refused(self):
        self.call("login", "work")
        requests = self.requests()
        with (self.state / "auth/work").open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            refused = self.call("run", "work", capture_exit=1)
        self.assertIn("authentication is already changing", refused.stderr)
        self.assertEqual(self.requests(), requests)

    def test_picker_lists_read_only_and_loads_source_transcript_in_original_project(self):
        self.call("login", "personal")
        self.call("login", "second")
        known, path = self.transcript("personal", "Thesis \x1b[2Jbindings", noise=True)
        self.transcript("second", "Other topic")
        registry = self.registry()
        events = self.events.read_bytes()
        listing = json.loads(self.call("resume", "second", "--search", "THESIS project", "--json").stdout)
        found = listing["sessions"]
        self.assertEqual([(row["id"], row["sources"]) for row in found], [(known, ["personal"])])
        self.assertNotIn("\x1b", found[0]["title"])
        self.assertIn("Thesis", self.call("resume", "second", "--search", "Thesis").stdout)
        self.assertEqual(self.events.read_bytes(), events)
        self.call("resume", "second", "--search", known, "--last", "--", "--model", "sonnet")
        self.assertEqual(self.requests()[-1]["args"], ["--resume", str(path), "--model", "sonnet"])
        self.assertEqual(self.requests()[-1]["cwd"], str(self.project))
        self.assertEqual(self.requests()[-1]["profile"], "second")
        self.assertEqual(self.registry(), registry)

    def test_picker_applies_interactive_search_and_can_cancel(self):
        self.call("add", "personal")
        session, _ = self.transcript("personal", "Specific title")
        self.transcript("personal", "Another conversation")
        sessions = switch.discover(self.registry()["profiles"])
        with redirect_stdout(io.StringIO()), patch("builtins.input", side_effect=["/specific", "1"]):
            self.assertEqual(switch.pick_session(sessions, "", "personal")["id"], session)
        with redirect_stdout(io.StringIO()), patch("builtins.input", return_value="q"):
            self.assertIsNone(switch.pick_session(sessions, "", "personal"))
        self.assertFalse(self.events.exists())

    def test_same_transcript_is_locked_and_fork_can_proceed(self):
        self.call("login", "second")
        session_id, transcript = self.transcript("second", "Open conversation")
        locks = self.state / "resumes"
        locks.mkdir()
        with (locks / session_id).open("wb") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            blocked = self.call("resume", "second", "--last", capture_exit=1)
            self.assertIn("already open", blocked.stderr)
            self.call("resume", "second", "--last", "--fork")
        self.assertEqual(self.requests()[-1]["args"], ["--resume", str(transcript), "--fork-session"])

    def test_missing_project_requires_an_explicit_replacement_directory(self):
        self.call("login", "second")
        _, path = self.transcript("second", "Moved conversation", directory=self.root / "old project")
        result = self.call("resume", "second", "--last", capture_exit=1)
        self.assertIn("--cwd", result.stderr)
        self.call("resume", "second", "--last", "--cwd", str(self.project))
        self.assertEqual(self.requests()[-1]["args"], ["--resume", str(path)])
        self.assertEqual(self.requests()[-1]["cwd"], str(self.project))

    def test_statusline_preserves_output_and_never_attributes_old_or_expired_usage(self):
        self.call("login", "work")
        directory = self.profile_directory("work")
        settings = directory / "settings.json"
        settings.write_text(json.dumps({"statusLine": {"type": "command", "command": "cat", "padding": 2},
                                        "model": "sonnet"}))
        original = settings.read_bytes()
        config = json.loads(self.call("usage-config", "work").stdout)["statusLine"]
        self.assertEqual(config["padding"], 2)
        self.assertEqual(settings.read_bytes(), original)
        generation = self.registry()["profiles"]["work"]["generation"]
        environment = dict(self.env, CLAUDE_SWITCH_PROFILE="work", CLAUDE_SWITCH_GENERATION=generation)
        now = int(time.time())
        incoming = json.dumps({"rate_limits": {"five_hour": {"used_percentage": 0, "resets_at": now + 60},
                                               "seven_day": {"used_percentage": 75, "resets_at": now - 1}},
                               "unrelated": "ignored by collector"}) + "\n"
        executable, *args = shlex.split(config["command"])
        output = self.call(*args, env=environment, command=executable, input_text=incoming)
        self.assertEqual(output.stdout, incoming)
        summary = json.loads(self.call("dashboard", "--json").stdout)[0]["rate_limits"]
        self.assertEqual(summary["five_hour"]["used_percentage"], 0)
        self.assertNotIn("seven_day", summary)
        self.assertNotIn("unrelated", (self.state / "usage/work.json").read_text())
        self.call("logout", "work")
        self.call(*args, env=environment, command=executable, input_text=incoming)
        self.assertEqual(json.loads(self.call("dashboard", "--json").stdout)[0]["rate_limits"], {})

    def test_posix_installer_includes_the_companion(self):
        target = self.root / "install bin"
        self.call("--claude", command=REPO / "install.sh", env=dict(self.env, CODEX_SWITCH_INSTALL_DIR=str(target)))
        self.assertTrue(os.access(target / "claude-switch", os.X_OK))
        self.assertIn("resume", self.call("--help", command=target / "claude-switch").stdout)


if __name__ == "__main__":
    unittest.main()
