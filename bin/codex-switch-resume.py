#!/usr/bin/env python3
"""Find shared local conversations and resume one with isolated profile auth."""

import argparse
from datetime import datetime
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unicodedata
import uuid


HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("dashboard", HERE / "codex-switch-dashboard.py")
dashboard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dashboard)
ui = dashboard.load_helper("switch-ui.py")


def clean_text(value):
    """Conversation titles are untrusted terminal text."""
    return " ".join("".join(" " if unicodedata.category(c).startswith("C") else c
                            for c in str(value or "")).split())


def list_conversations(active_home, profile, codex_bin, timeout=20):
    profile_home = Path(str(active_home) + "-" + profile)
    if not dashboard.protect_profile_auth(str(profile_home)):
        raise ValueError("Profile is not signed in; run: codex-switch login " + profile)
    env = os.environ.copy()
    env.update(CODEX_HOME=str(profile_home), CODEX_SQLITE_HOME=str(active_home))
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN",
                 "OPENAI_IDENTITY_TOKEN_FILE", "OPENAI_FEDERATION_RULE_ID"):
        env.pop(name, None)
    process = subprocess.Popen(dashboard.codex_app_server_command(codex_bin), env=env,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lines = None
    conversations = {}
    cursors = set()
    pending_id = 1

    def send(message):
        process.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        process.stdin.flush()

    def request_page(cursor=None):
        params = {"currentAccountOnly": False, "modelProviders": [], "limit": 100,
                  "sortKey": "updated_at", "archived": False}
        if cursor:
            params["cursor"] = cursor
        send({"id": pending_id, "method": "thread/list", "params": params})

    try:
        send({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "codex-switch-resume", "version": "1"}}})
        lines = dashboard.process_lines(process, timeout)
        for stream, line in lines:
            if stream is process.stderr:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict) or message.get("id") != pending_id:
                continue
            if "error" in message:
                raise RuntimeError("Codex could not read shared conversations; check the profile and configuration")
            result = message.get("result")
            if not isinstance(result, dict):
                raise RuntimeError("Codex returned an invalid conversation response")
            if pending_id == 1:
                send({"method": "initialized"})
                pending_id += 1
                request_page()
                continue
            if not isinstance(result.get("data"), list):
                raise RuntimeError("Codex returned an invalid conversation list")
            for thread in result["data"]:
                try:
                    thread_id = str(uuid.UUID(thread["id"]))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                conversations[thread_id] = {
                    "id": thread_id,
                    "name": clean_text(thread.get("name") or thread.get("preview") or "Untitled conversation")[:200],
                    "cwd": str(thread.get("cwd") or ""),  # Kept exact, because conversations are run there.
                    "updated_at": thread.get("updatedAt"),
                }
            cursor = result.get("nextCursor")
            if not cursor:
                return sorted(conversations.values(), key=lambda t: t["updated_at"] or 0, reverse=True)
            if not isinstance(cursor, str) or cursor in cursors:
                raise RuntimeError("Codex returned a repeated or invalid conversation cursor")
            cursors.add(cursor)
            pending_id += 1
            request_page(cursor)
        raise RuntimeError("Shared conversation lookup timed out; retry or increase --timeout")
    finally:
        if lines is not None:
            lines.close()
        dashboard.stop_process(process)
        for stream in (process.stdin, process.stdout, process.stderr):
            stream.close()


def search_conversations(conversations, query):
    words = query.casefold().split()
    return [t for t in conversations if all(word in (t["name"] + " " + t["cwd"] + " " + t["id"]).casefold()
                                           for word in words)]


def render(conversations):
    here, elsewhere = ui.split_by_folder(conversations)
    number = 0
    for heading, group in (("This folder", here), ("Other folders", elsewhere)):
        if group:
            print(heading)
        for thread in group:
            number += 1
            try:
                stamp = datetime.fromtimestamp(thread["updated_at"]).strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError, OverflowError, OSError):
                stamp = "Unknown date"
            print(f"{number:>3}. {thread['name'][:120]}")
            print(f"     {stamp}  {clean_text(thread['cwd'])}")
            print(f"     {thread['id']}")


def pick_conversation(conversations, query="", title="Resume a conversation", note=""):
    chosen = ui.pick_conversation(title, conversations, lambda thread: thread["name"], query, note)
    return chosen and chosen["id"]


def wanted_conversation(args, conversations, title):
    """The conversation that the arguments ask for, or None when cancelled."""
    known = {thread["id"]: thread for thread in conversations}
    if args.thread_id:
        # Codex can also open threads that it does not list, such as archived ones.
        return known.get(args.thread_id) or {"id": args.thread_id, "name": args.thread_id, "cwd": None}
    note = ""
    if args.last:
        found, problem = ui.newest(search_conversations(conversations, args.search), args.all)
        if found:
            return found
        if not (ui.interactive() and conversations):
            raise ValueError(problem)
        note = problem[0].upper() + problem[1:].split(". ")[0]
    return known.get(pick_conversation(conversations, args.search, title, note))


