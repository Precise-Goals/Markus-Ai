"""Checks a finished package before it is shared: python tests/check_package.py [folder]

It must hold both programs and nothing personal, and the terminal command must start on a new computer."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PRIVATE = re.compile(
    r"(^|/)(\.env|data|jarvis_memory|avatars|settings\.json|user_profile\.json|memory\.txt|interaction_log\.jsonl"
    r"|chroma\.sqlite3)(/|$)|\.(gguf|moc3|jsonl)$", re.I)
# Data folders of the libraries themselves.
LIBRARIES = re.compile(r"^_internal/(chromadb|live2d|faster_whisper|nvidia|certifi|numpy|av|onnxruntime)/", re.I)


def private_files(folder: Path) -> list:
    names = [file.relative_to(folder).as_posix() for file in folder.rglob("*") if file.is_file()]
    return [name for name in names if PRIVATE.search(name) and
            (not LIBRARIES.match(name) or name.endswith((".gguf", ".moc3", ".sqlite3", ".jsonl", ".env")))]


def check(folder: Path) -> list:
    problems = [f"private or licensed file: {name}" for name in private_files(folder)]
    problems += [f"missing: {name}" for name in ("Markus.exe", "markus-ai.exe", "_internal/README.md") if not (folder / name).exists()]
    if problems:
        return problems
    with tempfile.TemporaryDirectory() as empty:
        for words, expected in ((["settings", "persona"], "persona = partner"), (["memory", "add", "Likes tea"], "Likes tea"),
                                (["settings", "facts"], "Likes tea"), (["doctor"], "PROBLEM")):
            run = subprocess.run([folder / "markus-ai.exe", *words], capture_output=True, text=True, encoding="utf-8",
                                 timeout=120, env={**os.environ, "MARKUS_DATA": empty}, stdin=subprocess.DEVNULL)
            if expected not in run.stdout or "Traceback" in run.stderr:
                problems.append(f"markus-ai {' '.join(words)}: {run.stdout[-600:]}{run.stderr[-600:]}")
    return problems


if __name__ == "__main__":
    found = check(Path(sys.argv[1] if len(sys.argv) > 1 else "dist/Markus"))
    print("\n".join(found) or "The package is clean and starts.")
    sys.exit(bool(found))
