# Markus: Apps, Models, Voice UI and Packaging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One Markus, usable from a window or a terminal, that installs its own AI engine, lets the user choose local models and apps, opens apps by voice, can look at the screen, and shows a voice animation driven by real sound.

**Architecture:** The window and the CLI are two thin front ends over the same Python modules and the same settings file. One local `llama-server` in router mode serves every model and keeps only one loaded, so chat and vision share 4 GB. The model may only choose from a fixed list of tools; plain Python code validates and runs them.

**Tech Stack:** Python 3.12, PyQt6, llama.cpp `b10786` (Vulkan), faster-whisper, edge-tts, pyttsx3, psutil, Pillow, argparse, PyInstaller, pytest (development only). No other new dependency.

**Spec:** The "Design" section below. Known defects (R1, R2...) are in [`docs/risks.md`](../../risks.md).

## Design

### What the user gets

```text
 Markus.                                        settings  -  []  x
 +--------------------------------------------------------------+
 |                      03:09:56 PM                             |
 |                 Welcome back, <name>                         |
 |               ( ring moves with real sound )                 |
 |                       LISTENING                              |
 |                  "Opening Spotify."                          |
 +--------------------------------------------------------------+

 Settings:  [ General ] [ Voice ] [ Models ] [ Apps ]
 Apps:      Search [ spot______ ]                [ Browse... ]
            [x] Spotify            Start menu
            [x] My Tool            D:\Tools\mytool.exe    [Remove]
```

```text
markus-ai                      open the window
markus-ai ask "open notepad"   one request, answer printed
markus-ai setup                download anything missing
markus-ai doctor               show what works and what is missing
markus-ai config list | get KEY | set KEY VALUE
markus-ai models list | add chat|vision FILE [--mmproj FILE] | use NAME | remove NAME
markus-ai apps list | add NAME PATH | open NAME | block NAME | allow NAME
```

### Decisions

| Topic | Decision | Why |
| :--- | :--- | :--- |
| Settings sync | One file, `%LOCALAPPDATA%\Markus\settings.json`. The window watches it | No sync protocol to break |
| llama.cpp version | Pin `b10786`, checked by SHA-256 | GitHub's "latest" release has no Windows files; `b10786` is the build tested here |
| Engine type | Vulkan zip (34 MB) | Works on NVIDIA, AMD and Intel and includes CPU code; the CUDA zips are far larger |
| Models | Presets file with `--models-max 1` | Tested: switching takes 2.6-4.0 s and memory does not add up |
| Tool selection | Exact "open <app>" phrases run directly; everything else uses the model's tool calling | Tested: 14 of 16 correct, 0.46 s median, on Qwen 2.5 1.5B |
| Opening apps | The model supplies a name only. Code matches it to a known app | A wrong or hostile answer cannot run a path or command |
| Which apps | All Start-menu apps allowed, individually blockable, plus browsed files | Useful at once; the user stays in control |
| Vision | On demand, one screenshot, never saved, off until its model is installed | Privacy, and 4 GB cannot hold everything |
| Package | One folder with `Markus.exe` and `markus-ai.exe`, shipped as a zip | A windowed exe cannot print to a terminal; one folder shares files and starts faster than one big exe |

### Approaches not chosen

- **Python bindings (`llama-cpp-python`) instead of the server:** needs a compiler or matching wheels, and an engine crash would take Markus down.
- **Ollama or LM Studio as a dependency:** a second large app to install and support.
- **One combined vision and chat model:** simpler, but unmeasured for tool calling here, and it holds more GPU memory all the time.

### Not included

Typing or clicking inside other apps, closing apps, camera input, wake word, interrupting speech, multiple users, and wiring up "remember" and "listen carefully" (R10).

## Global Constraints

- Windows 10/11 64-bit; Python 3.12; 4096 MiB GPU, with a working CPU fallback.
- User data lives only in `%LOCALAPPDATA%\Markus`; nothing personal goes in the repo or package.
- `llama-server` binds to `127.0.0.1`, on a free port, with a random API key per start.
- Never run a path, command or argument that came from a model or web page.
- Every download is resumable, checked for size and SHA-256, and moved into place only when complete.
- No failure is silent: each shows one plain sentence in the window and in the CLI.
- UI text uses sentence case and verb-first buttons ("Browse...", "Download models").
- Tests must not need a GPU, microphone, network or real app launches.

