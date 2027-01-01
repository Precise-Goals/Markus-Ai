"""
System Terminal & Output Utilities for Markus
=============================================
Provides safe UTF-8 terminal printing for consoles.
"""

import sys


def safe_print(text: str, end: str = "\n", flush: bool = True):
    """
    Safely print UTF-8 strings (including Hindi, Devanagari, emojis)
    on Windows consoles without triggering charmap cp1252 encoding errors.
    """
    try:
        sys.stdout.buffer.write(f"{text}{end}".encode("utf-8"))
        sys.stdout.buffer.flush()
    except Exception:
        try:
            print(text, end=end, flush=True)
        except Exception:
            # Fallback for unencodable characters
            clean_ascii = text.encode("ascii", errors="replace").decode("ascii")
            print(clean_ascii, end=end, flush=True)
