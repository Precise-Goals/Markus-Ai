"""The markus-ai command: everything the window does, from a terminal."""

import argparse
import sys

import settings
from config import adopt_old_data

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


def window(args):
    from app import main as open_window

    return open_window()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="markus-ai", description="Your AI companion. Without a command, its window opens.")
    parser.set_defaults(run=window)
    commands = parser.add_subparsers(title="commands", dest="command", metavar="")

    def command(name, run, help):
        sub = commands.add_parser(name, help=help, description=help)
        sub.set_defaults(run=run)
        return sub

    command("window", window, "open the window")
    sub = command("settings", show_settings, "show or change settings")
    sub.add_argument("key", nargs="?", help="one setting, for example persona")
    sub.add_argument("value", nargs="*", help="its new value")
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
