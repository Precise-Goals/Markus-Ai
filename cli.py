"""The markus-ai command: everything the window does, from a terminal."""

import argparse
import sys

from config import adopt_old_data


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
    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parser().parse_args(argv)
    adopt_old_data()
    try:
        return args.run(args) or 0
    except (KeyboardInterrupt, EOFError):
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
