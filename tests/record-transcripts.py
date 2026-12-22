#!/usr/bin/env python3
"""Record docs/terminal-transcripts.md by typing every flow into a shell in a pseudo-terminal.

Usage: python3 tests/record-transcripts.py [--real] [output file]

The commands are the real ones from this checkout. The accounts, quotas, conversations and the
Codex and Claude Code programs come from sandbox.py. With --real, the last section is recorded
with the installed Codex and Claude Code, see real.py.
"""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time


sys.path.insert(0, str(Path(__file__).resolve().parent))
from real import RealClaude, RealCodex  # noqa: E402
from sandbox import REPO, Sandbox  # noqa: E402
from terminal import Terminal  # noqa: E402


INTRODUCTION = """# Terminal transcripts

Every flow of `codex-switch` and `claude-switch`, recorded by
[`tests/record-transcripts.py`](../tests/record-transcripts.py). Each block is one session at the prompt of
an interactive shell in a pseudo-terminal, copied from its screen. `»` marks what the person does in a menu
or at a question, and what follows is new on the screen. A menu disappears once a choice is made.

The commands are the ones in this repository. In sections 1 to 6, the accounts, quotas and conversations
are synthetic, and small stand-ins take the place of Codex and Claude Code: lines in `[brackets]` show how
they were started, and "Press Enter to finish in the browser" takes the place of a browser login. The same
flows are checked by [`tests/flows.test.py`](../tests/flows.test.py) and
[`tests/install.test.py`](../tests/install.test.py). For codex-switch in a Windows console, see
[windows-console-transcripts.md](windows-console-transcripts.md).
"""
PROMPT = re.compile(r"\x1b\]777;(\d+)\x07")  # Invisible in the prompt: the exit status of the last command.


def choose(label, *texts):
    """A step: wait for the texts, then move to this row of the menu and press Enter."""
    return texts, None, label


def press(keys, label, *texts):
    """A step: wait for the texts, then press these keys."""
    return texts, keys, label


ENTER, CTRL_C = (["enter"], "presses Enter"), (["ctrl-c"], "presses Ctrl-C")
SIGN_IN = press(["enter"], "finishes signing in", "Press Enter to finish")


class Recorder:
    def __init__(self):
        self.lines = [INTRODUCTION]
        self.box = None

    def new_home(self, box=None):
        self.close()
        self.box = box or Sandbox(tempfile.mkdtemp(prefix="switch-transcripts-"))
        self.box.env["NO_COLOR"] = "1"
        return self.box

    def close(self):
        if self.box:
            getattr(self.box, "close", lambda: None)()
            shutil.rmtree(self.box.root, ignore_errors=True)
        self.box = None

    def heading(self, text, note=""):
        self.lines.append(f"\n{text}\n" + (f"\n{note}\n" if note else ""))

    def new_lines(self, text, seen=()):
        """The text without the lines at its top that an earlier step already showed."""
        text = text.replace(str(self.box.home), "~").replace(str(REPO), "~/codex-switch")
        lines = [line.rstrip() for line in text.splitlines()]
        new = len(os.path.commonprefix([lines, list(seen)]))
        return "\n".join(lines[new:]).strip("\n"), lines

    @staticmethod
    def wait_for_prompt(terminal, number):
        """Wait until the shell has shown its prompt this many times and nothing follows it."""
        deadline = time.monotonic() + 60
        while len(PROMPT.findall(terminal.raw)) < number or terminal.text().splitlines()[-1:] != ["$"]:
            if not terminal.read() or time.monotonic() > deadline:
                raise AssertionError(f"the shell shows no prompt. Screen:\n{terminal.text()}")

    def session(self, *steps, cwd=None, columns=400, **variables):
        """Type commands at one shell prompt. A step is a command, or an answer from choose() or press()."""
        block, seen, prompts = [], [], 1
        env = dict(self.box.env, PS1=r"\[\e]777;$?\a\]$ ", BASH_SILENCE_DEPRECATION_WARNING="1", **variables)
        with Terminal(["/bin/bash", "--noprofile", "--norc", "-i"], env, cwd or self.box.project, 60, columns) as terminal:
            for step in steps:
                if isinstance(step, str):
                    self.wait_for_prompt(terminal, prompts)
                    terminal.press(step, "enter")
                    prompts += 1
                    continue
                texts, keys, label = step
                terminal.wait_for(*texts, *([label] if keys is None else []), timeout=60)
                hidden = terminal.screen.main
                if hidden:  # A full-screen program covers the shell. Show first what is behind it.
                    terminal.wait_quiet()
                    shown, seen = self.new_lines(terminal.screen.text(hidden[0]), seen)
                    block += [shown, "\n(the program fills the whole screen)\n", self.new_lines(terminal.text())[0]]
                else:
                    shown, seen = self.new_lines(terminal.text(), seen)
                    block.append(shown)
                block.append(f"\n» {f'chooses “{label}”' if keys is None else label}\n")
                if keys is None:
                    terminal.select(label)
                else:
                    terminal.press(*keys)
            self.wait_for_prompt(terminal, prompts)
            block.append(re.sub(r"\n?\$$", "", self.new_lines(terminal.text(), seen)[0]))
            status = PROMPT.findall(terminal.raw)[-1]
        if status != "0":
            raise AssertionError(f"{steps} ended with status {status}:\n" + "\n".join(block))
        self.add_block(block)

    def add_block(self, parts):
        self.lines.append("\n```text\n" + "\n".join(part for part in parts if part).strip("\n") + "\n```\n")


