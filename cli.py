"""The markus-ai command: everything the window does, from a terminal."""

import argparse
import os
import sys
import threading

import settings
from config import adopt_old_data, older_copies
from Core.downloads import DownloadError, add_model, install, missing
from Core.llama_server import EngineError, find_models, pick
from features import apps
from features.avatar import AvatarError

GIB = 1024 ** 3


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


def models(args):
    if args.action == "add":
        print(f"Added {add_model(_words(args, 'the path of a GGUF file'))}")
    elif args.action == "use":
        name = _words(args, "the name of a model").lower()
        found = find_models()
        if name not in found:
            raise ValueError(f"There is no model called {name}. See them all with: markus-ai models")
        if args.vision and not found[name].mmproj:
            raise ValueError(f"{name} cannot see pictures. Its mmproj file is missing.")
        settings.update(**{"vision_model" if args.vision else "chat_model": name})
        print(f"{name} is now used for {'the screen' if args.vision else 'talking'}.")
    else:
        used = {}
        for purpose, label in (("chat", "talking"), ("vision", "the screen")):
            try:
                used.setdefault(pick(purpose), []).append(label)
            except EngineError as e:
                print(e)
        for name, model in find_models().items():
            note = f"  <- used for {' and '.join(used[name])}" if name in used else ""
            print(f"{name}  ({model.path.stat().st_size / GIB:.1f} GB{', can see' if model.mmproj else ''}){note}")


def manage_apps(args):
    if args.action == "add":
        if len(args.words) < 2:
            raise ValueError('Type a name and a file, like this: markus-ai apps add "My game" "C:\\Games\\game.exe"')
        name = " ".join(args.words[:-1])
        apps.add_app(name, args.words[-1])
        print(f"Added {name}. Say: open {name}")
    elif args.action == "list":
        for app in apps.find(" ".join(args.words)) if args.words else apps.list_apps():
            note = f"  ({app.target})" if app.custom else ""
            print(f"{app.name}{note}{'  [blocked]' if apps.is_blocked(app.name) else ''}")
    else:
        name = _words(args, "the name of an app")
        if args.action == "open":
            print(apps.open_app(name))
        elif args.action == "remove":
            apps.remove_app(name)
            print(f"Removed {name} from your list. The file is still there.")
        elif args.action == "block":
            print(f"{apps.block(name)} will not be opened any more.")
        else:
            print(f"{apps.allow(name)} may be opened again.")


def setup(args):
    from features import avatar

    parts = missing(vision=args.vision)
    if parts:
        for part in parts:
            print(f"  {part.title}  {part.size / GIB:.1f} GB")
        if not args.yes and not _confirm(f"Download {sum(p.size for p in parts) / GIB:.1f} GB?"):
            return 1
        for part in parts:
            install(part, on_progress=_progress(part.title))
            print()
    name = avatar.pick(settings.load())
    if not avatar.installed(name):
        title = avatar.AVATARS[name].title
        print(f"\nThe avatar {title} comes from its maker, Live2D Inc.\n{avatar.NOTICE}\n{avatar.TERMS}")
        if args.yes or _confirm(f"Accept these terms and download {title}?"):
            avatar.download(name, on_progress=_progress(title))
            print()
    print("Everything is ready. Start with: markus-ai")


def _progress(title: str):
    def show(done: int, total: int):
        share = done / total if total else 0
        print(f"\r{title[:28]:28} [{'#' * int(share * 30):30}] {share:4.0%}", end="", flush=True)
    return show


def doctor(args):
    from sysutils.doctor import check_all

    broken = 0
    print("The last check loads the AI model and can take a minute.\n")
    for name, problem, needed in check_all():
        mark = "ok" if not problem else "PROBLEM" if needed else "note"
        print(f"{mark:8} {name}{': ' + problem if problem else ''}", flush=True)
        broken += bool(problem and needed)
    print("\nReady. Start with: markus-ai" if not broken else "\nPlease fix what is marked PROBLEM, then run this again.")
    return 1 if broken else 0


