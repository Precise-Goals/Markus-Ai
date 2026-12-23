# Improvement metrics

Targets are proposals. Baselines marked "Unmeasured" need a first reading before
anyone claims an improvement.

## Measured baseline

Taken 2026-12-24 on a GTX 1650 (4096 MiB), driver 621.47: Qwen 2.5 1.5B Q4_K_M,
`llama-server`, 2048-token context, all layers on the GPU, Whisper not loaded.
Five short prompts, up to 128 tokens each, prompt cache off.

| Metric | Result |
| :--- | :--- |
| Model server ready | 6.3 s (one run) |
| Time to first token | median 237 ms, range 234-311 ms |
| Generation speed | median 91.3 tokens/s, range 74.7-92.6 |
| Added GPU memory | 1055 MiB (352 before, 1407 after) |

This is the language model alone. It is not the delay a user feels.

## Scorecard

| Area | Metric | Baseline | Target |
| :--- | :--- | :--- | :--- |
| Speed | First token, median | 237 ms | 300 ms or less |
| Speed | End of speech to first sound, median | Unmeasured; includes a fixed 700 ms pause | 2.5 s or less |
| Accuracy | Word error rate, English | Unmeasured | 10% or less |
| Accuracy | Word error rate, Hindi and Hinglish | Unmeasured | 20% or less |
| Accuracy | Routing on a fixed list of 50 phrases | Unmeasured; known failures in R11 | 98% or more |
| Reliability | Recovers from a forced transcription error | No | Yes |
| Reliability | One-hour session without a restart | Unmeasured | 10 of 10 |
| Resources | Peak total GPU memory, all models loaded | Unmeasured | 3.5 GB or less |
| Resources | Model files on disk | 6.3 GB | about 4.2 GB |
| Privacy | Personal files in a build | 12 files under `data/` | 0 |
| Privacy | Spoken replies sent online | All | 0 in offline mode |
| Quality | README commands that work | 3 of 7 | 7 of 7 |
| Quality | Critical defects open | 5 | 0 |
| Quality | Automated tests | 0 | One per fixed defect |
| Install | Clean install works on a second PC | Not tried; expected to fail (R6) | Yes |

Notes:

- The disk target removes the second Qwen copy (1.07 GB) and the unused
  IndicConformer files (1.13 GB).
- The 12 bundled files include the README copy and vector index files.
- The three README commands counted as working are search, system status and battery.

## How to measure

- **First token and speed:** start `llama-server` with the settings above, send
  the same five prompts with `stream: true`, and record the median. Close other
  GPU programs first.
- **End-to-end delay:** log the time when speech ends and when the first audio
  chunk is written. Use 20 turns; report the median and the slowest.
- **Word error rate:** record 30 sentences per language with known text, then
  `(wrong + missing + extra words) / words in the known text`. Reuse the same
  recordings before and after R2 to show its effect.
- **GPU memory:** run `nvidia-smi --query-gpu=memory.used --format=csv -l 1`
  during a 10-turn conversation and take the highest value.
- **Build privacy:** list the build with `pyi-archive_viewer dist/Markus.exe`
  and look for `data`, `.env` and profile files.

## Results log

Add one row per change. Compare only runs on the same hardware.

| Date | Commit | Change | Metric | Before | After |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 2026-12-24 | `d31995c` | First baseline | See above | - | - |