def codex_home(recorder, **quota):
    box = recorder.new_home()
    box.codex_accounts("personal", "work", active="work", signed_out=("client",))
    box.run("codex-switch", "work")
    box.codex_quota(**quota or {"work": (100, 40), "personal": (5, 12)})
    box.conversation = box.codex_threads(("Fix checkout rounding", box.project, 3), ("Add gift cards", box.project, 1500),
                                         ("Plan the newsletter", box.notes, 1))[0]
    return box


def claude_home(recorder, **quota):
    box = recorder.new_home()
    box.claude_accounts("personal", "work", active="work", signed_out=("client",))
    box.claude_quota(**quota or {"personal": (5, 12)})
    box.conversation = box.claude_conversation("Fix checkout rounding", box.project, 3, account="work", limit="five_hour")[0]
    box.claude_conversation("Add gift cards", box.project, 1500, account="personal")
    box.claude_conversation("Plan the newsletter", box.notes, 1, account="personal")
    return box


BOTH = (("codex-switch", codex_home), ("claude-switch", claude_home))


def record_menu(recorder):
    recorder.heading("## 1. The menu", "Running either command on its own opens it.")
    recorder.heading("### codex-switch: switch account, then launch",
                     "The list opens at once and quota fills in when Codex has reported it.")
    codex_home(recorder)
    recorder.session("codex-switch", choose("Switch account"), press([], "waits a moment", "checking quota…"),
                     choose("personal", "95% left"), choose("Open Codex", "as personal?"), SANDBOX_QUOTA_DELAY="1")
    recorder.heading("### codex-switch: resume")
    recorder.session("codex-switch", choose("Resume a conversation"), press(*ENTER, "Other folders", "↑↓ move"))
    recorder.heading("### codex-switch: sign in to a new account")
    recorder.session("codex-switch", choose("Sign in"), choose("Sign in to another account"),
                     press(["studio", "enter"], "types studio", "Name this"), SIGN_IN, choose("Not now", "as studio?"))
    recorder.heading("### codex-switch: check quota")
    codex_home(recorder)
    recorder.session("codex-switch", choose("Check quota"), choose("Switch to personal", "What next?"), choose("Not now", "as personal?"))

    recorder.heading("### claude-switch: switch account, then launch")
    claude_home(recorder)
    recorder.session("claude-switch", choose("Switch account"), choose("personal", "95% left"), choose("Open Claude Code", "as personal?"))
    recorder.heading("### claude-switch: resume, narrowing the list by typing")
    recorder.session("claude-switch", choose("Resume a conversation"), press(["news"], "types news", "Other folders", "↑↓ move"),
                     press(*ENTER, "Search: news", "↑↓ move"))
    recorder.heading("### claude-switch: sign in to a signed-out account")
    recorder.session("claude-switch", choose("Sign in"), choose("client"), SIGN_IN, choose("Not now", "as client?"))
    recorder.heading("### claude-switch: check quota")
    recorder.session("claude-switch", choose("Check quota"), press(["esc"], "presses Esc", "What next?", "↑↓ move"))
    recorder.heading("### First run", "Without accounts, the menu starts with signing in.")
    recorder.new_home().run("claude", "auth", "login")
    recorder.session("claude-switch", choose("Use my current Claude login", "No accounts are set up yet."), choose("Not now", "as default?"))


