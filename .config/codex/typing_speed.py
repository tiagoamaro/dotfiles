"""Estimate WPM from the visible Codex composer in this Rex pane."""

import json
import re
import subprocess
import unicodedata
from collections import deque

WINDOW_SECONDS = 10
IDLE_SECONDS = 3
MIN_SPAN_SECONDS = 3
SECONDS_PER_MINUTE = 60
CHARS_PER_WORD = 5
# A screen sample cannot distinguish short pastes from typing.
MAX_INSERTION = 32
MAX_COLUMNS = 4096
COMMAND_TIMEOUT = 0.3
DICTIONARIES = ("en_US", "en_GB", "pt_BR")
WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*(?=[^\w'’-]|\d|_)", re.UNICODE)
CURSOR = re.compile(r"\x1b\[(\d+);(\d+)H\s*$")
ESCAPE = re.compile(r"\x1b\[([0-9;:]*)([a-zA-Z])")
# The idle animation replaces some blank cells with Braille dots.
PROMPT = re.compile(r"^(?:.*│)?[ \u2800-\u28ff]*›[ \u2800-\u28ff]")
PLACEHOLDER = "Ask Codex to do anything"


def run(command, stdin=""):
    return subprocess.run(command, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          encoding="utf-8", check=True, timeout=COMMAND_TIMEOUT).stdout


def read_screen(block):
    rex = ["rex", "--autostart=false", "block", "call", "-b", block]
    # Rex's main screen includes shell scrollback. Only sample full-screen Codex.
    if json.loads(run([*rex, "modes"]))["screen"] != "alternate":
        return ""
    return json.loads(run([*rex, "format", '{"format":"vt","extra_cursor":true,"trim":true}']))["content"]


def plain_line(line):
    def replace(match):
        if match[2] == "C" and match[1].isdigit():
            return " " * min(int(match[1]), MAX_COLUMNS)
        return ""
    return ESCAPE.sub(replace, line)


def cells(line):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in line)


def composer(screen):
    cursor = CURSOR.search(screen)
    if not cursor:
        return None
    row, column = (int(n) - 1 for n in cursor.groups())
    lines = screen.split("\n")
    if not 0 <= row < len(lines):
        return None
    # The composer has a blank row before the shared footer. Exclude menus and
    # previous messages, which also use the › marker.
    footer_row = row + 2
    if footer_row >= len(lines) or "$ [" not in plain_line(lines[footer_row]):
        return None
    parts = []
    for line in reversed(lines[:row + 1]):
        line = plain_line(line).rstrip("\r")
        if marker := PROMPT.match(line):
            start = cells(marker[0])
            parts.append(line[marker.end():])
            break
        part = line.partition("│")[-1] if "│" in line else line
        if not part.strip():
            return None
        parts.append(part.lstrip())
    else:
        return None
    # The cursor distinguishes a typed space from the composer's padding.
    if column == start and len(parts) == 1 and parts[0].startswith(PLACEHOLDER):
        return ""
    last = parts[0].rstrip()
    if column > start + cells(last):
        last += " "
    return " ".join([p.rstrip() for p in reversed(parts[1:])] + [last])


def correct(words):
    pending = set(words)
    for language in DICTIONARIES:
        if not pending:
            break
        wrong = run(["aspell", "-d", language, "list"], "\n".join(pending) + "\n")
        pending.intersection_update(wrong.splitlines())
    return sum(word not in pending for word in words)


class Meter:
    def __init__(self, block):
        self.block = block
        self.thread = None
        self.previous = None
        self.samples = deque()
        self.raw = False

    def sample(self, thread, now):
        if not self.block:
            return None
        try:
            draft = composer(read_screen(self.block))
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            draft = None
        if thread != self.thread or draft is None:
            self.samples.clear()
            self.previous = None
            self.thread = thread
        if draft is None:
            return None
        old, self.previous = self.previous, draft
        while self.samples and now - self.samples[0][0] >= WINDOW_SECONDS:
            self.samples.popleft()
        if old is not None and draft.startswith(old) and 0 < len(draft) - len(old) <= MAX_INSERTION:
            words = [m[0].lower() for m in WORD.finditer(draft) if m.end() >= len(old)]
            try:
                count = 0 if self.raw else correct(words)
            except (OSError, subprocess.SubprocessError, ValueError):
                self.raw = True
                count = 0
            self.samples.append((now, count, len(draft) - len(old)))
        speed = 0
        if self.samples and now - self.samples[-1][0] <= IDLE_SECONDS:
            span = max(MIN_SPAN_SECONDS, now - self.samples[0][0])
            total = sum(chars / CHARS_PER_WORD if self.raw else words
                        for _, words, chars in self.samples)
            speed = int(total * SECONDS_PER_MINUTE / span + 0.5)
        return f"{speed} wpm" + (" (raw)" if self.raw else "")