## Review Focus

1. **Two apps match** ("open Visual Studio" with Code also installed): ask which one, open nothing. (Task 6)
2. **Internet drops or disk fills during a download:** keep the partial file, say what happened, allow retry. (Task 3)
3. **`settings.json` is damaged or hand-edited:** keep a copy as `settings.json.bad`, start with defaults. (Task 2)
4. **The window and CLI run together:** share one server instead of loading two models. (Task 4)
5. **A chosen model or app was moved or deleted:** name the missing file and keep running. (Tasks 4 and 6)

## File Structure

| File | Responsibility |
| :--- | :--- |
| `settings.py` (new) | Defaults, load, validate, save |
| `Core/components.py` (new) | What must be downloaded; download and unpack |
| `Core/llama_server.py` (new) | Start, share and stop the server; write presets |
| `Core/tools.py` (new) | Tool list, schemas and execution |
| `Core/brain_engine.py` | Chat stream, tool-call handling |
| `features/apps.py` (new) | Find, match and open apps |
| `features/vision.py` (new) | Screenshot and image question |
| `speech/levels.py` (new) | Sound block to bar heights |
| `ui/visualizer.py` (new) | Ring animation, moved out of `app.py` |
| `ui/settings_view.py` (new) | The four settings tabs |
| `markus_cli.py` (new) | Terminal commands |
| `config.py` | Paths, plus constants read from `settings.py` |
| `jarvis.spec` | Two programs, one folder |

---

## Milestone A: Solid base

### Task 1: Working environment and the three crash fixes

**Files:**
- Create: `requirements-dev.txt` (`-r requirements.txt`, `pytest`), `tests/conftest.py`, `tests/test_speech.py`
- Modify: `speech/speech_to_text.py:339,375`, `speech/voice_layer.py:151-191`, `markus_core.py:151-189`, `requirements.txt`

**Interfaces:**
- Produces: `conftest.py` fixture `fake_audio`, which puts `MagicMock` modules in `sys.modules` for `sounddevice`, `faster_whisper`, `faster_whisper.vad`, `av`, `edge_tts` and `pynput`.

- [ ] **Step 1:** Rename `.venv` to `.venv-old`; create `.venv` with Python 3.12; install `requirements-dev.txt`. Ask the user before deleting `.venv-old`.
- [ ] **Step 2: Write failing tests**
  - `test_vad_cannot_change_recorded_audio`: a fake VAD sets its input to 0; run one loud chunk through `_process_audio_loop`; assert `stt.speech_chunks[-1]` still equals the input.
  - `test_mic_recovers_after_transcription_error`: `model.transcribe` raises `RuntimeError`; after the worker handles one item, assert `stt.muted is False` and `stt.state == "LISTENING"`.
  - `test_answer_without_console`: with `sys.stdout = None`, `_on_speech_heard("hello")` on a core with fake parts passes all tokens to the voice.
  - `test_failed_answer_leaves_no_thread`: a token generator that raises; assert the live thread count returns to its starting value.
- [ ] **Step 3:** Run `pytest tests/test_speech.py -v`. Expected: 4 failed.
- [ ] **Step 4: Fix:** pass `audio_flat.copy()` to the VAD; on error, log it and call `resume_listening()`; print tokens with `safe_print(token, end="")`; put the `None` sentinel and `join()` in `finally` in both voice methods.
- [ ] **Step 5:** Remove `torch`, `transformers`, `sentence-transformers`, `scipy`, `sherpa-onnx` and `sherpa-onnx-core` from `requirements.txt`. Reinstall in a clean environment; run `python -c "import markus_core"`. Expected: no error.
- [ ] **Step 6:** Run the tests. Expected: 4 passed. Commit `fix: keep mic audio intact and recover from speech errors`.

### Task 2: One settings file for window and CLI

**Files:**
- Create: `settings.py`, `tests/test_settings.py`
- Modify: `config.py`, `speech/speech_to_text.py:101-121`, `speech/voice_layer.py`, `Core/memory_vault.py`, `app.py:79-98,1371-1407`

**Interfaces:**
- Produces: `DATA_ROOT: Path`; `DEFAULTS: dict`; `load() -> dict`; `update(**changes) -> dict`; `parse(key: str, text: str) -> object`. `update` and `parse` raise `ValueError` with a readable message.

