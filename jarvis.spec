# -*- mode: python ; coding: utf-8 -*-
# ==============================================================================
# PROJECT MARKUS: PYINSTALLER SPECIFICATION (JARVIS STANDALONE EXECUTABLE)
# ==============================================================================
# Builds a single-file, low-overhead Windows executable with borderless UI.
# Suppresses console window (console=False) and enforces UPX binary compression.
# Models (Qwen GGUF, IndicConformer) remain external in ./models to keep the exe lean.
# ==============================================================================

import os
import sys

block_cipher = None

project_dir = os.path.abspath(SPECPATH)

# Dynamic Datas: Include cached Google Font TTFs and metadata templates
datas = [
    (os.path.join(project_dir, "assets"), "assets"),
    (os.path.join(project_dir, "config", "fonts"), os.path.join("config", "fonts")),
    (os.path.join(project_dir, "data"), "data"),
    (os.path.join(project_dir, "basics"), "basics"),
    (os.path.join(project_dir, "LICENSE"), "."),
    (os.path.join(project_dir, "README.md"), "."),
]

# Required Hidden Imports for Offline Edge AI Pipeline
hiddenimports = [
    # GUI Framework
    "PyQt6",
    "PyQt6.QtCore",
    "PyQt6.QtGui",
    "PyQt6.QtWidgets",
    "PyQt6.sip",

    # Core AI & Runtime Inference
    "llama_cpp",
    "sherpa_onnx",
    "ctranslate2",
    "faster_whisper",
    "onnxruntime",
    "torch",

    # Vector Vault & Embeddings
    "chromadb",
    "chromadb.config",
    "chromadb.api",
    "chromadb.db",
    "sentence_transformers",

    # Speech Synthesis & Audio I/O
    "TTS",
    "edge_tts",
    "sounddevice",
    "av",
    "numpy",
    "scipy",

    # Networking & Asynchronous Loops
    "websockets",
    "aiohttp",
    "httpx",
    "urllib3",
    "requests",
    "psutil",

    # Internal Decoupled Subsystems
    "Core.brain_engine",
    "Core.memory_vault",
    "Core.LLM",
    "features.router",
    "features.web_search",
    "features.greetings",
    "features.deep_listening",
    "speech.listen_layer",
    "speech.voice_layer",
    "speech.speech_to_text",
    "speech.text_to_speech",
    "sysutils.guardian",
    "sysutils.pipeline_tracker",
    "sysutils.system",
    "sysutils.terminal",
    "markus_core",
]

# Excluded heavy unnecessary modules to keep executable lean
excludes = [
    "tkinter",
    "matplotlib",
    "notebook",
    "IPython",
    "pytest",
    "unittest",
]

a = Analysis(
    [os.path.join(project_dir, "app.py")],
    pathex=[project_dir],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(
    a.pure,
    a.zipped_data,
    cipher=block_cipher,
)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="Markus",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,                   # Enable UPX executable compression
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,              # SUPPRESSES COMMAND PROMPT WINDOW ON LAUNCH
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(project_dir, "assets", "logo.ico"),
)