def record_continue(recorder):
    recorder.heading("## 2. After hitting a limit", "One command moves to the best account and reopens this folder's last conversation.")
    for (name, home), note in zip(BOTH, ("", "The limit is read from the conversation itself, so this works even before any quota was recorded.")):
        recorder.heading(f"### {name} continue", note)
        home(recorder)
        recorder.session(f"{name} current", f"{name} continue", f"{name} current")
    recorder.heading("### The same from the menu")
    for name, home in BOTH:
        home(recorder)
        recorder.session(name, choose("Continue on the best account"), f"{name} current")
    recorder.heading("### When every account is at its limit", "Nothing is chosen silently.")
    for name, home in BOTH:
        home(recorder, work=(100, 40), personal=(100, 12))
        recorder.session(f"{name} continue", choose("personal", "Where should"))


def record_resume(recorder):
    recorder.heading("## 3. Resume")
    recorder.heading("### This folder comes first, and --last stays in it",
                     "The newest conversation is in another folder, so `--last` does not take it unless `--all` is given.")
    for name, home in BOTH:
        home(recorder)
        recorder.session(f"{name} resume --list", f"{name} resume --last", f"{name} resume --last --all")
    recorder.heading("### A conversation ID, --fork and --cwd", "Resuming never changes the active account.")
    for name, home in BOTH:
        identifier = home(recorder).conversation
        recorder.session(f"{name} resume {identifier}", f"{name} resume personal {identifier} --fork --cwd ../notes", f"{name} current")


def record_fixes(recorder):
    recorder.heading("## 4. Fixes on the spot")
    recorder.heading("### Signed out: sign in, and go on with the command")
    codex_home(recorder)
    recorder.session("codex-switch resume client --last", press(*ENTER, "Sign in now?"), SIGN_IN, "codex-switch current")
    claude_home(recorder)
    recorder.session("claude-switch client", press(*ENTER, "Sign in now?"), SIGN_IN, "claude-switch current")
    recorder.heading("### A typo: the closest name")
    claude_home(recorder)
    recorder.session("claude-switch wrok", press(*ENTER, "Did you mean", "↑↓ move"))
    codex_home(recorder)
    recorder.session("codex-switch resme --last", press(*ENTER, "Did you mean", "↑↓ move"))
    recorder.heading("### No name: the accounts to choose from")
    recorder.session("codex-switch switch", choose("personal", "↑↓ move"), choose("Not now", "as personal?"))
    recorder.heading("### In a script: the same hint as an error, without a question")
    for name, home in BOTH:
        home(recorder)
        recorder.session(f"{name} wrok < /dev/null", "echo \"exit status $?\"")
    recorder.heading("### A project folder that is gone: choose another",
                     "A folder with the same name, known from another conversation, is offered first.")
    box = codex_home(recorder)
    box.codex_threads(("Fix checkout rounding", box.home / "old" / "shop", 3), ("Add gift cards", box.project, 1500))
    recorder.session("codex-switch resume --last --all", press(*ENTER, "folder is gone", "↑↓ move"), cwd=box.notes)
    box = claude_home(recorder)
    box.claude_conversation("Fix checkout rounding", box.home / "old" / "shop", 0, account="work")
    recorder.session("claude-switch resume --last --all", choose("Choose another folder", "folder is gone"),
                     press(["~/projects/notes", "enter"], "types ~/projects/notes", "Folder:"))
    recorder.heading("### A cancelled login changes nothing",
                     "The real `codex login` deletes the saved login before a new one succeeds. codex-switch signs in elsewhere "
                     "first, so the old login still works.")
    codex_home(recorder)
    recorder.session("codex-switch login work", press(*CTRL_C, "Press Enter to finish"), "echo \"exit status $?\"",
                     "codex-switch current", "codex-switch status work")
    claude_home(recorder)
    recorder.session("claude-switch login another", press(*CTRL_C, "Press Enter to finish"), "echo \"exit status $?\"",
                     "claude-switch current", "claude-switch list")


def record_rules(recorder):
    recorder.heading("## 5. Predictable accounts")
    recorder.heading("### run never changes the active account")
    codex_home(recorder)
    recorder.session("codex-switch run personal exec hello", "codex-switch current")
    claude_home(recorder)
    recorder.session("claude-switch run personal -- --model opus", "claude-switch current")
    recorder.heading("### next never treats unknown quota as full",
                     "No quota is known for `client`. An account with 60% left is still the better choice. Once that one is at its "
                     "limit too, `client` is used, without any claim about its quota.")
    for name, home in BOTH:
        for personal in ((40, 12), (100, 12)):
            box = home(recorder)
            box.run(name, "login", "client")
            box.run(name, "work")
            getattr(box, name.split("-")[0] + "_quota")(work=(100, 40), personal=personal)
            recorder.session(f"{name} current", f"{name} next")


