#!/usr/bin/env python3
"""Arrow-key menus, prompts and account flows shared by codex-switch and claude-switch."""

import codecs
from collections import namedtuple
from contextlib import contextmanager
import difflib
import glob
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import unicodedata


# A menu row. Choosing it returns `value`; a value of None cancels.
# `search` is extra text that typing can match without being shown.
Item = namedtuple("Item", "value label detail group search", defaults=("", "", ""))
# An account row: who is signed in and how much quota is left. Choosing one that
# needs a login offers to sign in first.
Account = namedtuple("Account", "name who state needs_login", defaults=("", "", False))

ESCAPES = {
    "\x1b[A": "up", "\x1bOA": "up", "\x1b[B": "down", "\x1bOB": "down",
    "\x1b[5~": "pageup", "\x1b[6~": "pagedown", "\x1b": "escape",
    "\x1b[H": "home", "\x1bOH": "home", "\x1b[1~": "home",
    "\x1b[F": "end", "\x1bOF": "end", "\x1b[4~": "end",
}
WINDOWS_KEYS = {"H": "up", "P": "down", "I": "pageup", "Q": "pagedown", "G": "home", "O": "end"}
CONTROLS = {
    "\r": "enter", "\n": "enter", "\x7f": "backspace", "\x08": "backspace", "\x15": "clear",
    "\x10": "up", "\x0e": "down", "\x04": "escape",
}
CONSOLE_INPUT, CONSOLE_OUTPUT = -10, -11
PAGE_SIZE = 20
POINTER = ">" if os.name == "nt" else "❯"


def console_mode(handle):
    """The mode of a standard Windows handle, or None if it is not a console."""
    import ctypes

    kernel32, mode = ctypes.windll.kernel32, ctypes.c_ulong()
    found = kernel32.GetConsoleMode(kernel32.GetStdHandle(handle), ctypes.byref(mode))
    return mode.value if found else None


def interactive():
    """Prompts are for people: never when input or output is redirected."""
    try:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return False
    except (AttributeError, ValueError):
        return False
    # On Windows, NUL claims to be a terminal as well.
    return os.name != "nt" or None not in (console_mode(CONSOLE_INPUT), console_mode(CONSOLE_OUTPUT))


def supports_arrows():
    """Whether menus can be redrawn in place. Otherwise they are answered with a number."""
    return interactive() and (enable_windows_ansi() if os.name == "nt" else os.environ.get("TERM", "dumb") != "dumb")


# Text ---------------------------------------------------------------------

def style(text, code):
    return text if os.environ.get("NO_COLOR") else f"\033[{code}m{text}\033[0m"


def cells(text):
    """Terminal columns that the text takes up."""
    return sum(0 if unicodedata.category(char) in ("Mn", "Me", "Cf")
               else 2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in text)


def plain(text):
    """Text that is safe to print. Titles and folders come from conversations, and
    must not be able to move the cursor or otherwise control the terminal."""
    return "".join(char if char.isprintable() else " " for char in str(text))


def fit(text, width):
    """Printable text, shortened to a number of columns with the cut marked."""
    text = plain(text)
    if cells(text) <= width:
        return text
    kept, used = "", 0
    for char in text:
        used += cells(char)
        if used > width - 1:
            break
        kept += char
    return kept.rstrip() + "…"


def ago(timestamp):
    try:
        seconds = max(0, int(time.time() - timestamp))
        if seconds >= 14 * 86400:
            return time.strftime("%Y-%m-%d", time.localtime(timestamp))
    except (TypeError, ValueError, OverflowError, OSError):
        return "unknown date"
    if seconds < 60:
        return "just now"
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if seconds >= size:
            return f"{seconds // size}{unit} ago"


def short_path(path, width=34):
    """A folder as people write it: ~ for home, keeping the end when it is long."""
    text, home = str(path or "unknown folder"), str(Path.home())
    if text == home or text.startswith(home + os.sep):
        text = "~" + text[len(home):]
    return text if cells(text) <= width else "…" + text[1 - width:]


