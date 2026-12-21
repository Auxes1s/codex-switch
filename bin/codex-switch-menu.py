#!/usr/bin/env python3
"""The codex-switch menu, `continue`, and the fixes offered when a command cannot run.

Usage: codex-switch-menu.py <active home> <codex binary> <action> [arguments...]

Both launchers call this, and it runs them again to act on accounts, so that
credential checks and native Codex launches stay in one place per platform.
"""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("resume", HERE / "codex-switch-resume.py")
resume = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(resume)
dashboard, ui = resume.dashboard, resume.ui

NOT_FIXED = 199  # Tells the launcher to report the original problem as usual.
WINDOW_NAMES = {"5-Hour Limit": "5h", "Weekly Limit": "weekly"}
# `run` passes these on to Codex, so they are never taken for a mistyped account.
CODEX_COMMANDS = {
    "a", "agents", "app", "app-server", "apply", "archive", "cloud", "completion", "debug", "delete", "doctor", "e",
    "exec", "exec-server", "features", "fork", "mcp", "mcp-server", "migrate-nfs-db", "migrate-rollouts", "plugin",
    "queue", "remote-control", "review", "sandbox", "unarchive", "update",
}


def describe(profile):
    """An Account row for one profile of the dashboard's data."""
    state, now = profile["readiness"], time.time()
    if state in ("signed_out", "auth_expired"):
        return ui.Account(profile["name"], "", "signed out" if state == "signed_out" else "sign-in expired", True)
    windows = [window for window in (profile["primary"], profile["secondary"]) if window]
    limited = ""
    if state == "rate_limited":
        reset = dashboard.get_effective_reset_epoch(profile)
        limited = "resets " + dashboard.format_countdown(reset, now) if reset != float("inf") else "reset time unknown"
    quota = "quota could not be checked" if state == "offline" and not windows else ui.quota_text(
        [(WINDOW_NAMES.get(window["name"], window["name"]), window["remaining_percent"]) for window in windows], limited)
    if state == "offline" and windows:
        quota += " · not confirmed"  # Codex reported figures, but not whether the account may be used.
    return ui.Account(profile["name"], profile["email"] if "@" in (profile["email"] or "") else "", quota)


