# Current capabilities

Markus is a single-user Windows voice assistant. Risk numbers (R1, R2...) refer
to [risks.md](risks.md).

## How a request flows

```text
Microphone
  -> noise gate + Silero VAD       speech/speech_to_text.py
  -> Whisper large-v3-turbo        speech/speech_to_text.py
  -> the model picks a tool        Core/tools.py
       |- open_app                 -> features/apps.py    -> spoken directly
       |- system_status            -> spoken directly
       |- web_search               -> DuckDuckGo results  -> the model answers
       |- look_at_screen           -> features/vision.py  -> the model answers
       `- anything else            -> ChromaDB lookup     -> the model answers
  -> Edge TTS, sentence by sentence   speech/voice_layer.py
  -> interaction log + ChromaDB       Core/memory_vault.py
```

`markus_core.py` runs this flow. `app.py` is the desktop window around it, and
`main.py` starts the same flow in a terminal.

## Feature status

"Working" means the code path is complete; see the caveats.

| Feature | Status | Notes |
| :--- | :--- | :--- |
| Speech to text (English, Hindi, Hinglish) | Partial | Input audio is damaged (R2); one error mutes the mic (R3) |
| Local answers with Qwen 2.5 1.5B | Working from source | Expected to fail in the `.exe` (R4). No chat history is sent (R12) |
| Spoken replies | Working, online only | Text goes to Microsoft; silent without internet (R7) |
| Hindi voice selection | Working | Chosen when the text contains Devanagari |
| Web search | Working from source, online only | The model decides when to search. Reads DuckDuckGo HTML, so a page change can break it, and DuckDuckGo sometimes refuses automatic searches |
| CPU, RAM, disk, battery status | Working | Read when the model picks this tool |
| Opening apps by name | Working | Installed apps and files the user added; asks when two fit |
| Looking at the screen | Working with a vision model | One picture of the active monitor, never saved |
| Long-term recall | Working | Similarity search over past exchanges; stores the first 120 characters of a reply |
| Self-knowledge | Working | Indexes the main README, including its outdated claims |
| Sleep after silence, wake on key press | Working | About 9 seconds of silence; any key wakes it |
| Desktop window, themes, onboarding | Working from source | Startup failures are not shown (R8) |
| Model download with checksum | Partial | Qwen lands where the brain does not look (R6) |
| Packaged `Markus.exe` | Not ready to share | R4, R5, R6 |

## Documented in the README but not active

These exist only in `MarkusAssistant` (`main.py`), which is never started (R10):

- "remember ..." and "note ..."
- "listen carefully" dictation
- "bye markus" shutdown
- AI-generated startup greeting

Other claims that do not hold today:

| Claim | Reality |
| :--- | :--- |
| 100% offline, no cloud | Speech and search need the internet |
| Context shrinks under memory pressure | The new value is stored but never used |
| Loopback enforcement | `enforce_local_path` is never called |
| `user_preferences.json` is updated each turn | Nothing calls the save function |
| Whisper uses 450 MB of VRAM or less | Unmeasured; the code's own comment says about 1.5 GB |

## Requirements

- Windows 10 or 11, 64-bit.
- Python 3.12 or 3.14. The pinned packages do not resolve on 3.15.
- NVIDIA GPU with 4 GB for normal speed. Whisper has a CPU fallback.
- `models/llama-cpp/llama-server.exe`, which must be supplied by hand.
- Internet for speech output, search and the first model download.
