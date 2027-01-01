# Metrics

Targets are proposals. Compare only runs on the same hardware: here a GTX 1650 (4096 MiB).

## Measured now

| Metric | Result | How |
| :--- | :--- | :--- |
| Right tool, English, Hindi and Hinglish | 93 of 96 phrases, 0.17 s each (median) | `python -m tests.measure_tools` |
| Right answer language, English and Hindi | 32 of 32 (25 before) | Real model |
| Reading a busy 1920x1080 screen | 1 of 8 right at 1024 px, 3 of 8 at 1536 px | A made-up screen, 10 to 16 s per answer |
| First tool choice after a start, then later ones | 9.5 s, then 0.6 s | The model now warms up during the greeting |
| Greeting on screen after starting `markus-ai chat` | 6.9 s | Package, Qwen 2.5 1.5B, one run |
| Recognizing one short sentence | 1.8 s | Computer voice, three of three sentences right |
| Private files in a build | 0 (12 before) | `python tests/check_package.py` |
| Package on disk | 2.4 GB | 2.0 GB of it is NVIDIA's CUDA for speech recognition |
| Automatic tests | 383 (0 before) | `python -m unittest discover tests` |
| Standard downloads | 4.4 GB, plus 0.6 GB for looking at the screen | |

## First version

Taken 2026-12-24 with Qwen 2.5 1.5B Q4_K_M, 2048-token context, everything on the graphics card, Whisper not loaded:
engine ready after 6.3 s, first token after 237 ms (median), 91.3 tokens/s (median), 1055 MiB of graphics memory.

## Still to measure

| Metric | Target | How |
| :--- | :--- | :--- |
| End of speech to first sound | 2.5 s or less | 20 turns with a real microphone; report the median and the slowest |
| Word error rate | English 10%, Hindi and Hinglish 20% or less | 30 recorded sentences per language with known text |
| Peak graphics memory | 3.5 GB or less | `nvidia-smi --query-gpu=memory.used --format=csv -l 1` during 10 turns |
| One hour without a restart | 10 of 10 | Real use |
| Installation on a second computer | Works | Copy `dist\Markus`, start, answer one question |