class CodexTool:
    """What the shared menus in switch-ui.py need to know about Codex accounts."""

    name, app = "codex-switch", "Codex"

    def __init__(self, active_home, codex_bin):
        self.active_home, self.codex_bin = Path(active_home), codex_bin
        self.home = str(self.active_home.parent)
        self.live = None      # Profiles from the last quota check, or None.
        self.checking = None  # A background check as (process, output file), or None.

    def profile_home(self, name):
        return f"{self.active_home}-{name}"

    def names(self):
        return dashboard.list_profiles(self.home)

    def active(self):
        name = dashboard.get_active_profile(self.home)
        return name if name in self.names() else None

    def accounts(self):
        if self.live:
            return [describe(profile) for profile in self.live]
        rows = []
        for name in self.names():
            saved = dashboard.read_local_auth_metadata(self.profile_home(name))
            rows.append(ui.Account(name, saved["email"] or "", "checking quota…") if saved["exists"]
                        else ui.Account(name, "", "signed out", True))
        return rows

    def updates(self):
        """Check quota in the background, so that the menu opens at once."""
        if self.live:
            return None
        if not self.checking:
            output = tempfile.TemporaryFile()
            # A group of its own keeps Ctrl-C in the menu from ending the check halfway.
            group = {"creationflags": 0x200} if os.name == "nt" else {"start_new_session": True}
            self.checking = subprocess.Popen(
                [sys.executable, str(HERE / "codex-switch-dashboard.py"), "--home-dir", self.home,
                 "--codex-bin", self.codex_bin, "--json"],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL, **group), output
        return self.finished_check

    def finished_check(self):
        """The accounts with their quota once the background check is done, or None."""
        if not self.checking or self.checking[0].poll() is None:
            return None
        with self.checking[1] as output:
            output.seek(0)
            report = output.read()
        self.checking = None
        try:
            self.live = json.loads(report)["profiles"]
        except (KeyError, TypeError, ValueError):
            return None
        return self.accounts()

    def settle(self):
        """Wait for a running quota check before Codex uses the same saved login.

        Two processes that renew one login at the same moment can invalidate it.
        """
        if self.checking:
            with ui.waiting("Finishing the quota check…"):
                self.checking[0].wait()
            self.finished_check()

    def run(self, *arguments, **variables):
        """Run codex-switch itself and return its exit status."""
        if arguments[0] != "switch":  # Selecting an account does not use its login.
            self.settle()
        command, env = resume.launcher(self.active_home, self.codex_bin)
        return ui.run_program([*command, *arguments], env=dict(env, **variables))

    def name_problem(self, name):
        if name.lower() in dashboard.RESERVED_COMMANDS:
            return f"{name} is a codex-switch command. Choose another name."
        if not dashboard.valid_profile_name(name):
            return "Use letters, numbers, dots, underscores or hyphens."
        return f"There is already an account called {name}." if os.path.lexists(self.profile_home(name)) else None

    def switch(self, name):
        return self.run("switch", name) == 0

    def login(self, name, activate=True):
        self.live = None
        return self.run("login", name, **({} if activate else {"CODEX_SWITCH_KEEP_ACTIVE": "1"})) == 0

    def other_accounts(self):
        return [ui.new_account_item(self)]

    def open(self):
        return self.run("run", "--")

    def attempt(self, action):
        """Run a menu action. A problem is shown and leads back to the menu."""
        try:
            return action()
        except (ValueError, RuntimeError, OSError) as error:
            print(f"codex-switch: {error}", file=sys.stderr)
            return None

    def internal(self, *arguments):
        return ["--active-home", str(self.active_home), "--codex-bin", self.codex_bin, *arguments]

    def signed_in(self, name):
        return bool(name) and dashboard.read_local_auth_metadata(self.profile_home(name))["exists"]

    def resume(self):
        active = self.active()
        if not self.signed_in(active):
            choice = ui.pick_account(self, "Resume with which account?")
            if choice is None or not ui.use_account(self, choice):
                return None
            active = self.active()
        self.settle()
        return self.attempt(lambda: resume.resume(*resume.parse_arguments(self.internal("--profile", active))))

    def carry_on(self):
        self.settle()
        return self.attempt(lambda: self.continue_conversation([]))

    def continue_conversation(self, argv):
        """Reopen the last conversation here on the account with the most quota left."""
        args, native_args = resume.parse_arguments(self.internal(*argv), "continue")
        # Any signed-in account can list the shared conversations.
        args.profile = next(filter(self.signed_in, [self.active(), *self.names()]), None)
        if not args.profile:
            raise ValueError("no account is signed in. Sign in with: codex-switch login <profile>")
        conversations = resume.find_conversations(args)
        thread = resume.wanted_conversation(args, conversations, "Continue a conversation on the best account")
        if not thread:
            return None
        folder, cancelled = resume.conversation_folder(args, thread, conversations)
        if cancelled:
            return None
        with ui.waiting("Checking the quota of every account…"):
            data = dashboard.fetch_all_profiles_dashboard(self.home, self.codex_bin, no_cache=True)
        self.live, best = data["profiles"], data["summary"]
        name, detail = best["recommended"], best["recommended_detail"]
        for profile in self.live:
            if profile["is_active"] and profile["readiness"] == "rate_limited" and name != profile["name"]:
                print(f"{profile['name']} is {describe(profile).state}.")
        if best["recommended_reason"] != "quota":
            detail = None
            name = self.choose_despite_limits(best)
            if not name:
                return None
        elif name != self.active() and not self.switch(name):
            return 1
        print(f"Continuing \"{thread['name']}\" as {name}{f' ({detail})' if detail else ''}.")
        return resume.launch_resume(self.active_home, name, self.codex_bin, thread["id"], native_args,
                                    fork=args.fork, folder=folder)

    def choose_despite_limits(self, best):
        """With no account ready, let the person decide. Returns a name, or None when cancelled."""
        if best["recommended"]:
            unchecked = any(profile["readiness"] == "offline" for profile in self.live)
            problem = "no other account is known to be ready" if unchecked else "every account is at its limit"
            problem += f"; {best['recommended']} {best['recommended_detail']}."
        elif any(profile["readiness"] == "offline" for profile in self.live):
            problem = "quota could not be checked, so no account is known to be ready."
        else:
            problem = "no account is ready. Sign in with: codex-switch login <profile>"
        if not ui.interactive():
            raise ValueError(problem)
        choice = ui.pick_account(self, "Where should this conversation continue?", note=problem[0].upper() + problem[1:])
        return self.active() if choice is not None and ui.use_account(self, choice) else None

    def show_quota(self):
        self.settle()
        with ui.waiting("Checking the quota of every account…"):
            data = dashboard.fetch_all_profiles_dashboard(self.home, self.codex_bin)
        self.live, best = data["profiles"], data["summary"]
        print(dashboard.render_terminal(data, use_color=not os.environ.get("NO_COLOR")))
        known = best["recommended_reason"] == "quota" and best["recommended_detail"] != dashboard.UNKNOWN_QUOTA
        return best["recommended"] if known else None

    def quota_actions(self):
        return []


