# Builds dist/Markus with Markus.exe (the window) and markus-ai.exe (the terminal command).
# One folder, because both share the same files and start faster than from one big file.
# The AI models and the avatars are downloaded on the user's computer and are never part of it.
# Build: pyinstaller --noconfirm markus.spec     Check: python tests/check_package.py

from PyInstaller.utils.hooks import collect_all

datas = [("assets", "assets"), ("config/fonts", "config/fonts"), ("Readme.md", "."), ("LICENSE", ".")]
binaries = []
# pynput and pyttsx3 choose a part for Windows while running, which PyInstaller cannot see.
hiddenimports = ["pynput.keyboard._win32", "pynput.mouse._win32", "pyttsx3.drivers.sapi5"]
for package in ("live2d", "faster_whisper", "chromadb", "nvidia"):
    found = collect_all(package)
    datas += found[0]
    binaries += found[1]
    hiddenimports += found[2]


def program(script, name, console):
    analysis = Analysis([script], pathex=[SPECPATH], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
                        excludes=["tkinter", "matplotlib", "IPython", "pytest", "torch"])
    exe = EXE(PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True, name=name, console=console,
              upx=False, icon="assets/logo.ico")
    return exe, analysis.binaries, analysis.datas


COLLECT(*program("app.py", "Markus", console=False), *program("cli.py", "markus-ai", console=True),
        upx=False, name="Markus")
