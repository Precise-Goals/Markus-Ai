# Risk register

Severity: **Critical** stops the product or exposes private data. **High**
breaks a main feature. **Medium** gives wrong or confusing results.

## Open defects

| ID | Severity | Problem | Where | Fix | Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| R1 | Critical | The development `.venv` points to a removed Python 3.14 | `.venv/pyvenv.cfg` | Rebuild on 3.12 or 3.14 | Tested |
| R2 | High | The VAD call zeroes the last 64 of every 512 samples sent to Whisper | `speech/speech_to_text.py:375` | Pass `audio_flat.copy()` | Tested |
| R3 | Critical | One transcription error leaves the mic muted until restart | `speech/speech_to_text.py:339` | Log it, call `resume_listening()` | Tested |
| R4 | Critical | No console in the `.exe`, so printing tokens crashes each AI answer and leaks a thread | `markus_core.py:156,181`, `speech/voice_layer.py:171` | Use `safe_print`; send the stop signal in `finally` | Tested in simulation |
| R5 | Critical | The build bundles `data/`: conversation log, vector database, notes | `jarvis.spec` | Remove the `data` entry, rebuild, do not share old builds | Tested |
| R6 | Critical | Fresh install: Qwen is saved to a path the brain does not read, and `llama-server.exe` is not supplied | `app.py:101`, `Core/brain_engine.py:20,82` | One shared path; fail loudly when a file is missing | Read |
| R7 | High | Replies are sent to Microsoft despite the offline promise; silent when offline | `speech/voice_layer.py:95` | Fall back to `pyttsx3`; correct the README | Read |
| R8 | High | Startup and AI errors are never shown | `app.py:746,1441`, `Core/brain_engine.py:154` | Connect `status_update`; report brain errors | Read |
| R9 | High | Profile and memory files are tracked in a **public** repository | `jarvis_memory/`, `config/user_profile.json`, `data/memory.txt` | `git rm --cached` and ignore them | Tested |
| R10 | High | README commands are not wired into the running app | `main.py:177`, `markus_core.py:107` | Move them into `MarkusCore` | Read |
| R12 | Medium | Follow-up questions lack recent chat history | `Core/brain_engine.py:128` | Send the last few turns within the token limit | Read |
| R13 | Medium | Cancel then Resume can run two downloads on one file | `app.py:1114,1136` | Wait for the old worker to stop | Read |
| R14 | Medium | The memory guard cannot see Qwen or Whisper usage | `sysutils/guardian.py` | Remove it or read `nvidia-smi` | Read |
| R15 | Medium | No automated tests | whole repo | Start with R2, R3, R10, R11 | Tested |
| R16 | Medium | An old second pipeline and unused downloads remain | `main.py`, `Core/LLM.py`, `speech/text_to_speech.py` | Delete after R10 | Read |

R9 detail: the tracked files currently hold a first name and one profile record;
`memory.txt` has only its header. The conversation log is ignored by git, and
no Hugging Face token was found in history. Untracking files does not remove
them from past commits.

R10 detail: `is_exit_command` must be fixed before it is wired in. It matches by
prefix, so "quite a nice day" would shut Markus down.

## Future risks

| ID | Risk | Trigger | Impact | Prevention |
| :--- | :--- | :--- | :--- | :--- |
| F1 | Edge TTS stops working | `edge-tts` uses an unofficial Microsoft endpoint | No voice | Working offline fallback |
| F2 | Search breaks | DuckDuckGo changes its HTML or blocks requests | Empty results | Detect zero results and say so; use an official API if needed |
| F3 | GPU runs out of memory | A larger model, longer context, or a game on the same 4 GB card | Errors that trigger R3 | Fix R3; measure total VRAM before any model change |
| F4 | Private history keeps growing | Every exchange is stored unencrypted, forever | Larger leak, noisier recall | Add a clear-history command and a retention limit |
| F5 | Web text steers the model | Search results go straight into the system prompt | Misleading answers; dangerous once tools can act | Keep web text out of the system prompt; confirm before any action |
| F6 | Wrong server answers | Any healthy service on port 8080 is trusted | Chats sent to another local program | Use a free port chosen at startup |
| F7 | Python or package drift | New Python release or removed package | Install fails, as in R1 | Pin the Python version; test a clean install |
| F8 | Mistakes stored as memory | Misheard speech and wrong answers are saved and reused | Errors repeat | Store explicit notes separately; allow deletion |
| F9 | Third-party licence terms | Selling or distributing builds that include PyQt6 (GPL or commercial) and other packages | Legal exposure | Review all licences before release |

## Closed

- **R11:** "battery" or "storage" in any question returned system status. The model now picks the
  tool (`Core/tools.py`), so these words no longer matter.
