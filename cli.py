"""The markus-ai command: everything the window does, from a terminal."""

import argparse
import sys

import settings
from config import adopt_old_data, older_copies

def show_settings(args):
    rule = settings.SETTINGS.get(args.key)
    if args.key and not rule:
        raise ValueError(f"There is no setting called {args.key}. See them all with: markus-ai settings")
    if args.value:
        if isinstance(rule.default, (list, dict)):
            raise ValueError(f"{args.key} is a list. Use: markus-ai memory, models or apps.")
        settings.update(**{args.key: settings.parse(args.key, " ".join(args.value))})
    current = settings.load()
    for key in [args.key] if args.key else settings.SETTINGS:
        rule = settings.SETTINGS[key]
        choices = f". One of: {', '.join(map(str, rule.choices))}" if rule.choices else ""
        print(f"{key} = {_shown(current[key])}\n    {rule.help}{choices}")
    if args.value and args.key == "models_dir":
        print("Close and open Markus again to use this folder.")


def _shown(value) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, (list, dict)):
        value = "; ".join(value)
    return str(value) or "(empty)"


def memory(args):
    from features.persona import forget, remember

    if args.action == "add":
        print(f"Remembered: {remember(' '.join(args.words))}")
    elif args.action == "forget":
        print(f"Forgotten: {forget(int(args.words[0]) if args.words and args.words[0].isdigit() else 0)}")
    elif args.action in ("on", "off"):
        settings.update(memory=args.action == "on")
        print(f"Memory of past conversations is {args.action}.")
    elif args.action == "erase":
        if args.yes or _confirm("Erase every past conversation? This cannot be undone."):
            _vault().erase()
            print("Every past conversation is erased. A Markus that is open now still knows its current talk until "
                  "you close it.\nWhat you asked me to remember is kept. Remove it with: markus-ai memory forget <number>")
            for copy in older_copies():
                print(f"An older version kept its own copy. Delete it yourself if you do not need it: {copy}")
    else:
        s = settings.load()
        print(f"Memory of past conversations is {'on' if s['memory'] else 'off'}.")
        print("What I always remember about you:" if s["facts"] else "You have not asked me to remember anything yet.")
        for number, fact in enumerate(s["facts"], 1):
            print(f"  {number}. {fact}")
        vault = _vault()
        print(f"Past conversations: {vault.count()}")
        for text in reversed(vault.recent(args.last)):
            print("  " + text.replace("\n", "\n  "))


def _vault():
    from Core.memory_vault import MarkusMemory

    return MarkusMemory()


def window(args):
    from app import main as open_window

    return open_window()


def _confirm(question: str) -> bool:
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="markus-ai", description="Your AI companion. Without a command, its window opens.")
    parser.set_defaults(run=window)
    commands = parser.add_subparsers(title="commands", dest="command", metavar="")

    def command(name, run, help, actions=(), words=""):
        sub = commands.add_parser(name, help=help, description=help)
        sub.set_defaults(run=run)
        if actions:
            sub.add_argument("action", nargs="?", default=actions[0], choices=actions, help=" | ".join(actions), metavar="action")
        if words:
            sub.add_argument("words", nargs="*", help=words)
        return sub

    command("window", window, "open the window")
    sub = command("settings", show_settings, "show or change settings")
    sub.add_argument("key", nargs="?", help="one setting, for example persona")
    sub.add_argument("value", nargs="*", help="its new value")
    sub = command("memory", memory, "what your companion remembers",
                  ("show", "add", "forget", "on", "off", "erase"), "the fact to add, or its number to forget")
    sub.add_argument("--last", type=int, default=5, metavar="N", help="how many past conversations to show")
    sub.add_argument("--yes", action="store_true", help="erase without asking")
    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parser().parse_args(argv)
    adopt_old_data()
    try:
        return args.run(args) or 0
    except ValueError as problem:
        print(problem, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
