#!/usr/bin/env python3
"""codex-switch in a real Windows console, typed at as a person would.

Windows 10 1809 or later. The launcher runs in a pseudo console (ConPTY), as it does in a
terminal window, under Windows PowerShell 5.1 and PowerShell 7 when they are installed.
Accounts are synthetic, and a small Python program stands in for Codex.
"""

import base64
import codecs
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))
from sandbox import CODEX  # noqa: E402
from screen import KEYS, Screen  # noqa: E402


REPO = Path(__file__).resolve().parents[1]
EXTENDED_STARTUPINFO_PRESENT, CREATE_UNICODE_ENVIRONMENT = 0x00080000, 0x00000400
PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, STARTF_USESTDHANDLES = 0x00020016, 0x00000100


class COORD(ctypes.Structure):
    _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE),
                ("lpAttributeList", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


class Console:
    """One command in its own Windows pseudo console. The same interface as terminal.Terminal."""

    def __init__(self, command, env, cwd, rows=40, columns=120):
        kernel32 = self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreatePseudoConsole.argtypes = [COORD, wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        kernel32.CreatePseudoConsole.restype = ctypes.c_long
        kernel32.ClosePseudoConsole.argtypes = [wintypes.HANDLE]
        kernel32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                                       ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
        kernel32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_size_t)]
        kernel32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
                                            wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
        for name in ("ReadFile", "WriteFile"):
            getattr(kernel32, name).argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        self.command = [str(part) for part in command]
        self.screen, self.raw, self.status, self.lock = Screen(rows, columns), "", None, threading.Lock()
        self.seen, self.parts = [], []  # For the transcript.
        input_read, self.input_write, self.output_read, output_write = (wintypes.HANDLE() for _ in range(4))
        self.check(kernel32.CreatePipe(ctypes.byref(input_read), ctypes.byref(self.input_write), None, 0))
        self.check(kernel32.CreatePipe(ctypes.byref(self.output_read), ctypes.byref(output_write), None, 0))
        self.console = wintypes.HANDLE()
        if kernel32.CreatePseudoConsole(COORD(columns, rows), input_read, output_write, 0, ctypes.byref(self.console)):
            raise OSError("could not create a pseudo console")
        kernel32.CloseHandle(input_read)
        kernel32.CloseHandle(output_write)

        size = ctypes.c_size_t()
        kernel32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        self.attributes = ctypes.create_string_buffer(size.value)
        self.check(kernel32.InitializeProcThreadAttributeList(self.attributes, 1, 0, ctypes.byref(size)))
        self.check(kernel32.UpdateProcThreadAttribute(self.attributes, 0, PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, self.console,
                                                      ctypes.sizeof(wintypes.HANDLE), None, None))
        startup = STARTUPINFOEXW(cb=ctypes.sizeof(STARTUPINFOEXW), lpAttributeList=ctypes.addressof(self.attributes))
        # Without this, a program started by a process with redirected output would write there instead.
        startup.dwFlags = STARTF_USESTDHANDLES
        block = "".join(f"{key}={value}\0" for key, value in env.items()) + "\0"
        self.process = PROCESS_INFORMATION()
        self.check(kernel32.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(self.command)), None, None,
                                           False, EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT,
                                           ctypes.create_unicode_buffer(block), str(cwd), ctypes.byref(startup), ctypes.byref(self.process)))
        self.reader = threading.Thread(target=self.read_output, daemon=True)
        self.reader.start()

    def check(self, succeeded):
        if not succeeded:
            raise ctypes.WinError(ctypes.get_last_error())

    def read_output(self):
        decoder, buffer, count = codecs.getincrementaldecoder("utf-8")("replace"), ctypes.create_string_buffer(65536), wintypes.DWORD()
        while self.kernel32.ReadFile(self.output_read, buffer, len(buffer), ctypes.byref(count), None) and count.value:
            text = decoder.decode(buffer.raw[:count.value])
            with self.lock:
                self.raw += text
                self.screen.feed(text)
                reply, self.screen.reply = self.screen.reply, ""
            if reply:
                self.write(reply)

    def write(self, text):
        data, written = text.encode(), wintypes.DWORD()
        self.kernel32.WriteFile(self.input_write, data, len(data), ctypes.byref(written), None)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.note()
        TRANSCRIPT.append((self.command, "\n".join(part for part in self.parts if part).strip("\n")))
        if self.status is None:
            self.kernel32.TerminateProcess(self.process.hProcess, 1)
        self.kernel32.ClosePseudoConsole(self.console)
        self.reader.join(5)
        for handle in (self.process.hProcess, self.process.hThread, self.input_write, self.output_read):
            self.kernel32.CloseHandle(handle)

    def text(self):
        with self.lock:
            return self.screen.text()

    def wait_for(self, *texts, timeout=60):
        deadline = time.monotonic() + timeout
        while any(text not in self.text() for text in texts):
            if time.monotonic() > deadline:
                raise AssertionError(f"{[t for t in texts if t not in self.text()]} did not appear after {self.command}. Screen:\n{self.text()}")
            time.sleep(0.05)
        return self.text()

    def press(self, *keys):
        for key in keys:
            self.write(KEYS.get(key, key))
            time.sleep(0.15)

    def row(self):
        """The row under the pointer of the newest menu."""
        return next((line[2:] for line in reversed(self.text().splitlines()) if line.startswith("> ")), "")

    def select(self, label):
        """Move the pointer to a row with the arrow keys and choose it, noting this in the transcript."""
        self.wait_for(label, "esc ")
        self.note(f"chooses “{label}”")
        for _ in range(30):
            row = self.row()
            if label in row:
                self.press("enter")
                return
            self.press("down")
            deadline = time.monotonic() + 5
            while self.row() in ("", row) and time.monotonic() < deadline:
                time.sleep(0.05)
        raise AssertionError(f"the pointer never reached {label!r}. Screen:\n{self.text()}")

    def note(self, action=None):
        """Add what is new on the screen, and what the person does next, to the transcript."""
        lines = [line.rstrip() for line in self.text().splitlines()]
        new = lines[len(os.path.commonprefix([lines, self.seen])):]
        self.seen = lines
        self.parts.append("\n".join(new).strip("\n"))
        if action:
            self.parts.append(f"\n» {action}\n")

    def finish(self, timeout=60):
        if self.kernel32.WaitForSingleObject(self.process.hProcess, int(timeout * 1000)):
            raise AssertionError(f"{self.command} did not exit. Screen:\n{self.text()}")
        code = wintypes.DWORD()
        self.kernel32.GetExitCodeProcess(self.process.hProcess, ctypes.byref(code))
        time.sleep(0.5)  # Let the last output arrive.
        self.status = code.value
        return self.status


