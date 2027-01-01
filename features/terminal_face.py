"""The conversation in a terminal: the live ASCII face, and under it just simple text."""

import contextlib
import os
import queue
import re
import sys
import textwrap
import threading
import time

import settings

FRAMES = 15  # per second
STATES = {"STANDBY": "resting", "LISTENING": "listening", "THINKING": "thinking",
          "LOOKING": "looking at your screen", "SPEAKING": "speaking"}


class Conversation:
    """What was said so far, and how the face should look right now. Fed by core events."""

    def __init__(self, name: str, user: str):
        self.name, self.user = name, user  # who speaks, as shown before each line
        self.lines = []  # [who, text], oldest first
        self.state, self.mood, self.level = "STANDBY", "neutral", 0.0
        self.answers = 0  # goes up when an answer starts
        self.awake = self.over = self._answering = False

    @property
    def status(self) -> str:
        return STATES[self.state] if self.awake else "waking up"

    def on_event(self, kind: str, value):
        self.awake = self.awake or kind in ("word", "error")
        if isinstance(value, str):  # a stray control character would move the cursor
            value = re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", value)
        if kind == "state":
            self.state = value
            if value in ("STANDBY", "LISTENING"):
                self.level, self._answering = 0.0, False
        elif kind == "mood":
            self.mood = value
        elif kind == "level" and self.state != "LISTENING":  # the microphone must not move the mouth
            self.level = value
        elif kind == "heard":
            self.lines.append([f"{self.user}:", value])
            self._answering = False
        elif kind == "word":
            if not self._answering:
                self._answering = True
                self.answers += 1
                self.lines.append([f"{self.name}:", ""])
            self.lines[-1][1] += value
            self.level = max(self.level, 0.6)  # the mouth also moves when the voice is off
        elif kind == "answer":
            self._answering = False
        elif kind == "error":
            self.lines.append(["!", value])
        elif kind == "bye":
            self.over = True

    def text(self, width: int) -> list:
        """The conversation as lines that fit the terminal."""
        rows = []
        for who, said in self.lines:
            rows += textwrap.wrap(f"{who} {said.strip()}", width, subsequent_indent="  ")
        return rows


def compose(face: list, face_width: int, talk: Conversation, typed: str, width: int, height: int) -> list:
    """Every row of the screen, top to bottom."""
    margin = " " * ((width - face_width) // 2)
    status = f"{talk.name} is {talk.status}"
    prompt = f"> {typed}"[-(width - 1):]
    room = height - len(face) - 3
    said = talk.text(width - 1)[-room:]
    said += [""] * (room - len(said))
    return [*(margin + row for row in face), status.center(width - 1).rstrip(), "", *said, prompt]


class Screen:
    """Writes only the rows that changed, on a separate page of the terminal. Too wide a row is cut, not wrapped."""

    def __init__(self):
        os.system("")  # lets the classic Windows console understand colors
        self._out, self._shown = sys.stdout, []
        self._write("\x1b[?1049h\x1b[2J\x1b[?7l")

    def show(self, rows: list, cursor: int):
        if len(rows) != len(self._shown):
            self._shown = [None] * len(rows)
        changed = [f"\x1b[{n + 1};1H{row}\x1b[K" for n, row in enumerate(rows) if row != self._shown[n]]
        self._shown = rows
        self._write(f"\x1b[?25l{''.join(changed)}\x1b[{len(rows)};{cursor + 1}H\x1b[?25h")

    def size(self) -> tuple:
        return os.get_terminal_size(self._out.fileno())

    def close(self):
        self._write("\x1b[?7h\x1b[?1049l")

    def _write(self, text: str):
        self._out.write(text)
        self._out.flush()


def edit(typed: str, key: str) -> str:
    """The input line after one key."""
    if key == "\b":
        return typed[:-1]
    return typed + key if key.isprintable() or key in "\u200c\u200d" else typed  # these two join Hindi letters


def _keys():
    """The keys pressed since the last call, without waiting."""
    import msvcrt

    while msvcrt.kbhit():
        key = msvcrt.getwch()
        if key in "\x00\xe0":  # arrows and function keys come as two
            msvcrt.getwch()
        elif key == "\x03":
            raise KeyboardInterrupt
        else:
            yield key


def room_for_face(width: int, height: int) -> int:
    """How many rows the face can have in a terminal of this size. 0 when it is too small."""
    rows = min(46, height - 9, (width - 1) // 2)
    return rows if rows >= 16 else 0


def run(core_class, hear: bool):
    """Talk to Markus until the user says goodbye or presses Ctrl+C."""
    from PyQt6.QtGui import QGuiApplication

    from features.ascii_art import to_ansi, to_ascii
    from features.avatar import AvatarRenderer, pick

    s = settings.load()
    talk = Conversation(s["ai_name"], s["username"] or "You")
    print(f"{talk.name} is waking up...")
    app = QGuiApplication([])  # noqa: F841  the renderer needs it to stay alive
    face = AvatarRenderer(pick(s), 512)
    events = queue.SimpleQueue()
    core = core_class(lambda *event: events.put(event), hear=hear, speak=hear)
    screen, typed, answers, codes, last = Screen(), "", 0, None, time.monotonic()
    try:
        # What other parts print would tear the picture apart. Their problems arrive as events.
        with open(os.devnull, "w", encoding="utf-8") as nowhere, \
                contextlib.redirect_stdout(nowhere), contextlib.redirect_stderr(nowhere):
            threading.Thread(target=core.start, daemon=True).start()
            while not talk.over:
                while not events.empty():
                    talk.on_event(*events.get())
                for key in _keys():
                    if key == "\r":  # in a thread, so that it can interrupt an answer
                        threading.Thread(target=core.respond, args=(typed,), daemon=True).start()
                        typed = ""
                    else:
                        typed = edit(typed, key)
                face.set_mood(talk.mood)
                if talk.answers != answers:
                    answers = talk.answers
                    face.gesture()
                now = time.monotonic()
                width, height = screen.size()
                rows, picture = room_for_face(width, height), []
                if rows:
                    codes, colors = to_ascii(face.frame(now - last, talk.level), rows, codes)
                    picture = to_ansi(codes, colors, s["ascii_color"])
                if not hear:
                    talk.level *= 0.7  # words arrive in bursts; let the mouth close between them
                last = now
                screen.show(compose(picture, rows * 2, talk, typed, width, height), min(len(typed) + 2, width - 1))
                time.sleep(max(0.0, 1 / FRAMES - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        width = screen.size()[0]
        screen.close()
        print("\n".join(talk.text(width - 1)))  # keep the talk in the scrollback
        core.shutdown()
        face.close()
