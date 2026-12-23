# Roadmap and scope

Order matters: each phase makes the next one safe to build. Finish a phase when
its exit check passes. IDs refer to [risks.md](risks.md).

## Phase 1: Make it reliable

Work: R1, R2, R3, R4, R8, with a small test for R2, R3 and R4 (R15).

**Exit check:** Markus starts on a clean environment, survives a forced
transcription error, and shows a message when a model or microphone is missing.

## Phase 2: Make it safe to share

Work: R5, R6, R7, R9, F6, F7.

**Exit check:** on a second PC with no project files, a new build starts,
answers one question and speaks. The build contains no personal data, and the
README's privacy statement matches what is sent online.

## Phase 3: Make it do what it promises

Work: R10, R11, R12, R13, R14, then R16.

**Exit check:** every command in the README passes a test, and only one pipeline
remains.

## Phase 4: Grow

Candidates, not commitments. Choose using the [metrics](metrics.md).

| Idea | Value | Needs first |
| :--- | :--- | :--- |
| Local neural voice | Real offline use | VRAM and latency measurements |
| Interrupt Markus while it speaks | More natural talk | Echo handling; the mic is muted during speech today |
| Typed input | Works in quiet or noisy places | R8 |
| View, search and delete memories | Privacy and trust | R10, F4 |
| Wake word | Hands-free use | False-activation target |
| Open apps, timers, reminders | Useful daily actions | F5 and a confirmation step |
| Name taken from the profile everywhere | Usable by others | The prompts still say "Sarthak" |

## Out of scope for now

- Multiple users, accounts or a hosted service.
- Linux and macOS: launch scripts exist, but the brain needs a Windows `.exe`.
- Larger language models: 4 GB is shared by Whisper, Qwen and the desktop.
- Training or fine-tuning models.
