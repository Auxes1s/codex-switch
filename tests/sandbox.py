"""A throwaway home with synthetic accounts, conversations and stand-ins for both CLIs.

The stand-ins copy the behavior of the real programs that the switchers rely on.
No real credentials, configuration or network access are involved. POSIX only.
"""

import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid


REPO = Path(__file__).resolve().parents[1]

STUB = r'''#!PYTHON
import base64, json, os, select, sys, time
from pathlib import Path

box, args = Path(os.environ["SANDBOX"]), sys.argv[1:]
native, skip = [], False
for arg in args:
    if skip:
        skip = False
    elif arg == "-c":
        skip = True
    elif arg != "--no-daemon":
        native.append(arg)

def record(account):
    with open(box / "events.jsonl", "a") as events:
        print(json.dumps({"program": PROGRAM, "args": native, "account": account, "cwd": os.getcwd()}), file=events)

def browser_login():
    """Wait like a browser login does. Enter stands in for finishing it there."""
    if sys.stdin.isatty():
        print("(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel. ", end="", flush=True)
        try:
            # Python can miss a Ctrl-C that arrives just before a read without a time limit.
            while os.name != "nt" and not select.select([sys.stdin], [], [], 0.1)[0]:
                pass
            finished = sys.stdin.readline()
        except KeyboardInterrupt:
            finished = ""
        if not finished:
            print()
            sys.exit(130)
    return os.environ.get("SANDBOX_LOGIN_EMAIL")

def state(name):
    try:
        return json.loads((box / name).read_text())
    except FileNotFoundError:
        return {}
'''

CODEX = STUB + r'''
PROGRAM = "codex"
home = Path(os.environ["CODEX_HOME"])
auth = home / "auth.json"
# A staged login runs in a temporary folder, on POSIX inside the profile's own home.
profile_home = home.parent if home.name.startswith(".codex-switch-login") else home
account = profile_home.name.removeprefix(".codex-") if profile_home.name.startswith(".codex-") else "new"

def token(**claims):
    return "x." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".x"

if native[:1] == ["app-server"]:
    quota = state("codex-quota.json").get(account, {})
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        method, reply = request["method"], {}
        if method == "account/read":
            if quota.get("expired"):
                reply = {"account": None, "requiresOpenaiAuth": True}
            else:
                reply = {"account": {"email": account + "@example.com", "planType": "plus"} if auth.exists() else None,
                         "requiresOpenaiAuth": True}
        elif method == "account/rateLimits/read":
            time.sleep(float(os.environ.get("SANDBOX_QUOTA_DELAY", 0)))
            now, windows = int(time.time()), {}
            for key, minutes in (("primary", 300), ("secondary", 10080)):
                if key in quota:
                    windows[key] = {"usedPercent": quota[key], "windowDurationMins": minutes,
                                    "resetsAt": now + quota.get("resets", 7800) + (3 * 86400 if key == "secondary" else 0)}
            reply = {"rateLimits": windows, "ordinaryUsageAllowed": max([0, *(quota.get(k, 0) for k in ("primary", "secondary"))]) < 100}
        elif method == "thread/list":
            reply = {"data": state("codex-threads.json").get("threads", []), "nextCursor": None}
        print(json.dumps({"id": request["id"], "result": reply}), flush=True)
    sys.exit(0)
record(account)
if native[:2] == ["login", "status"]:
    print("Logged in using ChatGPT" if auth.exists() else "Not logged in")
    sys.exit(0 if auth.exists() else 1)
if native[:1] == ["login"]:
    # The real Codex signs out before it starts a new login.
    auth.unlink(missing_ok=True)
    print("Starting local login server on http://localhost:1455.")
    email = browser_login() or account + "@example.com"
    auth.write_text(json.dumps({"auth_mode": "chatgpt", "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tokens": {
        "id_token": token(sub=email, email=email), "access_token": token(exp=4102444800),
        "refresh_token": "fake-" + str(time.time()), "account_id": email}}))
    print("Successfully logged in")
elif native[:1] == ["logout"]:
    auth.unlink(missing_ok=True)
elif state("codex-quota.json").get(account, {}).get("expired"):
    print("ERROR: Your access token could not be refreshed. Please log out and sign in again.")
    sys.exit(1)
else:
    print(f"[Codex opens as {account} in {os.getcwd()}: codex {' '.join(native)}]".replace(": codex ]", "]"))
    sys.exit(int(os.environ.get("SANDBOX_EXIT", 0)))
'''

CLAUDE = STUB + r'''
PROGRAM = "claude"
config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
identity = (config if "CLAUDE_CONFIG_DIR" in os.environ else Path.home()) / ".claude.json"
account = os.environ.get("CLAUDE_SWITCH_PROFILE", "plain claude")
login = config / ".credentials.json"
saved = json.loads(login.read_text()) if login.exists() else None
if native[-3:-1] == ["auth", "status"]:
    print(json.dumps({"loggedIn": bool(saved), "authMethod": "claude.ai" if saved else "none", "apiProvider": "firstParty",
                      "email": saved and saved["email"], "subscriptionType": saved and "max"}))
    sys.exit(0 if saved else 1)
record(account)
if native[:2] == ["auth", "login"]:
    print("Opening browser to sign in…")
    email = browser_login() or account + "@example.com"
    config.mkdir(parents=True, exist_ok=True)
    login.write_text(json.dumps({"email": email, "token": "fake-" + str(time.time())}))
    known = json.loads(identity.read_text()) if identity.exists() else {}
    identity.write_text(json.dumps(dict(known, oauthAccount={"accountUuid": "account-" + email, "emailAddress": email})))
    print("Login successful.")
elif native[:2] == ["auth", "logout"]:
    login.unlink(missing_ok=True)
else:
    print(f"[Claude Code opens as {account} in {os.getcwd()}: claude {' '.join(native)}]".replace(": claude ]", "]"))
    sys.exit(int(os.environ.get("SANDBOX_EXIT", 0)))
'''


