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
directory = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
directory.mkdir(parents=True, exist_ok=True)
profile = os.environ["CLAUDE_SWITCH_PROFILE"]
with open(os.environ["CLAUDE_SWITCH_TEST_EVENTS"], "a") as out:
    print(json.dumps({
        "args": args,
        "config": str(directory),
        "profile": profile,
        "cwd": os.getcwd(),
        "generation": os.environ.get("CLAUDE_SWITCH_GENERATION"),
        "api_key": os.environ.get("ANTHROPIC_API_KEY"),
        "overrides": any(os.environ.get(key) for key in
                         ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_VERTEX")),
    }), file=out)
account = directory / "test-account.json"
if args[:2] == ["auth", "login"]:
    chosen_email = (os.environ.get("CLAUDE_SWITCH_TEST_LOGIN_EMAIL")
                    or (args[args.index("--email") + 1] if "--email" in args else None))
    if "--console" in args:
        payload = {"authMethod": "api_key", "apiProvider": "firstParty"}
        if chosen_email:
            payload["email"] = chosen_email
    else:
        method = os.environ.get("CLAUDE_SWITCH_TEST_LOGIN_METHOD") or "claude.ai"
        payload = {"authMethod": method, "apiProvider": "firstParty"}
        if method == "claude.ai":
            payload["email"] = chosen_email or (profile + "@example.test")
            payload["subscriptionType"] = "max"
        elif chosen_email:
            payload["email"] = chosen_email
    account.write_text(json.dumps(payload))
elif args[:2] == ["auth", "logout"]:
    account.unlink(missing_ok=True)
elif "auth" in args:
    if os.environ.get("ANTHROPIC_API_KEY"):
        print(json.dumps({
            "loggedIn": True,
            "authMethod": "api_key",
            "apiProvider": "firstParty",
            "apiKeySource": "ANTHROPIC_API_KEY",
            "configDirectory": str(directory),
        }))
        sys.exit(0)
    if os.environ.get("CLAUDE_CODE_USE_BEDROCK"):
        print(json.dumps({
            "loggedIn": True,
            "authMethod": "third_party",
            "apiProvider": "bedrock",
            "configDirectory": str(directory),
        }))
        sys.exit(0)
    identity = json.loads(account.read_text()) if account.is_file() else {"authMethod": "none"}
    provider = "api_key" if any("test-provider-override" in arg for arg in args) else identity["authMethod"]
    print(json.dumps(dict(identity, configDirectory=str(directory),
                          apiProvider=identity.get("apiProvider", "firstParty"),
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

    def call(self, *args, capture_exit=0, env=None, command=SWITCH, input_text=None, cwd=None):
        result = subprocess.run([str(command), *args], env=self.env if env is None else env,
                                cwd=cwd or self.root, capture_output=True, input=input_text, text=True, timeout=10)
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
        self.assertEqual(self.requests()[0]["args"], ["auth", "login", "--email", "example@example.test"])
        self.assertEqual(self.requests()[-2]["args"], ["--model", "sonnet", "prompt with spaces"])
        self.assertEqual(self.requests()[-2]["config"], str(self.profile_directory("second")))
        self.assertEqual(self.requests()[-1]["args"], ["default profile"])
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

    def test_allows_normal_setup_native_auth_console_bare_and_api_profiles(self):
        # Signed-out profiles can be selected and launched so Claude's normal setup routine runs.
        self.call("add", "work")
        switched = self.call("use", "work")
        self.assertIn("signed out", switched.stderr)
        self.call("run", "work")
        self.assertEqual(self.requests()[-1]["args"], [])
        self.assertFalse(self.requests()[-1]["overrides"])

        # Native `auth login` and `auth logout` pass through and rotate generation.
        gen_before = self.registry()["profiles"]["work"]["generation"]
        self.call("run", "work", "--", "auth", "login", "--console")
        self.assertEqual(self.requests()[-1]["args"], ["auth", "login", "--console"])
        gen_after = self.registry()["profiles"]["work"]["generation"]
        self.assertNotEqual(gen_before, gen_after)
        self.call("run", "work", "--", "--settings=test-provider-override")
        self.assertEqual(self.requests()[-1]["args"], ["--settings=test-provider-override"])
        self.call("run", "work", "--", "auth", "logout")
        self.assertEqual(self.requests()[-1]["args"], ["auth", "logout"])

        # `--console` login keeps Console/API auth without logging it back out.
        console = self.call("login", "console-api", "--console")
        self.assertIn("Signed in and selected console-api", console.stdout)
        status = json.loads(self.call("status", "console-api", "--json").stdout)
        self.assertTrue(status["loggedIn"])
        self.assertEqual(status["authMethod"], "api_key")
        self.call("use", "console-api")
        self.call("run", "console-api", "--", "--model", "sonnet")
        self.assertEqual(self.requests()[-1]["args"], ["--model", "sonnet"])

        # Explicit `--claudeai` still rejects non-subscription auth and rolls back.
        bad_sub_env = dict(self.env, CLAUDE_SWITCH_TEST_LOGIN_METHOD="api_key")
        rejected = self.call("login", "sub-only", "--claudeai", env=bad_sub_env, capture_exit=1)
        self.assertIn("api_key", rejected.stderr)

        # `--bare` and `CLAUDE_SWITCH_ALLOW_API_ENV=1` preserve API env vars on demand.
        self.call("login", "sub", "--claudeai")
        self.call("run", "sub", "--", "--bare", "-p", "hi")
        self.assertEqual(self.requests()[-1]["args"], ["--bare", "-p", "hi"])
        self.assertEqual(self.requests()[-1]["api_key"], "ambient-key")
        self.call("run", "sub", "--", "-p", "normal")
        self.assertIsNone(self.requests()[-1]["api_key"])
        self.call("run", "sub", "--", "-p", "opt-in",
                  env=dict(self.env, CLAUDE_SWITCH_ALLOW_API_ENV="1"))
        self.assertEqual(self.requests()[-1]["api_key"], "ambient-key")

        # Dedicated `--api` profiles preserve API env vars across run, status, list, and dashboard.
        self.call("add", "byok", "--api")
        self.assertEqual(self.registry()["profiles"]["byok"]["auth_mode"], "api")
        self.call("run", "byok", "--", "-p", "hello")
        self.assertTrue(self.requests()[-1]["overrides"])
        self.assertEqual(self.requests()[-1]["api_key"], "ambient-key")
        byok_status = json.loads(self.call("status", "byok", "--json").stdout)
        self.assertEqual(byok_status["authMethod"], "api_key")
        self.assertEqual(byok_status["apiKeySource"], "ANTHROPIC_API_KEY")
        listing = self.call("list").stdout
        self.assertIn("byok\tapi_key (ANTHROPIC_API_KEY)", listing)
        self.assertIn("console-api\tapi_key", listing)
        dash_rows = {row["profile"]: row for row in json.loads(self.call("dashboard", "--json").stdout)}
        self.assertEqual(dash_rows["byok"]["readiness"], "api")
        self.assertEqual(dash_rows["byok"]["badge_text"], "API")
        self.assertEqual(dash_rows["console-api"]["readiness"], "api")
        dash_text = self.call("dashboard", "--no-color").stdout
        self.assertIn("[API]", dash_text)
        # Auto-rotation sticks to subscription profiles and never rotates into API billing.
        rot = json.loads(self.call("next", "--json").stdout)
        self.assertEqual(rot["active_profile"], "sub")

    def test_domain_guard_still_enforced_on_locked_profiles(self):
        self.call("login", "corp", "--email", "user@corp.example", "--expect-domain", "corp.example")
        account = self.profile_directory("corp") / "test-account.json"
        account.write_text(json.dumps({"authMethod": "claude.ai", "email": "other@gmail.com", "subscriptionType": "pro"}))
        refused_run = self.call("run", "corp", capture_exit=1)
        self.assertIn("locked to @corp.example", refused_run.stderr)
        refused_use = self.call("use", "corp", capture_exit=1)
        self.assertIn("locked to @corp.example", refused_use.stderr)
        # Native logout still bypasses the guard so the user can recover.
        self.call("run", "corp", "--", "auth", "logout")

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
        self.call("resume", "second", "--search", known, "--last", "--", "--model", "sonnet", cwd=self.project)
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
            blocked = self.call("resume", "second", "--last", capture_exit=1, cwd=self.project)
            self.assertIn("already open", blocked.stderr)
            self.call("resume", "second", "--last", "--fork", cwd=self.project)
        self.assertEqual(self.requests()[-1]["args"], ["--resume", str(transcript), "--fork-session"])

    def test_missing_project_requires_an_explicit_replacement_directory(self):
        self.call("login", "second")
        _, path = self.transcript("second", "Moved conversation", directory=self.root / "old project")
        result = self.call("resume", "second", "--last", "--all", capture_exit=1)
        self.assertIn("--cwd", result.stderr)
        self.call("resume", "second", "--last", "--all", "--cwd", str(self.project))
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
        installed = self.call("--claude", command=REPO / "install.sh",
                              env=dict(self.env, CODEX_SWITCH_INSTALL_DIR=str(target)))
        self.assertTrue(os.access(target / "claude-switch", os.X_OK))
        self.assertIn("resume", self.call("--help", command=target / "claude-switch").stdout)
        self.assertIn("Keep plain `claude` native", installed.stdout)
        self.assertIn("Optional:", installed.stdout)

    def test_shorthand_switching_shell_init_and_unseparated_run_flags(self):
        self.call("login", "personal")
        self.call("login", "second")
        self.call("second")
        self.assertEqual(self.call("current").stdout.strip(), "second")
        self.call("switch", "personal")
        self.assertEqual(self.call("current").stdout.strip(), "personal")
        self.call("run", "--dangerously-skip-permissions")
        self.assertEqual(self.requests()[-1]["profile"], "personal")
        self.assertEqual(self.requests()[-1]["args"], ["--dangerously-skip-permissions"])
        self.call("run", "second", "--dangerously-skip-permissions")
        self.assertEqual(self.requests()[-1]["profile"], "second")
        self.assertEqual(self.requests()[-1]["args"], ["--dangerously-skip-permissions"])
        init_script = self.call("shell-init").stdout
        self.assertIn("claude()", init_script)
        shell_env = dict(self.env, PATH=f"{REPO / 'bin'}:{self.env.get('PATH', '')}")
        wrapped = subprocess.run(
            ["/bin/sh", "-c", f'{init_script}\nclaude --model opus'],
            env=shell_env, cwd=self.root, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(wrapped.returncode, 0, wrapped.stdout + wrapped.stderr)
        self.assertEqual(self.requests()[-1]["profile"], "personal")
        self.assertEqual(self.requests()[-1]["args"], ["--model", "opus"])

    def test_login_email_mismatch_rolls_back_and_duplicate_account_warns(self):
        self.call("login", "default-acct", "--email", "tor@example.test")
        mismatch_env = dict(self.env, CLAUDE_SWITCH_TEST_LOGIN_EMAIL="tor@example.test")
        failed = self.call("login", "marc", "--email", "marc@example.test", env=mismatch_env, capture_exit=1)
        self.assertIn("instead of marc@example.test", failed.stderr)
        listing = self.call("list").stdout
        self.assertIn("default-acct (active)\ttor@example.test (max)", listing)
        self.assertIn("marc\t(signed out)", listing)
        dup = self.call("login", "dup", env=mismatch_env)
        self.assertIn("warning: dup uses the same account (tor@example.test) as default-acct", dup.stderr)

    def test_remove_cleans_up_or_preserves_saved_transcripts(self):
        self.call("login", "active-one")
        self.call("login", "empty-one")
        self.call("login", "with-history")
        self.call("add", "with-settings")
        self.call("use", "active-one")
        session_id, _ = self.transcript("with-history", "Saved research session")
        settings = self.profile_directory("with-settings") / "settings.json"
        settings.write_text('{"model": "sonnet"}')
        refused = self.call("remove", "active-one", capture_exit=1)
        self.assertIn("cannot remove active profile", refused.stderr)
        self.call("remove", "empty-one")
        self.assertFalse(self.profile_directory("empty-one").exists())
        removed_hist = self.call("remove", "with-history")
        self.assertIn("preserved local profile files", removed_hist.stdout)
        self.assertTrue(self.profile_directory("with-history").is_dir())
        resumed = json.loads(self.call("resume", "--search", session_id, "--json").stdout)
        self.assertEqual([row["id"] for row in resumed["sessions"]], [session_id])
        self.call("remove", "with-settings")
        self.assertEqual(settings.read_text(), '{"model": "sonnet"}')

    def test_removal_refuses_a_managed_directory_replaced_with_a_symlink(self):
        self.call("add", "active")
        self.call("add", "linked")
        directory = self.profile_directory("linked")
        directory.rmdir()
        external = self.root / "external configuration"
        external.mkdir()
        keep = external / "notes.txt"
        keep.write_text("keep this file")
        directory.symlink_to(external)

        refused = self.call("remove", "linked", capture_exit=1)
        self.assertIn("managed profile path contains a symlink", refused.stderr)
        self.assertIn("linked", self.registry()["profiles"])
        self.assertEqual(keep.read_text(), "keep this file")
        self.assertFalse(self.events.exists())

    def test_auto_rotate_dashboard_domain_guard_and_shared_default_state(self):
        fake_home = self.root / "fake-home"
        default_claude = fake_home / ".claude"
        (default_claude / "skills" / "demo-skill").mkdir(parents=True)
        (default_claude / "settings.json").write_text(json.dumps({"model": "opus", "theme": "auto"}))
        env = dict(self.env, HOME=str(fake_home))
        self.call("add", "default", "--default", env=env)
        self.call("auth", "default", "--email", "tor@example.test", env=env)
        self.call("login", "marc", "--email", "marc@corp.example", "--expect-domain", "corp.example", env=env)
        marc_dir = self.profile_directory("marc")
        self.assertTrue((marc_dir / "skills").is_symlink())
        self.assertTrue((marc_dir / "settings.json").is_symlink())
        self.assertTrue((marc_dir / "projects").is_symlink())

        # One status line in the shared settings records usage for both profiles.
        now = int(time.time())
        command = json.loads(self.call("usage-config", "default", env=env).stdout)["statusLine"]["command"]
        executable, *args = shlex.split(command)
        profiles = self.registry()["profiles"]
        for name, used in (("default", 20), ("marc", 90)):
            sl_env = dict(env, CLAUDE_SWITCH_PROFILE=name, CLAUDE_SWITCH_GENERATION=profiles[name]["generation"])
            payload = json.dumps({"rate_limits": {"five_hour": {"used_percentage": used, "resets_at": now + 3600}}})
            self.call(*args, command=executable, env=sl_env, input_text=payload)
            self.assertTrue((self.state / "usage" / f"{name}.json").is_file())

        dash_text = self.call("home", "--no-color", env=env).stdout
        self.assertIn("CLAUDE-SWITCH DASHBOARD", dash_text)
        self.assertIn("HIGH USAGE", dash_text)
        rot = json.loads(self.call("next", "--json", env=env).stdout)
        self.assertTrue(rot["switched"])
        self.assertEqual(rot["active_profile"], "default")

        # Domain mismatch rolls back login.
        bad_env = dict(env, CLAUDE_SWITCH_TEST_LOGIN_EMAIL="wrong@gmail.com")
        bad = self.call("login", "corp", "--expect-domain", "corp.example", env=bad_env, capture_exit=1)
        self.assertIn("locked to @corp.example", bad.stderr)

        # Removing a shared profile unlinks symlinks without harming ~/.claude.
        self.call("remove", "marc", env=env)
        self.assertTrue((default_claude / "skills" / "demo-skill").is_dir())
        self.assertTrue((default_claude / "settings.json").is_file())


if __name__ == "__main__":
    unittest.main()