| Key | Default | Allowed |
| :--- | :--- | :--- |
| `username` | `""` | text |
| `theme` | `"dark"` | `dark`, `light` |
| `animation` | `"auto"` | `auto`, `full`, `reduced`, `off` |
| `fps` | `60` | `30`, `60` |
| `voice` | `"brian_multilingual"` | preset or Edge voice name |
| `voice_engine` | `"online"` | `online`, `offline` |
| `mic_threshold` | `0.012` | 0.001-0.1 |
| `turn_pause` | `0.7` | 0.3-3.0 |
| `whisper_model` | `"large-v3-turbo"` | `large-v3-turbo`, `small`, `base` |
| `models_dir` | `""`, meaning `DATA_ROOT/models` | existing folder |
| `models` | `{}` | name to `{purpose, path, mmproj}` |
| `chat_model`, `vision_model` | `"qwen2.5-1.5b"`, `""` | a key in `models`, or empty |
| `context` | `4096` | 2048-8192 |
| `custom_apps`, `blocked_apps` | `{}`, `[]` | name to path; names |

- [ ] **Step 1: Write failing tests** (with `DATA_ROOT` in `tmp_path`): defaults when no file exists; `update(fps=30)` survives a reload; `update(fps=45)` and `update(nope=1)` raise `ValueError`; a damaged file gives defaults and creates `settings.json.bad`; `parse("fps", "30") == 30`; an unknown key already in the file is kept on save.
- [ ] **Step 2:** Run `pytest tests/test_settings.py -v`. Expected: fail on import.
- [ ] **Step 3:** Implement. Save to a temporary file, then `os.replace`. `update` reloads the file before changing it, so the window and CLI do not undo each other.
- [ ] **Step 4:** Point `config.py` and the speech modules at `settings.load()`, removing the duplicate environment reads. Existing `.env` values are used only for keys absent from the file. Move `data/` and profile paths to `DATA_ROOT`; on first run, copy existing `data/` and the profile there without deleting the originals.
- [ ] **Step 5:** Run `git rm --cached jarvis_memory/chroma.sqlite3 config/user_profile.json data/memory.txt data/dataset_readme.md` and add those paths to `.gitignore`.
- [ ] **Step 6:** All tests pass. Commit `feat: share one settings file between window and CLI`.

### Task 3: Safe automatic downloads

**Files:**
- Create: `Core/components.py`, `tests/test_components.py`
- Modify: `app.py:101-132,494-661` (the worker calls the new module; IndicConformer entries are deleted)

**Interfaces:**
- Produces: `class Component(NamedTuple)`: `name, url, size, sha256, dest, unzip: bool, required: bool`; `COMPONENTS: list[Component]`; `missing(required_only=True) -> list[Component]`; `fetch(c, on_progress: Callable[[int, int], None], cancelled: Callable[[], bool]) -> None`; `class DownloadError(Exception)`.

