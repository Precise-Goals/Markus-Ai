# Capabilities

Markus is a Windows voice companion for one person. Risk numbers refer to [risks.md](risks.md).

## How a request flows

```text
Microphone -> noise gate, Silero VAD, Whisper     speech/speech_to_text.py
Keyboard ----------------------------------.
                                            v
  MarkusCore.respond()                             markus_core.py
  -> the model picks one tool                      Core/tools.py
       |- open_app, system_status, remember        -> answered directly
       |- web_search, look_at_screen               -> the model answers from the result
       `- chat                                     -> memories, facts, recent talk -> the model answers
  -> mood, words and sound level as events         -> window (ui/) or terminal (features/terminal_face.py)
  -> voice, sentence by sentence                   speech/voice_layer.py
  -> only plain chat is stored                     Core/memory_vault.py
```

The window and the terminal share `%LOCALAPPDATA%\Markus` and one llama.cpp engine.

## What works and how it was checked

"Real" means run with the real part on a GTX 1650. "Test" means covered by automatic tests with a stand-in.

| Feature | Checked | Notes |
| :--- | :--- | :--- |
| Typing in the terminal, with face, greeting and goodbye | Real | From source and from the package |
| Local model through llama.cpp, own GGUF files | Real | Gemma 4 E2B and Qwen 2.5 1.5B |
| Downloads that continue after a stop, with checksums | Real and test | The engine and all four avatars were installed again on 2027-01-01 |
| Speech recognition in English and Hindi | Real | With computer voices, not with a microphone |
| Online voice with offline fallback | Real and test | |
| Live avatar with lips, moods, glances and blinking | Real | Wanko has no moods, Ren has four of six |
| ASCII mode in window and terminal | Real | |
| Settings, memory, apps and models in both programs | Test, commands real | A change in one appears in the other |
| Tool choice in English, Hindi and Hinglish | Real | See [metrics.md](metrics.md) |
| Opening apps by name, adding and blocking | Test | Starting a real app was not part of the checks |
| Looking at the screen | Real, weak | See R17 |
| Web search | Real, unreliable | See R18 |
| Package with `Markus.exe` and `markus-ai.exe` | Real | Starts with an empty data folder; no private files |

## Not checked

- A long conversation with a real microphone and real speakers.
- Another computer, another graphics card, or a computer without one.
- Unplugging the microphone or speakers during a talk; tests only simulate it.

## Not possible

- Speaking while Markus speaks, a wake word, timers and reminders.
- "Listen carefully" dictation from the first version. It never worked in the window and was removed.
- Linux and macOS.
