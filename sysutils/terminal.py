"""
System Terminal & Output Utilities for Markus
=============================================
Provides safe UTF-8 terminal printing and console banner display.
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


def print_banner():
    """Display the Markus assistant startup banner."""
    print("=" * 60)
    print("          MARKUS CONVERSATIONAL AI PIPELINE           ")
    print("=" * 60)
    print(" [1] Voice (TTS) : Expressive Multilingual Neural Voice")
    print(" [2] Brain (LLM) : Qwen-2.5-1.5B-Instruct GGUF (llama.cpp)")
    print(" [3] Memory (RAG): Persistent Local Text Knowledge Base")
    print(" [4] Ear (STT)   : OpenAI Whisper large-v3-turbo (CUDA)")
    print("=" * 60)
    print("All systems initialized. Voice pipeline online.\n")