| Name | Source | Bytes | SHA-256 | Required |
| :--- | :--- | :--- | :--- | :--- |
| `llama.cpp` | `github.com/ggml-org/llama.cpp/releases/download/b10786/llama-b10786-bin-win-vulkan-x64.zip` | 35208337 | `044ee17fb5bf14a9abec2d63c937a104641b60f9064b6cd805a2a72d57935e6a` | yes |
| `qwen2.5-1.5b` | URL already in `app.py:103` | 1117320736 | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` | yes |
| `qwen3-vl-2b` | `huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF`, `Qwen3VL-2B-Instruct-Q4_K_M.gguf` | 1107409952 | `089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae` | no |
| `qwen3-vl-2b-mmproj` | same repo, `mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf` | 445053216 | `f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82` | no |

Whisper keeps its own downloader: `setup` calls `faster_whisper.download_model(name, cache_dir=models_dir)`.

- [ ] **Step 1: Write failing tests** against a local `http.server` thread serving small files:
  - interrupted download resumes, and the final bytes are correct;
  - a server that ignores `Range` restarts cleanly;
  - a wrong hash raises `DownloadError`, removes the partial file and leaves any existing good file untouched;
  - too little disk space (patched `shutil.disk_usage`) raises before any request;
  - a connection error keeps the `.part` file and raises `DownloadError`;
  - cancel keeps the `.part` file;
  - a zip is unpacked to a temporary folder and appears at `dest` only when complete.
- [ ] **Step 2:** Run them. Expected: fail on import.
- [ ] **Step 3:** Implement with `urllib.request`: three tries, waiting 1, 2 and 4 seconds; require free space of `size * 2` for zips and `size * 1.1` otherwise. Do not send `HF_TOKEN`: these files are public.
- [ ] **Step 4:** Reuse the models folder beside the project when it exists, so this PC does not download again.
  When a model is found or downloaded, register it with `settings.update`: `qwen2.5-1.5b` as a chat model, and `qwen3-vl-2b` with its `mmproj` as the vision model. `markus-ai setup` fetches required items; `markus-ai setup --vision` adds the vision pair.
- [ ] **Step 5:** In the window, enable "Resume" only after the previous worker's `QThread.finished` fires (R13).
- [ ] **Step 6:** All tests pass. Commit `feat: download engine and models safely`.

### Task 4: One shared model server

**Files:**
- Create: `Core/llama_server.py`, `tests/test_llama_server.py`
- Modify: `Core/brain_engine.py:42-105,157-165`

**Interfaces:**
- Consumes: `settings.load()`, `DATA_ROOT`.
- Produces: `write_presets(s: dict) -> Path`; `ensure_running() -> Server`; `class Server(NamedTuple)`: `base_url, api_key, pid, owned`; `stop(server: Server) -> None`; `class ServerError(Exception)`.

- [ ] **Step 1: Write failing tests** with a tiny fake server script in place of `llama-server.exe`:
  - presets contain one section per existing model, and `mmproj` only when set;
  - a moved model file raises `ServerError` containing its path;
  - a second `ensure_running()` returns the same `pid` with `owned=False`;
  - a stale `runtime.json` whose process is gone starts a new server;
  - a process that exits at once raises `ServerError` containing the last log line.
- [ ] **Step 2:** Run them. Expected: fail on import.
- [ ] **Step 3:** Implement. Command: `llama-server --models-preset <file> --models-max 1 --host 127.0.0.1 --port <free> --api-key <random>`. Preset keys: `model`, `mmproj`, `c`, `n-gpu-layers = 99`. Save `{port, key, pid}` to `DATA_ROOT/runtime.json` and output to `llama.log`. Wait up to 60 s for `/health`.
- [ ] **Step 4:** `stop` ends only a server this process started, including its child processes (`psutil`), because router mode runs each model as a child.
- [ ] **Step 5:** `MarkusBrain` uses `ensure_running()` before each request and sends `"model": settings["chat_model"]`. If a request fails because the server vanished, restart it once, then raise.
- [ ] **Step 6:** Manual check on this PC: ask a question, end `llama-server.exe` in Task Manager, ask again. Expected: the second answer arrives. Commit `feat: run all local models through one shared server`.

## Milestone B: Terminal and actions

### Task 5: Built-in CLI

**Files:**
- Create: `markus_cli.py`, `tests/test_cli.py`
- Modify: `bin/markus-ai`, `.bat`, `.cmd`, `.ps1` (run `markus_cli.py` instead of `app.py`)

**Interfaces:**
- Consumes: Tasks 2-4. The `apps` commands are added in Task 6; `ask` gains tools in Task 7.
- Produces: `main(argv: list[str] | None = None) -> int`; exit code 0 for success, 1 for failure, 2 for wrong usage.

- [ ] **Step 1: Write failing tests:** `config set fps 30` then `config get fps` prints `30`; `config set fps 45` returns 1 and prints the allowed values; `models add chat missing.gguf` returns 1; `models add chat x.gguf` then `models use x` changes `chat_model`; `models remove` deletes the entry but never the file; `doctor` returns 1 and names each missing required component.
- [ ] **Step 2:** Run them. Expected: fail on import.
- [ ] **Step 3:** Implement with `argparse`. No arguments opens the window. Import PyQt and speech modules only inside the commands that need them. `models add` checks that the file starts with the bytes `GGUF`.
- [ ] **Step 4:** `doctor` reports: Python, settings path, components, GPU name and free memory (`nvidia-smi` when present), microphone, internet voice, offline voice.
- [ ] **Step 5:** All tests pass; `markus-ai doctor` works from another folder. Commit `feat: add the markus-ai command line`.

### Task 6: Find, choose and open apps

**Files:**
- Create: `features/apps.py`, `tests/test_apps.py`
- Modify: `markus_cli.py`

**Interfaces:**
- Produces: `class App(NamedTuple)`: `name, target, source` (`"start"` or `"custom"`); `list_apps(refresh=False) -> list[App]`; `find(name: str) -> list[App]`; `open_app(name: str) -> str`, returning the sentence to speak.

- [ ] **Step 1: Write failing tests** using the fixed list `Google Chrome, Visual Studio 2026, Visual Studio Code, Notepad, Uninstall Foo`:
  - `find("chrome")` gives Google Chrome; `find("vs code")` gives Visual Studio Code;
  - `find("visual studio")` gives two results, and `open_app` replies `Did you mean Visual Studio 2026 or Visual Studio Code?` and launches nothing;
  - `find("Windows Joke Generator")` gives nothing;
  - `find("C:\\Windows\\System32\\cmd.exe")` gives nothing;
  - uninstallers are hidden, and a blocked app replies that it is blocked;
  - a deleted custom app replies with its missing path;
  - a custom app takes priority over a Start app with the same name.
- [ ] **Step 2:** Run them. Expected: fail on import.
- [ ] **Step 3: Implement.** List with PowerShell `Get-StartApps | ConvertTo-Json` in UTF-8, cached for the session (133 entries on this PC). Match in order: exact name, all spoken words present, initials ("vs code"), then `difflib` at 0.85. Stop at the first level with any result.
- [ ] **Step 4:** Launch Start apps with `explorer.exe shell:AppsFolder\<AppID>` as an argument list, never a shell string; launch custom files with `os.startfile`. Accept only `.exe` and `.lnk` for custom apps.
- [ ] **Step 5:** Add the `apps` commands. Manual check: open one desktop app, one Store app and one browsed app. Commit `feat: open apps by name`.

### Task 7: Tool calling

**Files:**
- Create: `Core/tools.py`, `tests/test_tools.py`, `tests/tool_phrases.json`, `tests/eval_tools.py`
- Modify: `Core/brain_engine.py:107-155`, `markus_core.py:107-202`, `markus_cli.py`
- Delete: `features/router.py` (its status code moves to `Core/tools.py`)

**Interfaces:**
- Consumes: `open_app`, `find` (Task 6); `perform_web_search`; `Server` (Task 4).
- Produces: `class Tool(NamedTuple)`: `schema: dict, run: Callable[[dict], str], speak_directly: bool`; `TOOLS: dict[str, Tool]`; `direct_command(text: str) -> str | None`; `MarkusBrain.reply(text: str, context: str = "") -> Generator[str, None, None]`.

| Tool | Argument | Result |
| :--- | :--- | :--- |
| `open_app` | `name` | spoken directly |
| `system_status` | none | spoken directly |
| `web_search` | `query` | returned to the model as a `tool` message |

- [ ] **Step 1: Write failing tests** with a fake streaming server:
  - a tool call split over several chunks is joined and run once;
  - an unknown tool, broken JSON or missing argument runs nothing and falls back to a normal answer without tools;
  - `open_app` with no matching app also falls back when the user did not use an opening word;
  - at most one tool runs per request;
  - web text that says "open Notepad" launches nothing, because the second model call has no tools;
  - `direct_command("open notepad")` opens it without the model; `direct_command("open my heart")` is `None`;
  - an HTTP error raises `ServerError` instead of giving silence.
- [ ] **Step 2:** Run them. Expected: fail on import.
- [ ] **Step 3:** Implement. System instruction: `Call a tool only when the user asks for that action. Otherwise answer briefly.` Use temperature 0 for the request that offers tools. Opening words: `open, launch, start, run, kholo, chalao`.
- [ ] **Step 4:** Use `reply` in both `markus_core.py` and `markus-ai ask`. Speak `Something went wrong with the AI engine.` on `ServerError`.
- [ ] **Step 5:** Fill `tool_phrases.json` with 50 phrases: 15 open, 8 status, 7 search, 20 ordinary questions, at least 12 in Hindi or Hinglish. Run `python tests/eval_tools.py` on this PC. **Gate:** 45 of 50 correct and no wrong app opened. If it fails, compare `Qwen3-1.7B` using the same file before changing any code.
- [ ] **Step 6:** Record the score in `docs/metrics.md`. Commit `feat: let Markus use tools`.

## Milestone C: The window

### Task 8: Voice animation driven by real sound

**Files:**
- Create: `speech/levels.py`, `ui/visualizer.py`, `tests/test_levels.py`
- Modify: `app.py:306-488,667-765`, `speech/speech_to_text.py:275`, `speech/voice_layer.py:126-149`, `markus_core.py`

**Interfaces:**
- Produces: `bands(block: np.ndarray, rate: int, count: int = 30) -> np.ndarray`, values 0-1; optional `on_level: Callable[[np.ndarray], None]` on `ConversationalSTT` and `MarkusVoice`; `RadialSpectrumWidget.set_levels(levels)`.

| State | Look |
| :--- | :--- |
| Standby | still, dim ring |
| Listening | bars follow the microphone |
| Thinking | one slow sweep around the ring |
| Looking | sweep plus the text "LOOKING AT SCREEN" |
| Speaking | bars and ring size follow Markus's voice |
| Error | still ring, amber, with the reason below |

- [ ] **Step 1: Write failing tests:** silence gives all zeros; a 440 Hz tone peaks in one low band and a 4 kHz tone in a higher one; output is always 30 values from 0 to 1, including for empty and very loud blocks.
- [ ] **Step 2:** Run them. Expected: fail on import.
- [ ] **Step 3:** Implement `bands` with `numpy.fft.rfft`, logarithmic bands from 80 to 8000 Hz, and a square-root curve.
- [ ] **Step 4:** In the voice worker, write audio in 1024-sample pieces and report each piece's level, so the picture matches the sound and `stop()` works mid-sentence. Set "Speaking" at the first piece, not when synthesis starts.
- [ ] **Step 5:** Move the widget to `ui/visualizer.py` and mirror the 30 bands into 60 bars. Rise fast (0.5 per frame), fall slowly (0.15). Send levels through a Qt signal, never by direct calls from audio threads.
- [ ] **Step 6: Save power.** Use the `fps` setting; stop the timer when minimised, hidden or in a still state. `auto` follows the Windows "Animation effects" setting; `reduced` changes brightness only; `off` shows text only.
- [ ] **Step 7:** Connect `status_update` to the subtitle and the error state (R8).
- [ ] **Step 8:** Manual check at 60 fps: under 5% of total CPU while speaking and 0% when minimised. Commit `feat: drive the voice ring from real sound`.

### Task 9: Settings, models and apps screens

**Files:**
- Create: `ui/settings_view.py`, `tests/test_settings_view.py` (Qt `offscreen`)
- Modify: `app.py` (header button, stacked view, settings watcher)

**Interfaces:**
- Consumes: Tasks 2, 3, 4 and 6.
- Produces: `SettingsView(QWidget)` with signal `closed`; `MarkusApp.apply_settings(s: dict)`.

- [ ] **Step 1: Write failing tests:** changing a control writes `settings.json`; an outside change to the file updates the control within 1 second; two outside changes in a row are both seen; an invalid value shows its message beside the field; unticking an app adds it to `blocked_apps`.
- [ ] **Step 2:** Run them. Expected: fail on import.
- [ ] **Step 3: General and Voice tabs:** name, theme, animation, frame rate; voice, engine, microphone level with a live meter, pause length, Whisper size. State under the engine choice: `Online voices send Markus's replies to Microsoft.`
- [ ] **Step 4: Models tab:** one list each for Chat and Vision, showing name, size and missing files; `Add model...` (browse for `.gguf`), `Download`, `Use`, `Remove from list`.
- [ ] **Step 5: Apps tab:** search box, tick list, `Browse...` for `.exe` or `.lnk`, `Open` to test, `Refresh`. Load the list in a thread so the window never freezes.
- [ ] **Step 6:** Watch the file with `QFileSystemWatcher`, adding the path again after each change because `os.replace` drops it. Apply voice, animation and microphone settings live; restart the server only when `models` or `context` changes, after the current answer.
- [ ] **Step 7:** Every control works by keyboard with visible focus and a label. Apply `voice_engine`: use `pyttsx3` when `offline`, or when the online voice fails (R7).
- [ ] **Step 8:** Manual check: with the window open, run `markus-ai config set theme light`. Expected: it changes without a restart. Commit `feat: add settings, models and apps screens`.

