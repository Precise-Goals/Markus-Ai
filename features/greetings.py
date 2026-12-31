"""The first and last words of a session, and what counts as a goodbye."""

import re

import settings

HELLOS = {
    "partner": "I'm right here with you.",
    "cheerful": "I'm so happy you're here!",
    "calm": "Take your time. I'm listening.",
    "professional": "Ready when you are.",
    "witty": "Try to keep up.",
}


def greeting(s: dict, hour: int) -> str:
    """The first words after a start, from the settings and the time of day."""
    part = (
        "Good morning" if 5 <= hour < 12
        else "Good afternoon" if 12 <= hour < 17
        else "Good evening" if 17 <= hour < 22
        else "Up late"
    )
    name = f", {s['username']}" if s["username"] else ""
    return f"{part}{name}{'?' if part == 'Up late' else '.'} {HELLOS[s['persona']]}"


def farewell(s: dict) -> str:
    """The last words before Markus closes."""
    return f"Bye{', ' + s['username'] if s['username'] else ''}. Talk to you soon."


EXIT_PHRASES = {"by", "bye", "bye bye", "goodbye", "good bye", "exit", "quit", "see you", "see you later", "alvida",
                "अलविदा", "बाय"}


def is_exit_command(text: str) -> bool:
    """Whether this is a goodbye and nothing else, for example "Okay, bye Markus!"."""
    words, name = (" ".join(re.sub(r"[.,!?।-]", " ", t.lower()).split()) for t in (text, settings.load()["ai_name"]))
    words = re.sub(rf"\b({re.escape(name)}|ok|okay|chalo|then|now)\b", " ", words)
    return " ".join(words.split()) in EXIT_PHRASES
