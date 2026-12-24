"""The things the assistant can do besides talking."""

import re
from typing import NamedTuple

from features import apps


class ToolError(Exception):
    """The tool could not do it. The message is one plain sentence to speak."""


class Result(NamedTuple):
    say: str = ""  # to speak as it is
    context: str = ""  # facts the model answers from
    picture: bytes = b""  # a JPEG for a model that can see


class Tool(NamedTuple):
    use: str  # when to choose it, for the model
    argument: str = ""


TOOLS = {
    "open_app": Tool("open, start, launch or run an app on this computer (kholo, chalao, chalu karo)", "app name"),
    "system_status": Tool("this computer's own battery, charging, CPU, RAM or free disk right now"),
    "web_search": Tool("news, weather, prices, scores, timetables, or when told to search", "query"),
    "look_at_screen": Tool("anything about what is visible on the user's screen or window", "question"),
    "remember": Tool("only when told to remember, note or keep something in mind (yaad rakhna)", "fact"),
    "chat": Tool("everything else: talk, feelings, jokes, stories, advice, explanations, general knowledge"),
}

EXAMPLES = (
    ("open telegram", "open_app: telegram"),
    ("how are you today?", "chat"),
    ("discord chalu kar do", "open_app: discord"),
    ("why is the sky blue?", "chat"),
    ("what is the capital of Spain?", "chat"),
    ("how hot is my cpu running", "system_status"),
    ("what does RAM do?", "chat"),
    ("google the price of gold today", "web_search: price of gold today"),
    ("kal ka cricket score batao", "web_search: cricket score yesterday"),
    ("what does this error on my display say", "look_at_screen: what does the error say"),
    ("keep in mind that I have a dog named Bruno", "remember: The user has a dog named Bruno"),
    ("main bahut khush hoon", "chat"),
    ("how do I start a business?", "chat"),
    ("disk kitni khali hai", "system_status"),
    ("sing me a song", "chat"),
    ("mujhe lagta hai main bimar hoon", "chat"),
    ("who invented the telephone?", "chat"),
    ("kal garmi kitni hogi", "web_search: weather tomorrow"),
    ("do you know who I am?", "chat"),
    ("what did I just ask you to do?", "chat"),
    ("launch my email", "open_app: email"),
    ("why is my phone's battery draining so fast?", "chat"),
)

INSTRUCTIONS = "\n".join((
    "Choose what the assistant should do with the user's message. Reply with one line.",
    *(f"{name}{f': <{tool.argument}>' if tool.argument else ''}  - {tool.use}" for name, tool in TOOLS.items()),
))

# The engine can only write one of these lines, so the choice is always valid.
CHOICE = "root ::= " + " | ".join(
    f'"{name}: " [^\\n]+' if tool.argument else f'"{name}"' for name, tool in TOOLS.items()
)


def choice_messages(text: str) -> list:
    """The request that lets the model pick a tool for this sentence."""
    messages = [{"role": "system", "content": INSTRUCTIONS}]
    for said, choice in EXAMPLES:
        messages += [{"role": "user", "content": said}, {"role": "assistant", "content": choice}]
    return [*messages, {"role": "user", "content": text}]


def read_choice(line: str) -> tuple:
    """Split the model's line into a tool name and its argument."""
    match = re.fullmatch(r"(\w+)(?:: (.+))?", line.strip())
    name, argument = match.groups() if match else ("chat", None)
    if name not in TOOLS or bool(argument) != bool(TOOLS[name].argument):
        return "chat", ""
    return name, argument or ""


def run(name: str, argument: str) -> Result:
    """Do what the model chose. For "chat" the result is empty: the model just answers.

    The argument comes from a model, so it is only ever a name to look up or a text to search for."""
    if name == "chat":
        return Result()
    try:
        if name == "open_app":
            return Result(say=apps.open_app(argument))
    except apps.AppError as problem:
        raise ToolError(str(problem)) from None
    raise ToolError("I can't do that yet.")
