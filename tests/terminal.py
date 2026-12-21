"""Drive a command in a real pseudo-terminal and read its screen as a person would.

Shared by the menu tests and tests/record-transcripts.py. POSIX only.
"""

import codecs
import fcntl
import os
import pty
import re
import select
import signal
import struct
import termios
import time
import unicodedata


KEYS = {
    "up": "\x1b[A", "down": "\x1b[B", "enter": "\r", "esc": "\x1b", "tab": "\t",
    "backspace": "\x7f", "pagedown": "\x1b[6~", "ctrl-c": "\x03", "ctrl-d": "\x04",
}
SEQUENCE = re.compile(r"\x1b(?:\[([<=>0-9:;?]*)([ -/]*[@-~])|\][^\x07\x1b]*(?:\x07|\x1b\\)|[()][0-9A-Za-z]|[=>78])")


class Screen:
    """Enough terminal emulation for menus and full-screen programs: text, cursor movement and erasing."""

    def __init__(self, rows, columns):
        self.rows, self.columns = rows, columns
        self.lines, self.top, self.row, self.column = [[]], 0, 0, 0
        self.main = None  # The normal screen, while a full-screen program shows its own.
        self.pending = self.reply = ""

    def feed(self, text):
        text, position = self.pending + text, 0
        self.pending = ""
        while position < len(text):
            char = text[position]
            if char == "\x1b":
                match = SEQUENCE.match(text, position)
                if not match:
                    if len(text) - position < 32:
                        self.pending = text[position:]
                        return
                    position += 1
                    continue
                if match[2]:
                    self.control(match[1], match[2])
                position = match.end()
                continue
            position += 1
            if char == "\n":
                self.next_line()
            elif char == "\r":
                self.column = 0
            elif char == "\b":
                self.column = max(0, self.column - 1)
            elif char == "\t":
                for _ in range(8 - self.column % 8):
                    self.put(" ")
            elif char.isprintable() or char == "\xa0":
                self.put(" " if char == "\xa0" else char)

    def next_line(self):
        self.row += 1
        while len(self.lines) <= self.row:
            self.lines.append([])
        self.top = max(self.top, self.row - self.rows + 1)

    def put(self, char):
        width = 2 if unicodedata.east_asian_width(char) in "WF" else 1
        if self.column + width > self.columns:
            self.column = 0
            self.next_line()
        line = self.lines[self.row]
        line.extend(" " * (self.column + width - len(line)))
        line[self.column] = char
        if width == 2:
            line[self.column + 1] = ""
        self.column += width

    def go_to_row(self, row):
        self.row = max(self.top, min(row, self.top + self.rows - 1))
        while len(self.lines) <= self.row:
            self.lines.append([])

    def control(self, parameters, action):
        numbers = [int(number) if number.isdigit() else 0 for number in parameters.strip("?").split(";")]
        count = max(1, numbers[0])
        if parameters == "?1049" and action == "h" and not self.main:
            self.main = self.lines, self.top, self.row, self.column
            self.lines, self.top, self.row, self.column = [[]], 0, 0, 0
        elif parameters == "?1049" and action == "l" and self.main:
            (self.lines, self.top, self.row, self.column), self.main = self.main, None
        elif parameters[:1] in tuple("<=>?"):
            pass  # Settings that do not change what is on the screen.
        elif action == "A":
            self.go_to_row(self.row - count)
        elif action == "B":
            self.go_to_row(self.row + count)
        elif action == "C":
            self.column = min(self.columns - 1, self.column + count)
        elif action == "D":
            self.column = max(0, self.column - count)
        elif action == "G":
            self.column = count - 1
        elif action == "d":
            self.go_to_row(self.top + count - 1)
        elif action in ("H", "f"):
            self.go_to_row(self.top + count - 1)
            self.column = max(1, numbers[1] if len(numbers) > 1 else 1) - 1
        elif action == "X":
            line = self.lines[self.row]
            line[self.column:self.column + count] = " " * len(line[self.column:self.column + count])
        elif action == "K":
            line = self.lines[self.row]
            if numbers[0] == 1:
                line[:self.column + 1] = " " * len(line[:self.column + 1])
            else:
                self.lines[self.row] = line[:self.column] if numbers[0] == 0 else []
        elif action == "J":
            if numbers[0] == 0:
                self.lines[self.row] = self.lines[self.row][:self.column]
                del self.lines[self.row + 1:]
            else:
                self.lines[self.top:] = [[] for _ in self.lines[self.top:]]
        elif action == "n" and numbers[0] == 6:
            self.reply += f"\x1b[{self.row - self.top + 1};{self.column + 1}R"

    def text(self, lines=None):
        return "\n".join("".join(line).rstrip() for line in (self.lines if lines is None else lines)).rstrip()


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
        return next((line[2:] for line in self.text().splitlines() if line.startswith("❯ ")), "")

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
