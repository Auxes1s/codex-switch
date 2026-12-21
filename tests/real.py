"""Homes in which the real Codex and Claude Code run, cut off from accounts and network.

Logins, quota and conversations are synthetic. A local server plays the ChatGPT backend,
every other request goes to a closed port, and programs that always refuse take the place
of the macOS Keychain and the browser. Used by real-programs.test.py and by
record-transcripts.py --real. POSIX only.
"""

import base64
import http.server
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from terminal import Terminal


REPO = Path(__file__).resolve().parents[1]
CLOSED_PORT = "http://127.0.0.1:1"
RESETS = 7800  # Seconds until the limits reset.


class RealHome:
    """Two accounts, `work` at its limit and `personal` with quota left, and one conversation of `work`."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.home = self.root / "home"
        self.project, self.notes, programs = self.home / "shop", self.home / "notes", self.root / "programs"
        for folder in (self.project, self.notes, programs):
            folder.mkdir(parents=True)
        for name in ("security", "open", "xdg-open"):
            (programs / name).write_text("#!/bin/sh\nexit 44\n")
            (programs / name).chmod(0o755)
        self.env = {
            "HOME": str(self.home), "LANG": "en_US.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "BROWSER": str(programs / "open"),
            "PATH": os.pathsep.join([str(programs), str(REPO / "bin"), str(Path(sys.executable).parent), os.environ["PATH"]]),
            "HTTPS_PROXY": CLOSED_PORT, "HTTP_PROXY": CLOSED_PORT, "ALL_PROXY": CLOSED_PORT, "NO_PROXY": "127.0.0.1",
        }

    def close(self):
        pass

    def run(self, *arguments):
        result = subprocess.run([self.command, *map(str, arguments)], env=self.env, cwd=self.project, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(f"{arguments} exited {result.returncode}: {result.stdout}{result.stderr}")
        return result.stdout.strip()

    def terminal(self, *arguments, cwd=None):
        return Terminal([self.command, *arguments], self.env, cwd or self.project, rows=36, columns=110)

    def logins(self):
        return {name: self.login_file(name).read_bytes() for name in ("personal", "work")}


class Backend(http.server.BaseHTTPRequestHandler):
    """The part of the ChatGPT backend that Codex asks for accounts and quota."""

    used = {"work": (100, 40), "personal": (5, 12)}  # Percent of the 5-hour and the weekly limit.

    def do_GET(self):
        account, now, body = self.headers.get("chatgpt-account-id"), int(time.time()), None
        if account in self.used and self.path.split("?")[0].endswith("/usage"):
            windows = {key: {"used_percent": percent, "limit_window_seconds": seconds, "reset_after_seconds": RESETS + extra,
                             "reset_at": now + RESETS + extra}
                       for key, percent, seconds, extra in zip(("primary_window", "secondary_window"), self.used[account],
                                                               (18000, 604800), (0, 3 * 86400))}
            allowed = max(self.used[account]) < 100
            body = {"account_id": account, "user_id": "user-" + account, "plan_type": "plus",
                    "rate_limit": {"allowed": allowed, "limit_reached": not allowed, **windows}}
        elif account in self.used and self.path.endswith("/accounts/check"):
            body = {"accounts": [{"id": account, "plan_type": "plus", "structure": "personal", "can_access_with_session": True,
                                  "workspace_backend_origin": "https://chatgpt.com", "account_routing_override": "NO_CONSTRAINT"}],
                    "account_ordering": [account], "default_account_id": account}
        data = json.dumps(body or {}).encode()
        self.send_response(200 if body else 404)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


class RealCodex(RealHome):
    command, app = "codex-switch", "OpenAI Codex"
    limit_message = "work is at its limit, resets in 2h"

    def __init__(self, root, binary):
        super().__init__(root)
        self.env["CODEX_SWITCH_CODEX_BIN"] = binary
        self.server = subprocess.Popen([sys.executable, __file__], stdout=subprocess.PIPE, text=True)
        port = int(self.server.stdout.readline())
        central = self.home / ".codex"
        central.mkdir(mode=0o700)
        trusted = "".join(f'[projects."{folder}"]\ntrust_level = "trusted"\n' for folder in (self.project, self.notes))
        (central / "config.toml").write_text(
            'model = "test-model"\nmodel_provider = "test_provider"\ncheck_for_update_on_startup = false\n'
            f'chatgpt_base_url = "http://127.0.0.1:{port}/backend-api/"\n{trusted}'
            f'[model_providers.test_provider]\nname = "Test provider"\nbase_url = "{CLOSED_PORT}/v1"\n'
            'wire_api = "responses"\nrequires_openai_auth = true\n')
        for name in ("personal", "work"):
            home = self.home / f".codex-{name}"
            home.mkdir(mode=0o700)
            claims = {"email": f"{name}@example.com", "sub": name, "exp": 4102444800, "https://api.openai.com/auth": {
                "chatgpt_plan_type": "plus", "chatgpt_account_id": name, "chatgpt_user_id": "user-" + name}}
            token = "e30." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".x"
            (home / "auth.json").write_text(json.dumps({
                "auth_mode": "chatgpt", "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "tokens": {"id_token": token, "access_token": token, "refresh_token": "fake-" + name, "account_id": name}}))
            (home / "auth.json").chmod(0o600)
            self.run(name)
        spec = importlib.util.spec_from_file_location("compatibility", REPO / "tests" / "codex-compatibility.test.py")
        compatibility = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compatibility)
        self.conversation = compatibility.fixture(central, self.project, "legacy")[0]
        self.title = "Synthetic shared conversation"

    def close(self):
        self.server.terminate()
        self.server.wait()
        self.server.stdout.close()

    def login_file(self, name):
        return self.home / f".codex-{name}" / "auth.json"

    def saved_conversations(self):
        return len(list((self.home / ".codex" / "sessions").rglob("*.jsonl")))


class RealClaude(RealHome):
    command, app = "claude-switch", "Claude Code v"
    limit_message = "work reached its 5-hour limit, which resets in 2h"

    def __init__(self, root, binary):
        super().__init__(root)
        self.env.update(CLAUDE_SWITCH_CLAUDE_BIN=binary, DISABLE_AUTOUPDATER="1", DISABLE_TELEMETRY="1",
                        DISABLE_ERROR_REPORTING="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
        self.profiles = self.home / ".config" / "claude-switch" / "profiles"
        for name in ("personal", "work"):
            self.run("add", name)
            self.login_file(name).write_text(json.dumps({"claudeAiOauth": {
                "accessToken": "fake-" + name, "refreshToken": "fake-refresh-" + name, "expiresAt": 4102444800000,
                "scopes": ["user:inference", "user:profile"], "subscriptionType": "max"}}))
            self.login_file(name).chmod(0o600)
            (self.profiles / name / ".claude.json").write_text(json.dumps({
                "hasCompletedOnboarding": True, "theme": "dark", "numStartups": 5,
                "oauthAccount": {"accountUuid": self.identifier("account", name), "emailAddress": f"{name}@example.com",
                                 "organizationUuid": self.identifier("organization", name)},
                "projects": {str(folder): {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True}
                             for folder in (self.project, self.notes)}}))
        self.run("work")
        self.title, self.conversation = "Fix the checkout rounding", str(uuid.uuid4())
        self.write_conversation()

    @staticmethod
    def identifier(*parts):
        return str(uuid.uuid5(uuid.NAMESPACE_DNS, "-".join(parts)))

    def write_conversation(self):
        """A transcript that `work` could not go on with, in the format of Claude Code 2.1.353."""
        now, previous, records = int(time.time()), None, [{
            "type": "session-owner", "sessionId": self.conversation, "accountUuid": self.identifier("account", "work"),
            "organizationUuid": self.identifier("organization", "work"), "via": "login"}]
        for role, text, extra in (
            ("user", self.title, {}), ("assistant", "I rounded every line item to cents before adding them up.", {}),
            ("user", "Now add a test for it", {}),
            ("assistant", "You've hit your session limit", {"isApiErrorMessage": True, "error": "rate_limit", "quotaLimits": {
                "status": "rejected", "rateLimitType": "five_hour", "resetsAt": now + RESETS}})):
            message = {"role": role, "content": text} if role == "user" else {
                "id": "msg_" + uuid.uuid4().hex, "type": "message", "role": role, "model": "claude-opus-5-5", "stop_reason": "end_turn",
                "content": [{"type": "text", "text": text}], "usage": {"input_tokens": 1, "output_tokens": 1}}
            records.append({"type": role, "uuid": str(uuid.uuid4()), "parentUuid": previous, "sessionId": self.conversation,
                            "cwd": str(self.project), "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now - 60)),
                            "isSidechain": False, "userType": "external", "version": "2.1.353", "message": message, **extra})
            previous = records[-1]["uuid"]
        folder = self.profiles / "work" / "projects" / str(self.project).replace("/", "-").replace(".", "-")
        folder.mkdir(parents=True)
        (folder / f"{self.conversation}.jsonl").write_text("".join(json.dumps(record) + "\n" for record in records))

    def login_file(self, name):
        return self.profiles / name / ".credentials.json"

    def saved_conversations(self):
        return len(list(self.profiles.glob("*/projects/*/*.jsonl")))


if __name__ == "__main__":  # Run as a program of its own, this is the backend. It prints its port.
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Backend)
    server.handle_error = lambda *_: None  # Codex may close a connection before it has read the answer.
    print(server.server_port, flush=True)
    server.serve_forever()
