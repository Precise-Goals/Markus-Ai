# Markus documentation

Status as of 2026-12-24, based on commit `d31995c`.

| Document | Answers |
| :--- | :--- |
| [capabilities.md](capabilities.md) | What works today, what is partial, what does not work |
| [risks.md](risks.md) | Known defects and future risks, ranked, with fixes |
| [roadmap.md](roadmap.md) | What to do next, in order, and what is out of scope |
| [metrics.md](metrics.md) | Measured baselines, targets and how to measure |

Theory and background live in [`../basics/`](../basics/).

## How sure is each statement

- **Tested**: reproduced by running the code, or measured.
- **Read**: found by reading the code or files, not reproduced.
- **Unmeasured**: no reliable number exists yet.

The full app, a real microphone and the packaged `.exe` were not run for this
review. Where these pages and the main README disagree, these pages are newer.

## Keeping this current

When a risk is fixed, move its row to "Closed" in `risks.md` with the commit,
update its row in `capabilities.md`, and record the new number in `metrics.md`.
