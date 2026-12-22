"""Drive a command in a real pseudo-terminal and read its screen as a person would.

Shared by the menu tests and tests/record-transcripts.py. POSIX only.
"""

import codecs
import fcntl
import os
import pty
import select
import signal
import struct
import termios
import time


from screen import KEYS, SEQUENCE, Screen  # noqa: F401


class Terminal:
    """One command running in its own pseudo-terminal."""

    def __init__(self, command, env, cwd, rows=30, columns=96):
        self.command = [str(part) for part in command]
        self.screen = Screen(rows, columns)
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.raw, self.status = "", None
        self.process, self.descriptor = pty.fork()
        if self.process == 0:
            try:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
                os.chdir(cwd)
                os.execvpe(self.command[0], self.command, dict({"TERM": "xterm-256color"}, **env))
            finally:
                os._exit(127)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        if self.status is None:
            os.kill(self.process, signal.SIGKILL)
        # macOS holds an exiting process until its terminal has been drained or closed.
        os.close(self.descriptor)
        if self.status is None:
            os.waitpid(self.process, 0)

    def read(self, timeout=0.05):
        """Take in pending output. Returns False once the command has closed the terminal."""
        if not select.select([self.descriptor], [], [], timeout)[0]:
            return True
        try:
            data = os.read(self.descriptor, 65536)
        except OSError:
            return False
        text = self.decoder.decode(data)
        self.raw += text
        self.screen.feed(text)
        if self.screen.reply:
            os.write(self.descriptor, self.screen.reply.encode())
            self.screen.reply = ""
        return bool(data)

    def text(self):
        return self.screen.text()

    def wait_for(self, *texts, timeout=20):
        """Wait until every text is on the screen, and return the screen."""
        deadline = time.monotonic() + timeout
        while any(text not in self.text() for text in texts):
            if not self.read() or time.monotonic() > deadline:
                missing = [text for text in texts if text not in self.text()]
                if missing:
                    raise AssertionError(f"{missing} did not appear after {self.command}. Screen:\n{self.text()}")
        return self.text()

    def wait_quiet(self, pause=0.4, timeout=10):
        """Wait until nothing new has been drawn for a moment."""
        deadline, last = time.monotonic() + timeout, time.monotonic()
        while time.monotonic() < min(deadline, last + pause):
            drawn = len(self.raw)
            if not self.read():
                return
            if len(self.raw) > drawn:
                last = time.monotonic()

    def wait_gone(self, text, timeout=20):
        deadline = time.monotonic() + timeout
        while text in self.text():
            if not self.read() or time.monotonic() > deadline:
                raise AssertionError(f"{text!r} is still on the screen:\n{self.text()}")
        return self.text()

    def press(self, *keys):
        """Send named keys, or any other text as typed."""
        for key in keys:
            os.write(self.descriptor, KEYS.get(key, key).encode())
            time.sleep(0.03)

    def row(self):
        """The row under the pointer of the newest menu."""
        return next((line[2:] for line in reversed(self.text().splitlines()) if line.startswith("❯ ")), "")

    def pointed_row(self):
        """The row under the pointer, once the menu is complete down to its last line."""
        self.wait_for("↑↓ move")
        return self.row()

    def select(self, label):
        """Move the pointer to a row with the arrow keys and choose it."""
        self.wait_for(label, "↑↓ move")
        for _ in range(100):
            row = self.row()
            if label in row:
                self.press("enter")
                return
            self.press("down")
            deadline = time.monotonic() + 5
            while self.row() in ("", row) and time.monotonic() < deadline:
                self.read()
        raise AssertionError(f"the pointer never reached {label!r}. Screen:\n{self.text()}")

    def finish(self, timeout=20):
        """Read until the command exits, and return its exit status."""
        deadline = time.monotonic() + timeout
        while self.read(0.1) and time.monotonic() < deadline:
            pass
        while self.status is None:
            done, status = os.waitpid(self.process, os.WNOHANG)
            if done:
                self.status = os.waitstatus_to_exitcode(status)
            elif time.monotonic() > deadline:
                raise AssertionError(f"{self.command} did not exit. Screen:\n{self.text()}")
            else:
                time.sleep(0.02)
        return self.status