def installation_home(recorder):
    box = recorder.new_home()
    box.env["PATH"] = os.pathsep.join([str(box.root / "programs"), str(Path(sys.executable).parent), "/usr/bin", "/bin"])
    box.env["SHELL"] = "/bin/zsh"
    (box.home / ".zshrc").write_text("# my settings\n")
    (box.home / ".claude").mkdir()
    (box.home / ".claude" / "settings.json").write_text('{"model": "opus", "statusLine": {"type": "command", "command": "~/my-status-line.sh"}}\n')
    return box


def record_install(recorder):
    recorder.heading("## 6. Installing", "One command, which shows every edit and asks before making it.")
    box = installation_home(recorder)
    recorder.session("./install.sh", press(*ENTER, "use the account you select?"), press(*ENTER, "Add it now?"),
                     press(*ENTER, "Edit that file?"), "cat ~/.zshrc", "cat ~/.claude/settings.json", cwd=REPO)
    if Path("/bin/zsh").exists():
        recorder.heading("### A new terminal afterwards", "Tab completes commands, options and account names.")
        box.env["PATH"] = os.pathsep.join([str(box.root / "programs"), "/usr/bin", "/bin"])
        box.run(box.home / ".local/bin/codex-switch", "login", "work")
        with Terminal(["/bin/zsh", "-i"], box.env, box.project, rows=40, columns=100) as terminal:
            terminal.press("PS1='$ '; clear", "enter")
            for _ in range(20):
                terminal.read()
            terminal.press("codex-switch ", "tab")
            terminal.wait_for("continue", "work")
            for _ in range(10):
                terminal.read()
            recorder.add_block([recorder.new_lines(terminal.text())[0]])
    recorder.heading("### Saying no leaves both files as they are")
    installation_home(recorder)
    no = ["n", "enter"], "answers n"
    recorder.session("./install.sh", press(*no, "use the account you select?"), press(*no, "Add it now?"),
                     press(["n"], "answers n", "Edit that file?"), "cat ~/.zshrc", "cat ~/.claude/settings.json", cwd=REPO)


def record_real(recorder):
    recorder.heading("## 7. With the real programs",
                     "The same commands with the installed Codex and Claude Code. Accounts and conversations are still synthetic. A local "
                     "server plays the ChatGPT backend, and nothing else can reach the network, see [`tests/real.py`](../tests/real.py). "
                     "[`tests/real-programs.test.py`](../tests/real-programs.test.py) checks these flows.")
    for home, program, name in ((RealCodex, "codex", "Codex"), (RealClaude, "claude", "Claude Code")):
        binary = os.path.realpath(shutil.which(program) or program)
        version = subprocess.run([binary, "--version"], capture_output=True, text=True, check=True).stdout
        version = f"{name} {re.search(r'[0-9.]+', version)[0]}"
        for title, arguments, folder in (
                ("continue after a limit", "continue", "~/shop"),
                ("a conversation ID, for once under another account and in another folder", "resume personal {} --cwd ../notes", "~/notes")):
            box = recorder.new_home(home(tempfile.mkdtemp(prefix="switch-transcripts-"), binary))
            recorder.heading(f"### {version}: {title}")
            recorder.session(f"{box.command} current", f"{box.command} {arguments.format(box.conversation)}",
                             press(["ctrl-c", "ctrl-c"], "presses Ctrl-C twice", box.app, box.title, folder),
                             f"{box.command} current", columns=150)


def main():
    if os.name == "nt":
        raise SystemExit("Recording needs a POSIX pseudo-terminal")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--real", action="store_true", help="add a section with the installed Codex and Claude Code")
    parser.add_argument("target", nargs="?", type=Path, default=REPO / "docs" / "terminal-transcripts.md")
    args = parser.parse_args()
    recorder = Recorder()
    try:
        for record in (record_menu, record_continue, record_resume, record_fixes, record_rules, record_install):
            record(recorder)
        if args.real:
            record_real(recorder)
    finally:
        recorder.close()
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(recorder.lines))
    args.target.parent.mkdir(parents=True, exist_ok=True)
    args.target.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    print(f"Recorded {args.target}")


if __name__ == "__main__":
    main()