def conversation_folder(args, thread, conversations):
    """Where to run a conversation. Returns (folder, cancelled)."""
    if not (args.cwd or thread["cwd"]):
        return None, False  # Codex knows the folder of a thread that it does not list.
    folder = ui.conversation_folder(args.cwd, thread["cwd"], [known["cwd"] for known in conversations])
    return folder, folder is None


def launcher(active_home, codex_bin):
    """The command that runs codex-switch itself, and the environment for it."""
    env = os.environ.copy()
    env["CODEX_HOME"] = str(active_home)
    env["CODEX_SWITCH_CODEX_BIN"] = codex_bin
    if os.name == "nt":
        shell = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
        if not shell:
            raise RuntimeError("PowerShell is required to resume a conversation")
        command = [shell, "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
                   "-File", str(HERE / "codex-switch.ps1")]
    else:
        env["HOME"] = str(active_home.parent)
        command = [str(HERE / "codex-switch")]
    return command, env


def launch_resume(active_home, profile, codex_bin, thread_id, native_args, fork=False, folder=None):
    # Re-enter the launcher by explicit ID, which bypasses the picker. This
    # preserves domain guards, hooks, environment scrubbing and native output.
    command, env = launcher(active_home, codex_bin)
    command += ["run", profile, "fork" if fork else "resume", thread_id]
    if folder:
        # Without this, Codex asks which folder to use whenever the conversation
        # last ran in another one, even if it is started in the folder it lists.
        command += ["-C", folder]
    return ui.run_program(command + native_args, env=env, cwd=folder)


def parse_arguments(argv, command="resume"):
    """Parse `resume` or `continue` options. Returns them and the arguments for Codex."""
    argv, native_args = list(argv), []
    if "--" in argv:
        split = argv.index("--")
        argv, native_args = argv[:split], argv[split + 1:]
    resuming = command == "resume"
    parser = argparse.ArgumentParser(
        prog=f"codex-switch {command}", usage=None if resuming else "%(prog)s [ID] [--fork] [--cwd FOLDER] [--all]",
        description="Find and resume local conversations from every Codex profile" if resuming else
        "After a limit: move to the best account and reopen this folder's last conversation")
    parser.add_argument("--active-home", required=True, type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--profile", required=resuming, help=argparse.SUPPRESS)
    parser.add_argument("--codex-bin", required=True, help=argparse.SUPPRESS)
    parser.add_argument("thread_id", nargs="?", metavar="ID", help="Conversation ID, if already known")
    if resuming:
        parser.add_argument("--search", default="", help="Search titles, project folders and IDs")
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--list", action="store_true", help="List matches, this folder's first, without resuming")
        mode.add_argument("--json", action="store_true", help="Print matches as JSON, newest first, without resuming")
        mode.add_argument("--last", action="store_true", help="Resume this folder's newest match")
    else:
        parser.set_defaults(search="", list=False, json=False, last=True)
    parser.add_argument("--all", action="store_true", help="Take the newest conversation from any folder")
    parser.add_argument("--fork", action="store_true", help="Continue in a copy with a new ID")
    parser.add_argument("--cwd", metavar="FOLDER", help="Run in this folder instead of the conversation's own")
    parser.add_argument("--timeout", type=float, default=20, help="Lookup timeout in seconds")
    args = parser.parse_args(argv)
    if args.profile is not None and not dashboard.valid_profile_name(args.profile):
        parser.error("invalid profile name")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.thread_id:
        if resuming and (args.list or args.json or args.last or args.search):
            parser.error("a conversation ID cannot be combined with lookup options")
        try:
            args.thread_id = str(uuid.UUID(args.thread_id))
        except ValueError:
            parser.error("expected a conversation ID, such as 01a1d6f2-6db7-76b0-a8dc-0c68fdbea1bf")
    return args, native_args


def find_conversations(args):
    with ui.waiting("Looking for conversations…"):
        try:
            return list_conversations(args.active_home, args.profile, args.codex_bin, args.timeout)
        except RuntimeError:
            if args.thread_id:
                return []  # An explicit ID works without the list.
            raise


def resume(args, native_args):
    """Resume a conversation. Returns its exit status, or None when cancelled."""
    conversations = find_conversations(args)
    matches = search_conversations(conversations, args.search)
    if args.json:
        printable = [dict(thread, cwd=clean_text(thread["cwd"])) for thread in matches]
        print(json.dumps({"profile": args.profile, "conversations": printable}, indent=2))
        return 0
    if args.list or not (args.last or args.thread_id or ui.interactive()):
        render(matches)
        if not matches:
            print("No matching shared local conversations.")
        return 0
    thread = wanted_conversation(args, conversations, f"Resume a conversation as {args.profile}")
    folder, cancelled = conversation_folder(args, thread, conversations) if thread else (None, True)
    if cancelled:
        return None
    return launch_resume(args.active_home, args.profile, args.codex_bin, thread["id"], native_args,
                         fork=args.fork, folder=folder)


def main(argv=None):
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return resume(*parse_arguments(sys.argv[1:] if argv is None else argv)) or 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (ValueError, RuntimeError) as error:
        print("codex-switch: " + str(error), file=sys.stderr)
        sys.exit(1)
    except OSError:
        print("codex-switch: shared conversation lookup or launch failed; check the selected profile and Codex configuration", file=sys.stderr)
        sys.exit(1)