## Milestone D: Sight and release

### Task 10: Look at the screen

**Files:**
- Create: `features/vision.py`, `tests/test_vision.py`
- Modify: `Core/tools.py`, `Core/brain_engine.py`, `markus_core.py`

**Interfaces:**
- Produces: `capture() -> bytes` (JPEG, longest side 1024); `look(question: str) -> str`; tool `look_at_screen(question)`, spoken directly.

- [ ] **Step 1: Measure first.** Run `markus-ai setup --vision` (about 1.5 GB), load Whisper, then ask five questions about real screens. Record peak GPU memory, time and answers in `docs/metrics.md`. **Gate:** no out-of-memory error, under 15 s including the model switch, and at least 4 of 5 answers useful. If memory fails, retry with `no-mmproj-offload = true`. If it still fails, stop this task and report the numbers.
- [ ] **Step 2: Write failing tests:** `capture` returns a JPEG no larger than 1024 pixels; the request uses `vision_model` and a `data:image/jpeg;base64,` image; no image file is written; with no vision model the reply is `Vision isn't set up yet. You can add it in Settings, under Models.`; the tool is offered only when a vision model is set.
- [ ] **Step 3:** Implement with `PIL.ImageGrab.grab()`. Emit the "Looking" state before capturing. The vision answer never triggers another tool.
- [ ] **Step 4:** Save only the spoken answer in history, never the image. Load the chat model again in the background afterwards.
- [ ] **Step 5:** All tests pass. Commit `feat: let Markus look at the screen on request`.