class Sandbox:
    """Files and environment for one test."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.home = self.root / "home"
        self.project = self.home / "projects" / "shop"
        self.notes = self.home / "projects" / "notes"
        self.claude_state = self.home / ".config" / "claude-switch"
        programs = self.root / "programs"
        for folder in (self.project, self.notes, programs):
            folder.mkdir(parents=True)
        for name, source in (("codex", CODEX), ("claude", CLAUDE)):
            (programs / name).write_text(source.replace("PYTHON", sys.executable, 1))
            (programs / name).chmod(0o755)
        self.env = {
            "HOME": str(self.home), "SANDBOX": str(self.root), "LANG": "en_US.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
            # A login shell can rebuild PATH. Absolute paths keep every test away from the real programs.
            "CODEX_SWITCH_CODEX_BIN": str(programs / "codex"), "CLAUDE_SWITCH_CLAUDE_BIN": str(programs / "claude"),
            "PATH": os.pathsep.join([str(programs), str(REPO / "bin"), str(Path(sys.executable).parent), "/usr/bin", "/bin"]),
        }

    def run(self, *command, cwd=None, status=0, **variables):
        """Run a command without a terminal, as a script would."""
        result = subprocess.run([str(part) for part in command], env=dict(self.env, **variables), cwd=cwd or self.project,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        if status is not None and result.returncode != status:
            raise AssertionError(f"{command} exited {result.returncode}, not {status}:\n{result.stdout}{result.stderr}")
        return result

    def events(self, program=None):
        """What the stand-ins were asked to do, oldest first."""
        path = self.root / "events.jsonl"
        lines = path.read_text().splitlines() if path.exists() else []
        return [event for event in map(json.loads, lines) if program in (None, event["program"])]

    # Codex ----------------------------------------------------------------

    def codex_accounts(self, *names, active=None, signed_out=()):
        for name in names:
            self.run("codex-switch", "login", name)
        for name in signed_out:
            self.run("codex-switch", "add", name)
        if active or names:
            self.run("codex-switch", active or names[0])

    def codex_auth(self, name):
        return self.home / f".codex-{name}" / "auth.json"

    def codex_active(self):
        marker = self.home / ".codex" / ".codex-switch-active"
        return marker.read_text().strip() if marker.exists() else None

    def codex_quota(self, **accounts):
        """Percent used: work=(5-hour, weekly), or a dictionary with more detail."""
        (self.root / "codex-quota.json").write_text(json.dumps({
            name: dict(zip(("primary", "secondary"), used)) if isinstance(used, tuple) else used
            for name, used in accounts.items()}))
        (self.home / ".codex" / ".quota-cache.json").unlink(missing_ok=True)

    def codex_threads(self, *threads):
        """Conversations as (title, folder, minutes since the last message). Returns their IDs."""
        rows = [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, title)), "name": title, "cwd": str(folder),
                 "updatedAt": int(time.time()) - minutes * 60} for title, folder, minutes in threads]
        (self.root / "codex-threads.json").write_text(json.dumps({"threads": rows}))
        return [row["id"] for row in rows]

    # Claude Code ----------------------------------------------------------

    def claude_accounts(self, *names, active=None, signed_out=()):
        for name in names:
            self.run("claude-switch", "login", name)
        for name in signed_out:
            self.run("claude-switch", "add", name)
        if active or names:
            self.run("claude-switch", active or names[0])

    def claude_registry(self):
        return json.loads((self.claude_state / "profiles.json").read_text())

    def claude_active(self):
        return self.claude_registry()["active"]

    def claude_login(self, name):
        return self.claude_state / "profiles" / name / ".credentials.json"

    def claude_quota(self, **accounts):
        """Percent used, as the status line would have recorded it: work=(5-hour, weekly)."""
        now = int(time.time())
        for name, used in accounts.items():
            generation = self.claude_registry()["profiles"][name]["generation"]
            windows = {key: {"used_percentage": percent, "resets_at": now + reset, "observed_at": now - 60}
                       for key, percent, reset in zip(("five_hour", "seven_day"), used, (7800, 3 * 86400)) if percent is not None}
            path = self.claude_state / "usage" / f"{name}.json"
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps({"generation": generation, "rate_limits": windows}))

    def claude_conversation(self, title, folder, minutes, account="personal", limit=None, resets=7800):
        """Write a transcript, optionally one that ended on a usage limit. Returns its ID and path."""
        now, conversation = int(time.time()), str(uuid.uuid5(uuid.NAMESPACE_URL, title))
        path = self.claude_state / "profiles" / account / "projects" / Path(folder).name / f"{conversation}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        records = [
            {"type": "user", "cwd": str(folder), "sessionId": conversation, "message": {"role": "user", "content": title}},
            {"type": "session-owner", "accountUuid": f"account-{account}@example.com", "sessionId": conversation},
            {"type": "assistant", "cwd": str(folder), "message": {"content": [{"type": "text", "text": "Working on it."}]}},
        ]
        if limit:
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now - minutes * 60))
            records.append({
                "type": "assistant", "isApiErrorMessage": True, "error": "rate_limit", "apiErrorStatus": 429, "timestamp": stamp,
                "quotaLimits": {"status": "rejected", "rateLimitType": limit, "resetsAt": now + resets},
                "message": {"content": [{"type": "text", "text": "You've hit your limit"}]}})
        path.write_text("".join(json.dumps(record) + "\n" for record in records))
        os.utime(path, (now - minutes * 60,) * 2)
        return conversation, path