TRANSCRIPT = []  # (command, screens) of each session, printed when the tests end.


def tearDownModule():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("\n##### Transcript of the Windows console sessions")
    for command, screens in TRANSCRIPT:
        shown = " ".join(Path(part).name if index == 0 else part for index, part in enumerate(command)
                         if index == 0 or index > command.index("-File") + 1)
        print(f"\n```text\n> {shown}\n{screens}\n```")


def token(**claims):
    return "x." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".x"


@unittest.skipUnless(os.name == "nt", "needs a Windows console")
class WindowsConsoleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="switch-console-")
        self.addCleanup(temporary.cleanup)
        root = self.root = Path(temporary.name).resolve()
        self.home = root / "home"
        self.project = self.home / "projects" / "shop"
        self.project.mkdir(parents=True)
        self.central = self.home / ".codex"
        self.central.mkdir()
        for name in ("personal", "work"):
            email = name + "@example.com"
            (self.home / f".codex-{name}").mkdir()
            (self.home / f".codex-{name}" / "auth.json").write_text(json.dumps({
                "auth_mode": "chatgpt", "last_refresh": "2026-12-01T00:00:00Z", "tokens": {
                    "id_token": token(sub=email, email=email), "access_token": token(exp=4102444800),
                    "refresh_token": "fake-" + name, "account_id": email}}))
        (self.central / ".codex-switch-active").write_text("work\n")
        (self.central / ".codex-switch-auth-isolation-v1").write_text("complete\n")
        (root / "codex.py").write_text(CODEX.replace("#!PYTHON", "#!python"))
        (root / "codex.cmd").write_text(f'@"{sys.executable}" "{root / "codex.py"}" %*\r\n')
        (root / "codex-quota.json").write_text(json.dumps({"work": {"primary": 100, "secondary": 40},
                                                           "personal": {"primary": 5, "secondary": 12}}))
        self.conversation = "01a1d6f2-6db7-76b0-a8dc-0c68fdbea1bf"
        (root / "codex-threads.json").write_text(json.dumps({"threads": [{
            "id": self.conversation, "name": "Fix checkout rounding", "cwd": str(self.project), "updatedAt": int(time.time()) - 180}]}))
        path = os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")])
        self.env = {key: value for key, value in os.environ.items() if key.upper() in (
            "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT", "COMSPEC", "PROGRAMFILES", "PROGRAMDATA", "SYSTEMDRIVE",
            "APPDATA", "LOCALAPPDATA", "PSMODULEPATH", "USERNAME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH")}
        self.env.update(PATH=path, CODEX_HOME=str(self.central), SANDBOX=str(root), CODEX_SWITCH_CODEX_BIN=str(root / "codex.cmd"),
                        LOCALAPPDATA=str(root / "appdata"),
                        PYTHONIOENCODING="utf-8", POWERSHELL_TELEMETRY_OPTOUT="1", POWERSHELL_UPDATECHECK="Off")

    def shells(self):
        found = [shell for shell in ("powershell.exe", "pwsh.exe") if shutil.which(shell)]
        if not found:
            self.skipTest("no PowerShell")
        return found

    def console(self, shell, *arguments):
        command = [shutil.which(shell), "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
                   "-File", str(REPO / "bin" / "codex-switch.ps1"), *arguments]
        return Console(command, self.env, self.project)

    def active(self):
        return (self.central / ".codex-switch-active").read_text().strip()

    def launches(self):
        events = self.root / "events.jsonl"
        lines = events.read_text().splitlines() if events.exists() else []
        return [json.loads(line) for line in lines if json.loads(line)["args"][:1] != ["app-server"]]

    def test_menu_switches_with_the_arrow_keys_and_offers_to_launch(self):
        for shell in self.shells():
            with self.subTest(shell=shell):
                (self.central / ".codex-switch-active").write_text("work\n")
                with self.console(shell) as screen:
                    screen.wait_for("Active account: work", "Resume a conversation", "Check quota", "esc quit")
                    screen.note("presses Down, Down, Up, Up and Enter")
                    screen.press("down", "down", "up", "up", "enter")  # Back on "Switch account".
                    screen.wait_for("personal@example.com", "5h 95% left")
                    screen.select("personal")
                    screen.select("Open Codex")
                    self.assertEqual(screen.finish(), 0)
                    screen.wait_for("[Codex opens as personal")
                self.assertEqual(self.active(), "personal")
                self.assertEqual(self.launches()[-1]["account"], "personal")

    def test_menu_signs_in_to_a_new_account(self):
        for shell in self.shells():
            with self.subTest(shell=shell):
                name = "studio" + shell[:2]
                with self.console(shell) as screen:
                    screen.select("Sign in")
                    screen.select("Sign in to another account")
                    screen.wait_for("Name this Codex account")
                    screen.note(f"types {name} and presses Enter")
                    screen.press(name, "enter")
                    screen.wait_for("Press Enter to finish in the browser")
                    screen.note("finishes signing in")
                    screen.press("enter")
                    screen.wait_for(f"Open Codex as {name}?")
                    screen.select("Not now")
                    self.assertEqual(screen.finish(), 0)
                self.assertEqual(self.active(), name)
                self.assertTrue((self.home / f".codex-{name}" / "auth.json").is_file())

    def test_menu_checks_quota_and_offers_the_best_account(self):
        for shell in self.shells():
            with self.subTest(shell=shell):
                (self.central / ".codex-switch-active").write_text("work\n")
                with self.console(shell) as screen:
                    screen.select("Check quota")
                    screen.wait_for("DASHBOARD", "What next?")
                    screen.select("Switch to personal")
                    screen.select("Not now")
                    self.assertEqual(screen.finish(), 0)
                self.assertEqual(self.active(), "personal")

    def test_continue_after_a_limit(self):
        for shell in self.shells():
            with self.subTest(shell=shell):
                (self.central / ".codex-switch-active").write_text("work\n")
                with self.console(shell, "continue") as screen:
                    self.assertEqual(screen.finish(), 0)
                    screen.wait_for("work is at its limit", 'Continuing "Fix checkout rounding" as personal')
                self.assertEqual(self.active(), "personal")
                self.assertEqual(self.launches()[-1]["args"][:2], ["resume", self.conversation])

    def test_typo_offers_the_closest_name(self):
        for shell in self.shells():
            with self.subTest(shell=shell):
                (self.central / ".codex-switch-active").write_text("personal\n")
                with self.console(shell, "wrok") as screen:
                    screen.wait_for("There is no account or command called wrok.", "closest match", "esc cancel")
                    screen.note("presses Enter")
                    screen.press("enter")
                    self.assertEqual(screen.finish(), 0)
                self.assertEqual(self.active(), "work")

    def test_escape_leaves_everything_as_it_was(self):
        for shell in self.shells():
            with self.subTest(shell=shell):
                (self.central / ".codex-switch-active").write_text("work\n")
                with self.console(shell) as screen:
                    screen.wait_for("Active account: work", "esc quit")
                    screen.note("presses Esc")
                    screen.press("esc")
                    self.assertEqual(screen.finish(), 0)
                self.assertEqual(self.active(), "work")


if __name__ == "__main__":
    unittest.main()