def chat(args):
    from features import terminal_face
    from markus_core import MarkusCore

    talk = args.command == "talk"
    if args.words:
        return _ask_once(MarkusCore, " ".join(args.words))
    if not args.plain and sys.stdin.isatty() and sys.stdout.isatty() and terminal_face.room_for_face(*os.get_terminal_size()):
        try:
            return terminal_face.run(MarkusCore, hear=talk)
        except AvatarError as e:
            print(f"{e}\nTo download what is missing, run: markus-ai setup\nFor now we talk without the face.\n")
    return _plain_chat(MarkusCore, talk)


def _plain_chat(core_class, talk: bool):
    """The same conversation as simple lines, for small terminals, pipes and screen readers."""
    name, over, speaking = settings.load()["ai_name"], threading.Event(), False

    def on_event(kind, value):
        nonlocal speaking
        if kind == "word":
            print(value if speaking else f"{name}: {value}", end="", flush=True)
            speaking = True
        elif kind == "heard" and talk:
            print(f"You: {value}")
        elif kind in ("answer", "error"):
            if speaking:
                print()
            speaking = False
            if kind == "error":
                print(value, flush=True)
        elif kind == "bye":
            over.set()

    core = core_class(on_event, hear=talk, speak=talk)
    start = threading.Thread(target=core.start, daemon=True)
    try:
        start.start()
        while start.is_alive() and not over.wait(0.1):  # it ends when nobody listens (any more)
            pass
        while not over.is_set():
            core.respond(input("> "))
    except EOFError:  # the end of a pipe
        print()
    finally:
        core.shutdown()


def _ask_once(core_class, question: str) -> int:
    problems = []

    def on_event(kind, value):
        if kind == "word":
            print(value, end="", flush=True)
        elif kind == "error":
            problems.append(value)

    core = core_class(on_event, hear=False, speak=False)
    try:
        core.respond(question)
    finally:
        core.shutdown()
    print()
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


def window(args):
    from app import main as open_window

    return open_window()


def _words(args, what: str) -> str:
    if not args.words:
        raise ValueError(f"Please add {what}.")
    return " ".join(args.words)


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
    for name, help in (("chat", "type with your companion, face to face"), ("talk", "speak with your companion")):
        sub = command(name, chat, help)
        sub.add_argument("--plain", action="store_true", help="just text, without the face")
        if name == "chat":
            sub.add_argument("words", nargs="*", help="one question: prints the answer and ends")
        else:
            sub.set_defaults(words=[])
    sub = command("settings", show_settings, "show or change settings")
    sub.add_argument("key", nargs="?", help="one setting, for example persona")
    sub.add_argument("value", nargs="*", help="its new value")
    sub = command("memory", memory, "what your companion remembers",
                  ("show", "add", "forget", "on", "off", "erase"), "the fact to add, or its number to forget")
    sub.add_argument("--last", type=int, default=5, metavar="N", help="how many past conversations to show")
    sub.add_argument("--yes", action="store_true", help="erase without asking")
    sub = command("models", models, "the AI models on this computer", ("list", "use", "add"), "a model's name, or the path of a GGUF file")
    sub.add_argument("--vision", action="store_true", help="use it for looking at the screen")
    command("apps", manage_apps, "the apps your companion can open",
            ("list", "open", "add", "remove", "block", "allow"), "an app's name; to add one also its .exe or .lnk file")
    sub = command("setup", setup, "download what is missing")
    sub.add_argument("--vision", action="store_true", help="also what is needed to look at the screen")
    sub.add_argument("--yes", action="store_true", help="download and accept the avatar's terms without asking")
    command("doctor", doctor, "check that everything works")
    return parser


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parser().parse_args(argv)
    adopt_old_data()
    try:
        return args.run(args) or 0
    except (ValueError, EngineError, DownloadError, AvatarError) as problem:
        print(problem, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