def fix(tool, problem, name, command):
    """Offer the fix for a command that a launcher could not run, then run it.

    Returns its exit status, or NOT_FIXED when there is no fix or it was declined.
    """
    selecting = len(command) == 1 or command[0] == "switch"
    if problem == "signed-out":
        if not ui.fix_signed_out(tool, name, activate=selecting):
            return NOT_FIXED
        return 0 if selecting else tool.run(*command)
    if problem == "no-account":
        choice = ui.pick_account(tool, "Which account?")
        return tool.run(*command) if choice is not None and ui.use_account(tool, choice) else NOT_FIXED
    if problem == "no-name":
        status = ui.choose_for(tool, command[0])
        return NOT_FIXED if status is None else status
    if problem == "prompt":
        # `run wrok` could be a mistyped account or a one-word prompt for Codex.
        near = [] if name in CODEX_COMMANDS else ui.closest(name, tool.names())
        choice = near and ui.choose(f"There is no account called {name}.", [
            *(ui.Item(match, f"Run Codex as {match}", "" if index else "closest match") for index, match in enumerate(near)),
            ui.Item("", f"Send “{name}” to Codex as a prompt"), ui.Item(None, "Cancel")])
        if choice is None:
            return 1
    elif problem == "command":
        choice = ui.fix_unknown(tool, name, commands=sorted(dashboard.RESERVED_COMMANDS), only_commands=True)
    else:
        choice = ui.fix_unknown(tool, name, commands=sorted(dashboard.RESERVED_COMMANDS) if len(command) == 1 else (),
                                can_create=selecting or command[0] == "resume")
    if not choice:
        return NOT_FIXED
    if choice is True:
        return 0 if selecting else tool.run(*command)
    position = command.index(name)
    return tool.run(*command[:position], choice, *command[position + 1:])


def main(argv=None):
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    active_home, codex_bin, action, *rest = sys.argv[1:] if argv is None else argv
    tool = CodexTool(active_home, codex_bin)
    # PowerShell can capture output without the launcher noticing it.
    if action in ("menu", "fix") and not ui.interactive():
        return NOT_FIXED
    if action == "menu":
        return ui.main_menu(tool)
    if action == "continue":
        return tool.continue_conversation(rest) or 0
    if action == "fix":
        problem, name, *command = rest
        return fix(tool, problem, name, command)
    if action == "suggest":
        commands = dashboard.RESERVED_COMMANDS if "commands" in rest[1:] else ()
        names = () if "only" in rest[1:] else tool.names()
        print(ui.did_you_mean(rest[0], [*names, *sorted(commands)]))
        return 0
    raise ValueError(f"unknown action: {action}")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (ValueError, RuntimeError, OSError) as error:
        print(f"codex-switch: {error}", file=sys.stderr)
        sys.exit(1)
