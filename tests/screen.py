"""A small terminal emulator: feed it what a program writes, and read the screen as a person would.

Shared by terminal.py (POSIX pseudo-terminals) and windows-console.test.py (Windows pseudo consoles).
"""

import re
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