def quota_text(windows, limited="", unknown=()):
    """Describe quota from (label, percent left) pairs, naming anything unknown."""
    if limited:
        return f"at its limit, {limited}"
    known = [f"{label} {left:.0f}% left" for label, left in windows]
    if not known:
        return "quota unknown"
    return " · ".join([*known, *(f"{label} unknown" for label in unknown)])


def closest(name, options, limit=3):
    """Options that a mistyped name probably meant, best first."""
    names = {option.casefold(): option for option in options}
    typed = name.casefold().lstrip("-")
    if not typed:
        return []
    starting = sorted((option for option in names if option.startswith(typed)), key=len)
    similar = difflib.get_close_matches(typed, list(names), n=limit, cutoff=0.6)
    return [names[option] for option in dict.fromkeys([*starting, *similar])][:limit]


def did_you_mean(name, options):
    matches = closest(name, options)
    return f" Did you mean {' or '.join(matches)}?" if matches else ""


# Keys and drawing ---------------------------------------------------------

def key_name(char):
    if char == "\x03":
        raise KeyboardInterrupt
    return CONTROLS.get(char, char if char.isprintable() else "")


def read_windows_key(timeout=None):
    import msvcrt

    deadline = None if timeout is None else time.monotonic() + timeout
    while not msvcrt.kbhit():
        if deadline is not None and time.monotonic() >= deadline:
            return None
        time.sleep(0.02)
    char = msvcrt.getwch()
    if char in ("\x00", "\xe0"):
        return WINDOWS_KEYS.get(msvcrt.getwch(), "")
    return ESCAPES.get(char) or key_name(char)


def enable_windows_ansi():
    """Let the Windows console follow cursor movements and colors. Returns False where it cannot."""
    import ctypes

    kernel32, mode = ctypes.windll.kernel32, console_mode(CONSOLE_OUTPUT)
    return mode is not None and bool(kernel32.SetConsoleMode(kernel32.GetStdHandle(CONSOLE_OUTPUT), mode | 0x0004))


@contextmanager
def keyboard():
    """Yield a function that reads one key; the terminal is restored afterwards."""
    if os.name == "nt":
        yield read_windows_key
        return
    import select
    import termios
    import tty

    descriptor = sys.stdin.fileno()
    saved = termios.tcgetattr(descriptor)
    held = []  # An Escape that arrived right behind another one.

    def ready(timeout):
        return bool(select.select([descriptor], [], [], timeout)[0])

    def read(timeout=None):
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        text = held.pop() if held else ""
        if not text and not ready(timeout):
            return None
        while not text:
            byte = os.read(descriptor, 1)
            if not byte:
                return "escape"
            text = decoder.decode(byte)
        # A terminal sends a whole arrow-key sequence at once. A pause after
        # Escape means that the person pressed Escape itself.
        while text == "\x1b" or text[0] == "\x1b" and text not in ESCAPES:
            if not ready(0.05):
                break
            text += os.read(descriptor, 1).decode("latin-1")
            if text == "\x1b\x1b":
                held.append("\x1b")
                return "escape"
            if len(text) > 2 and "\x40" <= text[-1] <= "\x7e":
                break
        return ESCAPES.get(text, "") if text[0] == "\x1b" else key_name(text)

    try:
        tty.setcbreak(descriptor)
        yield read
    finally:
        termios.tcsetattr(descriptor, termios.TCSADRAIN, saved)


def matching(items, query):
    words = query.casefold().split()
    return [item for item in items
            if all(word in f"{item.label} {item.detail} {item.search}".casefold() for word in words)]


