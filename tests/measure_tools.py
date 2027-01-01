"""Measure how often the installed chat model picks the right tool.

Run: python -m tests.measure_tools   (needs the engine and a chat model)
"""

import json
import statistics
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    from Core.brain_engine import MarkusBrain

    sys.stdout.reconfigure(encoding="utf-8")
    brain = MarkusBrain()
    try:
        brain.choose_tool("warm up")
        for group, phrases in json.loads(Path(__file__).with_name("tool_phrases.json").read_text("utf-8")).items():
            wrong, seconds = [], []
            for text, expected in phrases:
                start = time.perf_counter()
                name, argument = brain.choose_tool(text)
                seconds.append(time.perf_counter() - start)
                if name != expected:
                    wrong.append(f"  {text!r}: expected {expected}, got {name} {argument}")
            print(f"{group}: {len(phrases) - len(wrong)} of {len(phrases)} right, "
                  f"median {statistics.median(seconds):.2f} s")
            print("\n".join(wrong))
    finally:
        brain.close()
