"""One local llama-server for every model, shared by the window and the terminal."""

import functools
import re
from pathlib import Path
from typing import Dict, NamedTuple, Optional

import settings
from config import MODELS_DIR
from sysutils.guardian import gpu_memory

UNREADABLE = re.compile(r"[#;]")  # llama-server's list of models ends a line here
STANDARD_CHAT = ("gemma-4-e2b-it-q4_0", "qwen2.5-1.5b-instruct-q4_k_m")  # best first
SMALL_CARD_MB = 6000


class EngineError(Exception):
    """The AI cannot answer. The message is one plain sentence for the user."""


class Model(NamedTuple):
    path: Path
    mmproj: Optional[Path]  # the part that lets a model see pictures


def engine_path() -> Path:
    path = Path(MODELS_DIR, "llama-cpp", "llama-server.exe")
    if not path.exists():
        raise EngineError("The AI engine is not installed yet. Run: markus-ai setup")
    return path


def _eyes_for(model: Path, folder: list) -> Optional[Path]:
    """The mmproj file made for this model, going by the file names."""
    eyes = [f for f in folder if f.name.lower().startswith("mmproj")]
    for file in eyes:
        base = re.sub(r"^mmproj[-_.]?|[-_.](f16|f32|bf16|q\d\w*)$", "", file.stem, flags=re.I)
        if base and model.stem.lower().startswith(base.lower()):
            return file
    return eyes[0] if len(eyes) == 1 and len(folder) == 2 else None


def find_models() -> Dict[str, Model]:
    """Every GGUF model in the models folder, plus the files the user added."""
    files = sorted(Path(MODELS_DIR).rglob("*.gguf"), key=lambda f: (len(f.parts), f))
    files += [Path(f) for f in settings.load()["model_files"]]
    models = {}
    for file in files:
        name = file.stem.lower()
        if name.startswith("mmproj") or name in models or not file.exists():
            continue
        models[name] = Model(file, _eyes_for(file, list(file.parent.glob("*.gguf"))))
    return models


def pick(purpose: str) -> str:
    """The name of the model to use for "chat" or "vision"."""
    models = find_models()
    chosen = settings.load()[f"{purpose}_model"]
    if chosen in models:
        return _readable(chosen, models[chosen])
    if chosen:
        raise EngineError(f"The model {chosen} was moved or deleted. Please choose another one.")
    if purpose == "vision":
        able = [name for name, model in models.items() if model.mmproj]
        able.sort(key=lambda name: name != pick("chat"))  # one model for both needs no switching
    else:
        able = [name for name in STANDARD_CHAT if name in models] or list(models)
    if not able:
        raise EngineError(f"No {purpose} model is installed yet. "
                          f"Run: markus-ai setup{' --vision' if purpose == 'vision' else ''}")
    return _readable(able[0], models[able[0]])


def _readable(name: str, model: Model) -> str:
    if re.search(r"[\[\]]", name) or any(UNREADABLE.search(str(path)) for path in model):
        raise EngineError(f"The AI engine cannot read names with # ; [ or ]. Please rename or move {model.path}")
    return name


@functools.cache  # asked before every answer, and it never changes
def _small_card() -> bool:
    gpu = gpu_memory()
    return bool(gpu) and gpu.total_mb < SMALL_CARD_MB


def model_list() -> str:
    """The models in the format llama-server reads. Only the one in use is loaded."""
    context = settings.load()["context"]
    chat = pick("chat")
    sections = []
    for name, model in find_models().items():
        try:
            _readable(name, model)
        except EngineError:
            continue  # it would make the whole list unreadable
        # Two places, so choosing a tool does not push the conversation out of memory.
        lines = [f"[{name}]", f"model = {model.path}", "n-gpu-layers = 99", f"c = {context * 2}", "parallel = 2"]
        if model.mmproj:
            lines.append(f"mmproj = {model.mmproj}")
            if _small_card():  # leaves room for speech recognition
                lines.append("no-mmproj-offload = true")
        if name == chat:
            lines.append("load-on-startup = true")
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + "\n"