def layout(title, note, rows, position, query, search, leave, size):
    """The lines of a menu, scrolled so that the chosen row is always visible."""
    width = max(20, size.columns - 1)
    lines = [style(fit(title, width), "1")]
    if note:
        lines.append(style(fit(note, width), "2"))
    if search:
        lines.append(fit(f"Search: {query}", width - 1) + style("▏", "2"))
    lines.append("")
    detail_width = min(max((cells(row.detail) for row in rows), default=0), width // 2)
    label_width = min(max((cells(row.label) for row in rows), default=0), width - detail_width - 4)
    body, current, group = [], 0, ""
    for index, row in enumerate(rows):
        if row.group != group:
            group = row.group
            body.append(style(f"  {fit(group, width - 2)}", "2"))
        label = fit(row.label, label_width)
        label += " " * (label_width - cells(label) if row.detail else 0)
        detail = "  " + fit(row.detail, width - label_width - 4) if row.detail else ""
        if index == position:
            current = len(body)
            body.append(style(f"{POINTER} {label}", "1;36") + detail)
        else:
            body.append(f"  {label}" + (style(detail, "2") if detail else ""))
    room = max(3, size.lines - len(lines) - 3)
    top = max(0, min(current - room // 2, len(body) - room))
    lines += body[top:top + room] or ["  Nothing matches. Press Esc to clear the search."]
    keys = f"↑↓ move · enter choose{' · type to search' if search else ''} · esc {leave}"
    if len(body) > room:
        keys += f" · {position + 1} of {len(rows)}"
    return [*lines, "", style(fit(keys, width), "2")]


def choose(title, items, *, note="", search=False, query="", update=None, leave="back"):
    """Pick a row with the arrow keys. Returns its value, or None when cancelled.

    `update` is polled while waiting and may return fresh rows, so a menu can
    open at once and fill in slow details later. `leave` names what Escape does.
    """
    items = list(items)
    if not supports_arrows():
        return choose_by_number(title, items, note, query)
    position = drawn = 0

    def show(lines=()):
        nonlocal drawn
        up = f"\033[{drawn}A" if drawn else ""
        sys.stdout.write(f"{up}\r\033[J" + "".join(line + "\n" for line in lines))
        sys.stdout.flush()
        drawn = len(lines)

    with keyboard() as read_key:
        sys.stdout.write("\033[?25l")
        try:
            while True:
                rows = matching(items, query)
                position = max(0, min(position, len(rows) - 1))
                size = shutil.get_terminal_size()
                show(layout(title, note, rows, position, query, search, leave, size))
                key = fresh = None
                while key is None and not fresh and size == shutil.get_terminal_size():
                    key = read_key(0.2)
                    fresh = update() if update and key is None else None
                if fresh:
                    chosen = rows[position].value if rows else None
                    items = list(fresh)
                    position = next((index for index, row in enumerate(matching(items, query))
                                     if row.value == chosen), position)
                elif key == "enter" and rows:
                    return rows[position].value
                elif key == "escape" or key == "q" and not search:
                    if not query:
                        return None
                    query, position = "", 0
                elif key == "up" or key == "k" and not search:
                    position = (position or len(rows)) - 1
                elif key == "down" or key == "j" and not search:
                    position = (position + 1) % max(1, len(rows))
                elif key in ("pageup", "pagedown"):
                    position += (-1 if key == "pageup" else 1) * max(3, size.lines - 8)
                elif key in ("home", "end"):
                    position = 0 if key == "home" else len(rows)
                elif search and key in ("backspace", "clear"):
                    query, position = query[:-1] if key == "backspace" else "", 0
                elif search and key and len(key) == 1:
                    query, position = query + key, 0
        finally:
            show()
            sys.stdout.write("\033[?25h")
            sys.stdout.flush()


def choose_by_number(title, items, note="", query=""):
    """The same choice without cursor control: type the number of a row."""
    start = 0
    while True:
        rows = matching(items, query)
        print("\n" + plain(title) + (f"\n{plain(note)}" if note else ""))
        group = ""
        for number, row in enumerate(rows[start:start + PAGE_SIZE], start + 1):
            if row.group != group:
                group = row.group
                print(plain(group))
            print(plain(f"{number:>3}. {row.label}" + (f"  {row.detail}" if row.detail else "")))
        print("Enter a number to choose, /text to search, n/p for pages, or q to cancel.")
        try:
            answer = input("> ").strip()
        except EOFError:
            print()
            return None
        if answer.lower() == "q":
            return None
        if answer.startswith("/"):
            query, start = answer[1:], 0
        elif answer.lower() == "n" and start + PAGE_SIZE < len(rows):
            start += PAGE_SIZE
        elif answer.lower() == "p":
            start = max(0, start - PAGE_SIZE)
        elif len(answer) <= 10 and answer.isdecimal() and 1 <= int(answer) <= len(rows):
            return rows[int(answer) - 1].value


@contextmanager
def waiting(message):
    """Show what is being waited for, and remove it afterwards."""
    visible = supports_arrows()
    if visible:
        sys.stdout.write(style(message, "2"))
        sys.stdout.flush()
    try:
        yield
    finally:
        if visible:
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()


def confirm(question, default=True):
    """Ask yes or no with one key. Enter takes the default; Escape means no."""
    if not interactive():
        return False
    prompt = f"{question} [{'Y/n' if default else 'y/N'}] "
    if not supports_arrows():
        try:
            answer = input(prompt).strip().lower()
        except EOFError:
            return False
        return answer.startswith("y") if answer else default
    answers = {"enter": default, "y": True, "Y": True, "n": False, "N": False, "escape": False}
    with keyboard() as read_key:
        # Listen before asking, so that a quick answer is not lost.
        sys.stdout.write(prompt)
        sys.stdout.flush()
        key = None
        while key not in answers:
            key = read_key(0.2)  # Python can miss a Ctrl-C while it waits without a time limit.
    print("yes" if answers[key] else "no")
    return answers[key]


def ask(question, problem=None):
    """Read a line of text. `problem` explains an answer that cannot be used."""
    while True:
        try:
            answer = input(f"{question} ").strip()
        except EOFError:
            print()
            return None
        complaint = problem(answer) if answer and problem else None
        if not complaint:
            return answer or None
        print(complaint)


# Folders and conversations ------------------------------------------------

def same_folder(first, second):
    try:
        return os.path.samefile(first, second)
    except (OSError, TypeError, ValueError):
        return False


def split_by_folder(conversations):
    """Separate this folder's conversations from the others, keeping their order."""
    here, elsewhere, known = [], [], {}
    for conversation in conversations:
        folder = conversation["cwd"]
        if folder not in known:
            known[folder] = bool(folder) and same_folder(folder, os.curdir)
        (here if known[folder] else elsewhere).append(conversation)
    return here, elsewhere


def newest(matches, everywhere):
    """The newest conversation, by default of this folder, and why there is none."""
    if not matches:
        return None, "no matching local conversations."
    candidates = matches if everywhere else split_by_folder(matches)[0]
    if candidates:
        return candidates[0], None
    return None, "no matching conversations in this folder. Add --all to look in every folder."


def ask_folder():
    """Read a folder path, completing names with Tab where Python supports it."""
    def complete(text, state):
        found = sorted(match + os.sep for match in glob.glob(glob.escape(os.path.expanduser(text)) + "*")
                       if os.path.isdir(match))
        return found[state] if state < len(found) else None

    try:
        import readline
    except ImportError:
        readline = None
    if readline:
        readline.set_completer(complete)
        readline.set_completer_delims("")
        readline.parse_and_bind("bind ^I rl_complete" if "libedit" in (readline.__doc__ or "") else "tab: complete")
    try:
        answer = ask("Folder:", lambda path: None if os.path.isdir(os.path.expanduser(path))
                     else "That folder does not exist. Try again, or press Enter to cancel.")
    finally:
        if readline:
            readline.set_completer(None)
    return answer and os.path.abspath(os.path.expanduser(answer))


def conversation_folder(requested, original, known=()):
    """Where to run a conversation, asking when its folder is gone.

    `known` are folders of other conversations: one with the same name is
    probably where the project moved. Returns None when cancelled.
    """
    own = original if original and os.path.isdir(original) else None
    folder = os.path.abspath(os.path.expanduser(requested)) if requested else original
    if folder and os.path.isdir(folder):
        return folder
    if not interactive():
        raise ValueError(f"the project folder is unavailable: {plain(folder or 'not recorded')}. "
                         "Choose another with --cwd <folder>.")
    try:
        here = os.getcwd()
    except OSError:  # The shell can still be in the folder that was deleted.
        here = None
    name = os.path.basename(folder or "")
    moved = [path for path in dict.fromkeys(known)
             if path and os.path.basename(path) == name and os.path.isdir(path) and not same_folder(path, here)]
    items = [Item(own, "Use the conversation's own folder", short_path(own, 60))] if own else []
    items += [Item(path, "Use the folder with the same name", short_path(path, 60)) for path in moved]
    if here:
        items.append(Item(here, "Use this folder", short_path(here, 60)))
    problem = "That folder does not exist." if requested else "This conversation's folder is gone."
    choice = choose(f"{problem} Where should the conversation continue?",
                    [*items, Item(ask_folder, "Choose another folder"), Item(None, "Cancel")],
                    note=short_path(folder, 70))
    return choice() if callable(choice) else choice


def pick_conversation(title, conversations, name_of, query="", note=""):
    """Choose a conversation, listing this folder's first. `name_of` gives its title."""
    here, elsewhere = split_by_folder(conversations)

    def rows(group, items, show_folder):
        for item in items:
            detail = ago(item["updated_at"]) + (f"  {short_path(item['cwd'])}" if show_folder else "")
            text = " ".join([str(item["cwd"]), item["id"], *item.get("sources", ())])
            yield Item(item, name_of(item), detail, group, text)

    return choose(title, [*rows("This folder", here, False), *rows("Other folders", elsewhere, True)],
                  note=note, search=True, query=query)


# Running programs ---------------------------------------------------------

def run_program(command, **options):
    """Run a program in this terminal and return its exit status.

    Ctrl-C belongs to that program, so this waits for it to finish. Some
    programs then report success, which must not look like a completed login.
    """
    interrupted = []
    sys.stdout.flush()
    previous = signal.signal(signal.SIGINT, lambda *_: interrupted.append(True))
    try:
        status = subprocess.call(command, **options)
    finally:
        signal.signal(signal.SIGINT, previous)
    return 130 if interrupted and not status else status


# Account flows ------------------------------------------------------------
#
# Both commands pass a tool object with:
#   name, app         the command and the program that it opens
#   active()          the selected account, or None
#   names()           every account name
#   accounts()        Account rows that are available at once
#   updates()         a function returning better rows once they are known, or None
#   switch(name)      select an account; returns whether it worked
#   login(name, activate=True)   sign in; returns whether it worked
#   name_problem(name)           why a new account cannot have this name, or None
#   other_accounts()  extra rows whose value is a function returning success
#   open(), resume(), carry_on()   an exit status, or None to go back to the menu
#   show_quota()      print quota; returns the account to recommend, or None
#   quota_actions()   extra rows to show below the quota

def account_items(tool, accounts):
    active = tool.active()
    return [Item(account, account.name, " · ".join(filter(None, [
        account.who, account.state, "active" if account.name == active else ""]))) for account in accounts]


def pick_account(tool, title, note=""):
    """Choose an account. Returns an Account, a function to run, or None."""
    accounts = tool.accounts()
    # Put the likely choice, another account that is signed in, under the pointer.
    accounts.sort(key=lambda account: (account.name == tool.active(), account.needs_login))
    order = [account.name for account in accounts]
    extra = tool.other_accounts()
    updates = tool.updates()

    def update():
        fresh = updates()
        if fresh:
            fresh.sort(key=lambda account: order.index(account.name) if account.name in order else len(order))
            return [*account_items(tool, fresh), *extra]

    return choose(title, [*account_items(tool, accounts), *extra], note=note, update=updates and update)


def use_account(tool, choice):
    """Select a chosen account, signing in first if needed. Returns success."""
    if callable(choice):
        return choice()
    if choice.needs_login:
        return fix_signed_out(tool, choice.name)
    return tool.switch(choice.name)


def new_account_item(tool):
    return Item(lambda: new_account(tool), f"Sign in to {'another' if tool.names() else 'an'} account")


def new_account(tool):
    """Name and sign in to an account that is not set up yet."""
    name = ask(f"Name this {tool.app} account, for example work or personal:", tool.name_problem)
    return bool(name) and tool.login(name)


def fix_signed_out(tool, name, activate=True):
    return confirm(f"{name} is signed out. Sign in now?") and tool.login(name, activate=activate)


def offer_launch(tool):
    """After a switch, open the program straight away or go back to the shell."""
    choice = choose(f"Open {tool.app} as {tool.active()}?", [
        Item(tool.open, f"Open {tool.app}"),
        Item(tool.resume, "Resume a conversation"),
        Item(None, "Not now"),
    ], leave="quit")
    if choice is None:
        return 0
    status = choice()
    return offer_launch(tool) if status is None else status


def switch_account(tool):
    choice = pick_account(tool, "Switch account")
    if choice is None:
        return None
    return offer_launch(tool) if use_account(tool, choice) else None


def sign_in(tool):
    names = [Item(account.name, account.name, "signed out" if account.needs_login else account.who or "signed in")
             for account in tool.accounts()]
    choice = choose("Sign in", [*tool.other_accounts(), *names],
                    note="Pick a new account, or one to sign in to again.")
    if choice is None:
        return None
    return offer_launch(tool) if (choice() if callable(choice) else tool.login(choice)) else None


def choose_for(tool, command):
    """`switch` or `login` without a name: show the accounts to choose from."""
    return (sign_in if command in ("login", "auth") else switch_account)(tool)


def check_quota(tool):
    best = tool.show_quota()
    items = [*tool.quota_actions(), Item("menu", "Back to the menu"), Item(None, "Quit")]
    if best and best != tool.active():
        items.insert(0, Item("switch", f"Switch to {best}", "recommended"))
    choice = choose("What next?", items)
    if choice == "switch" and tool.switch(best):
        return offer_launch(tool)
    if callable(choice):
        choice()
    return 0 if choice is None else None


def main_menu(tool):
    """What the command shows when it is run on its own."""
    while True:
        if not tool.names():
            choice = choose(f"Welcome to {tool.name}", [*tool.other_accounts(), Item(None, "Quit")],
                            note="No accounts are set up yet.", leave="quit")
            if choice is None:
                return 0
            if choice():
                return offer_launch(tool)
            continue
        choice = choose(tool.name, [
            Item(lambda: switch_account(tool), "Switch account"),
            Item(tool.resume, "Resume a conversation", "this folder's first"),
            Item(tool.carry_on, "Continue on the best account", "after hitting a limit"),
            Item(tool.open, f"Open {tool.app}"),
            Item(lambda: sign_in(tool), "Sign in"),
            Item(lambda: check_quota(tool), "Check quota"),
            Item(None, "Quit"),
        ], note=f"Active account: {tool.active() or 'none'}", leave="quit")
        if choice is None:
            return 0
        status = choice()
        if status is not None:
            return status


def fix_unknown(tool, name, *, commands=(), only_commands=False, can_create=False):
    """Offer what a mistyped name probably meant.

    Returns an account or command name to use instead, True when a new account
    was signed in to under this name, or None when cancelled.
    """
    accounts = [] if only_commands else tool.names()
    near = closest(name, [*accounts, *commands])
    items = [Item(match, match if match in accounts else f"{tool.name} {match}", "" if index else "closest match")
             for index, match in enumerate(near)]
    items += [Item(account, account) for account in accounts if account not in near]
    if can_create and not tool.name_problem(name):
        items.append(Item(True, f"Sign in to a new account called {name}"))
    if not items:
        return None
    kind = "command" if only_commands else "account or command" if commands else "account"
    choice = choose(f"There is no {kind} called {name}.", [*items, Item(None, "Cancel")],
                    note="Did you mean one of these?" if near else "", leave="cancel")
    return (tool.login(name) or None) if choice is True else choice
