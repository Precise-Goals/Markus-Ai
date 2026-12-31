<div align="center">

# Markus

**A Windows voice companion with a living anime face. The AI runs on your own computer.**

<img src="docs/images/talking.gif" width="300" alt="Haru, one of the avatars, talking as pixel art">

</div>

Talk to Markus or type. It answers with a voice and a face that moves with the words, opens your apps, looks at your
screen when you ask, and remembers what you tell it. Use the window (`Markus.exe`) or the terminal (`markus-ai`): both
share the same settings and the same memory.

## Start

**From a finished build:** open `Markus.exe`. It offers to download what is missing. Closing it is safe: the next
start continues the download.

**From the source code**, with [Python 3.12](https://www.python.org/downloads/):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\install.bat          # makes markus-ai work in every terminal
markus-ai setup        # downloads what is missing; add --vision for looking at the screen
markus-ai              # opens the window
```

| Download | Size | For |
| :--- | ---: | :--- |
| llama.cpp | 35 MB | running the AI model |
| Gemma 4 E2B | 2.8 GB | talking and choosing tools |
| Whisper large-v3-turbo | 1.6 GB | understanding speech |
| Eyes for Gemma (optional) | 0.6 GB | looking at the screen |
| One avatar | 1 to 5 MB | the face |

You need Windows 10 or 11 (64-bit) and at least 3 GB of free memory. A graphics card with 4 GB makes it faster.
If something does not work, `markus-ai doctor` checks every part and says what to do.

## Faces

<div align="center">
<img src="docs/images/avatars.gif" alt="The four avatars Haru, Mao, Ren and Wanko talking">
</div>

The faces are real Live2D models, drawn live. The mouth follows the sound, the eyes blink and look around, and the
expression follows the mood of the answer.

<div align="center">
<img src="docs/images/moods.gif" alt="Haru looking neutral, happy, sad, surprised, angry and shy">
</div>

Haru and Mao have all six expressions. Ren has four and Wanko has none. The window can show three things: the
**avatar**, the avatar in **ASCII**, or a plain **ring** that moves with the sound.

## ASCII mode

<div align="center">
<img src="docs/images/ascii.gif" width="476" alt="Mao talking, drawn with colored characters">
</div>

The same living face, drawn only with characters, and simple text below it. `markus-ai chat` shows it in the terminal.
In the window choose Settings, Look, or type:

```powershell
markus-ai settings mode ascii
markus-ai settings ascii_color mono     # full, mono or none
```

## What you can say

English, Hindi and Hinglish work. There are no fixed commands: the model chooses the right tool.

| Say something like | What happens |
| :--- | :--- |
| "Open Spotify", "Calculator kholo" | Opens an installed app. If two apps fit, it asks which one |
| "How full is my battery?" | Reads battery, processor, memory and disk |
| "What does this error say?" | Takes one picture of the screen you are using and answers |
| "Remember that I like green tea" | Keeps the fact until you delete it |
| "What's the weather in Pune?" | Searches the web, when the search service allows it |
| "Bye" | Says goodbye and closes |

After about nine seconds of silence Markus sleeps. Press any key to wake it.

## Make it yours

Everything is in the window's Settings and in `markus-ai settings`. A change in one place appears in the other.

```powershell
markus-ai settings                      # shows everything
markus-ai settings ai_name Luna
markus-ai settings gender female        # female, male or neutral: chooses the face, the voice and the wording
markus-ai settings persona witty        # partner, cheerful, calm, professional or witty
markus-ai settings persona_notes "Call me captain"
```

| Setting | What it changes |
| :--- | :--- |
| `username`, `ai_name` | Your name and the assistant's name |
| `gender`, `avatar`, `voice` | Who you talk to. `auto` lets avatar and voice follow the gender |
| `persona`, `persona_notes` | How it behaves, with your own wishes |
| `voice_engine` | `online` sounds natural; `offline` uses a Windows voice and sends nothing |
| `memory`, `facts` | Whether past talks are kept, and what it always knows about you |
| `mode`, `ascii_color`, `theme`, `motion` | The look. `motion reduced` keeps the face calm |
| `chat_model`, `vision_model`, `model_files`, `models_dir`, `context` | The AI models |
| `custom_apps`, `blocked_apps` | The apps it may open |

## Memory

```powershell
markus-ai memory                        # what it knows about you
markus-ai memory add "I am allergic to peanuts"
markus-ai memory forget 1
markus-ai memory off                    # stop keeping past conversations
markus-ai memory erase                  # delete the past conversations
```

Results from the web and pictures of the screen are never stored as memories.

## Apps

Markus opens only apps that Windows lists and files that you add. It never runs commands and never passes anything to
an app.

```powershell
markus-ai apps                          # every app it can open
markus-ai apps open calculator
markus-ai apps add mygame "D:\Games\mygame.exe"
markus-ai apps block mygame
```

In the window, Settings, Apps has the same list with a search field and a button to browse for a file.

## Your own AI models

Any GGUF model that llama.cpp can run works. A model can look at the screen if its `mmproj` file lies beside it.

```powershell
markus-ai models                        # the models on this computer
markus-ai models add "D:\Models\my-model.gguf"
markus-ai models use my-model
markus-ai models use my-model --vision
```

Small models such as Qwen 2.5 1.5B answer quickly but choose the wrong tool more often than Gemma 4 E2B.

## Every terminal command

| Command | Does |
| :--- | :--- |
| `markus-ai` | Opens the window |
| `markus-ai chat` | Type with your companion, face to face. `--plain` hides the face |
| `markus-ai talk` | Speak with your companion |
| `markus-ai settings`, `memory`, `models`, `apps` | See above |
| `markus-ai setup` | Downloads what is missing |
| `markus-ai doctor` | Checks that everything works |

## What leaves your computer

Listening, thinking, looking at the screen and remembering happen on your computer. These things use the internet:

- **The online voice:** every spoken sentence goes to Microsoft. `markus-ai settings voice_engine offline` stops that.
- **A web search:** the words of the search go to DuckDuckGo.
- **Setup:** files come from GitHub and Hugging Face.

Settings, memories, models and avatars are in `%LOCALAPPDATA%\Markus`, not encrypted. Set `MARKUS_DATA` to use another
folder. From the source code, an existing `models` folder beside the program is used too.

## Limits

- Markus reads large text on the screen well enough, but small text on a full screen often wrongly. In a test with a
  busy screen it answered at most 3 of 8 questions correctly. Do not trust it with numbers.
- DuckDuckGo often refuses automatic searches. Markus then says so instead of guessing.
- The first answer after a start can take some seconds longer, and small local models make mistakes.
- Markus does not listen while it speaks. There is no wake word.
- Windows only.

## For developers

| Part | Files |
| :--- | :--- |
| The conversation | `markus_core.py` |
| Window and terminal | `app.py`, `ui/`, `cli.py`, `features/terminal_face.py` |
| Model, tools, memory, downloads | `Core/` |
| Hearing and voice | `speech/` |
| Avatar, ASCII, apps, screen, persona | `features/` |
| Shared settings | `settings.py` |

```powershell
python -m unittest discover tests       # the tests
pyinstaller --noconfirm markus.spec     # builds dist\Markus with both programs
python tests\check_package.py           # checks the build for private files and starts it
python docs\make_animations.py          # films the pictures on this page
```

Share the whole `dist\Markus` folder. Capabilities, risks, measurements and plans are in [docs](docs/README.md), and
the theory behind it is in [basics](basics/).

## Licences

Markus is under the [Sarthak Proprietary & Source-Available License](LICENSE). Copyright (c) 2026 Sarthak.

This content uses sample data owned and copyrighted by Live2D Inc. The sample data are utilized in accordance with
terms and conditions set by Live2D Inc. This content itself is created at the author's sole discretion.

The avatars are never part of Markus: your computer downloads them from Live2D after you accept
[their terms](https://www.live2d.com/eula/live2d-sample-model-terms_en.html). Drawing uses
[live2d-py](https://github.com/Arkueid/live2d-py) and the Live2D Cubism Core, which has
[its own licence](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html). Talking uses
[llama.cpp](https://github.com/ggml-org/llama.cpp) and
[Gemma 4 E2B](https://huggingface.co/ggml-org/gemma-4-E2B-it-GGUF).
