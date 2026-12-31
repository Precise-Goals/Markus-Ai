# Risk register

Severity: **Critical** stops the product or exposes private data. **High**
breaks a main feature. **Medium** gives wrong or confusing results.

## Open

| ID | Severity | Problem | What to do |
| :--- | :--- | :--- | :--- |
| R1 | High | The development `.venv` on the author's computer points to a removed Python | Delete it and follow "Start" in the README with Python 3.12 |
| R5b | High | Builds from before 2027, such as an old `dist/Markus.exe`, contain the private `data/` folder | Never share them; delete them |
| R9b | Medium | Past commits of the public repository still hold a first name and one profile record | Rewrite the history only if that matters; it breaks existing copies |
| R17 | High | The standard model reads small text on a full screen badly: at most 3 of 8 questions right | Picture only the active window, give the model more image tokens, or use the text recognition of Windows |
| R18 | High | DuckDuckGo often refuses automatic searches. Markus says so and does not guess | Use an official search service; it needs an account and a key |
| R19 | Medium | "Erase" removes past conversations, but the number form of erased sentences can stay in ChromaDB's own queue | Delete `%LOCALAPPDATA%\Markus` to be sure |
| R20 | Medium | Settings and memories are not encrypted | Use Windows device encryption |

## Future risks

| ID | Risk | Trigger | Protection today |
| :--- | :--- | :--- | :--- |
| F1 | The online voice stops working | `edge-tts` uses an unofficial Microsoft service | Falls back to a Windows voice |
| F3 | Memory runs out | A larger model, or a game at the same time | `doctor` warns below 3 GB; the engine chooses how much goes to the graphics card |
| F5 | Text from the web or the screen steers the model | It is written to look like orders | It never reaches the tool choice or the stored memories |
| F7 | A package changes | New releases | Every version is pinned, for Python 3.12 |
| F8 | Mistakes stored as memory | Misheard speech | Facts are read back aloud and can be deleted |
| F9 | Licence terms | Selling Markus | PyQt6 is GPL or commercial, and Live2D has its own terms: review both first |
| F10 | A download moves or disappears | llama.cpp, Hugging Face or Live2D change an address | Fixed versions and checksums; a clear message; own GGUF files still work |
| F11 | More avatars are wanted | Live2D's licence forbids an app that loads any avatar | Four fixed avatars; ask Live2D before adding a loader |

## Closed

| ID | Was | Now |
| :--- | :--- | :--- |
| R2 | Part of the recorded sound was erased before recognition | The detector gets a copy |
| R3 | One recognition error left the microphone off | It listens again after every error |
| R4 | Printing crashed answers in the `.exe` | Safe printing; the package was run |
| R5 | Builds contained private data | Removed; `tests/check_package.py` refuses such a build |
| R6 | A fresh install could not find its model or engine | One list of downloads with one place each |
| R7 | Replies went to Microsoft unmentioned; silent offline | Stated in README and settings, `voice_engine offline`, automatic fallback |
| R8 | Errors were not shown | The window and the terminal show every error as a sentence |
| R9 | Personal files were tracked in git | Untracked and ignored (see R9b) |
| R10 | README commands did nothing | Rewritten; every documented terminal command was run |
| R11 | "Battery" in any question returned the system status | The model picks the tool |
| R12 | Follow-up questions had no context | Recent talk is sent within the token limit |
| R13 | Two downloads could write one file | One at a time, also across programs |
| R14 | The memory guard saw nothing | Replaced by the real graphics memory |
| R15 | No tests | 383 automatic tests |
| R16 | An old second pipeline | Removed |
| F2 | A failed search looked like an empty one | Said openly (see R18) |
| F4 | History grew forever and could not be deleted | It can be switched off and erased |
| F6 | Any program on port 8080 was trusted | Free port and a secret key at every start |