### Task 11: The package

**Files:**
- Modify: `jarvis.spec`, `Readme.md`, `docs/capabilities.md`, `docs/risks.md`
- Create: `tests/check_package.py`

- [ ] **Step 1: Write `check_package.py`:** it fails if `dist/Markus` contains `data/`, `.env`, `user_profile.json`, `interaction_log.jsonl` or any `chroma.sqlite3`, or if either program is missing; it then runs `markus-ai.exe doctor` and `markus-ai.exe config get fps` with `LOCALAPPDATA` set to an empty folder.
- [ ] **Step 2:** Run it on the current build. Expected: fail on private data.
- [ ] **Step 3:** Change the spec: folder build (`COLLECT`), `Markus.exe` (`console=False`) and `markus-ai.exe` (`console=True`), no `data` entry, `upx=False`, and unused hidden imports removed. Load bundled files from `sys._MEIPASS`.
- [ ] **Step 4: Speech on the GPU.** Add an optional component for the three `nvidia-*` wheels pinned in `requirements.txt`, using the URL, size and hash from `pypi.org/pypi/<name>/<version>/json`, unpacked to `DATA_ROOT/nvidia`. Make `setup_cuda_dlls` search there. Without it, Whisper uses the CPU and `doctor` says so.
- [ ] **Step 5:** Build, run `check_package.py`, and zip `dist/Markus`. Expected: pass.
- [ ] **Step 6: Clean-PC check** in Windows Sandbox or on a second PC: unzip, open, download, ask one question, open Notepad, change a setting from the CLI. Then disconnect the internet halfway through a download and retry.
- [ ] **Step 7:** Correct the README claims listed in `docs/capabilities.md`, close the fixed risks, and tell the user that the old `dist/Markus.exe` contains private data and should be deleted. Commit `build: ship Markus and its CLI in one clean package`.

---

## Requirement check

| Request | Task |
| :--- | :--- |
| Dynamic voice animation, optimised | 8 |
| Settings inside `Markus.exe` | 9 |
| Built-in CLI | 5 |
| Packaged exe | 11 |
| llama.cpp downloads itself without crashing | 3, 4 |
| Local models easy to reach for each use | 4, 5, 9 |
| CLI and exe stay in sync | 2, 9 |
| List, select, browse and open apps | 6, 9 |
| Tool calling | 7 |
| Vision | 10 |

## Main uncertainties

- **Vision on 4 GB** is not proven, so Task 10 starts with a measurement and may stop there.
- **Tool accuracy** was measured on 16 phrases only. Task 7 repeats it with 50.
- **Unsigned programs** may trigger a Windows SmartScreen warning. Removing it needs a paid signing certificate.
- **`context` 4096** doubles today's 2048 to fit tool descriptions. Task 7 should record its GPU memory.
