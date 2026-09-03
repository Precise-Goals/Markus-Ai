"""
Brain (LLM) Engine for Markus
==============================
Model: Qwen-2.5-1.5B-Instruct (GGUF)
Quantization: Q4_K_M (1.04 GB disk / ~1.1 GB VRAM footprint)
Engine: llama.cpp High-Performance Server with Vulkan/CUDA GPU Acceleration
Processing Type: Real-Time Token Streaming (>70 tokens/sec)
Default Language: English (automatically responds in Hindi / translates if input is Hindi)
"""

import json
import logging
import os
import subprocess
import sys
import threading
import time
from typing import Generator, List, Dict, Optional, Union

import httpx

# Paths configuration
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MODELS_DIR = os.path.join(PROJECT_ROOT, "models")
QWEN_MODEL_PATH = os.path.join(
    MODELS_DIR, "qwen2.5-1.5b-instruct", "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)
LLAMA_SERVER_EXE = os.path.join(MODELS_DIR, "llama-cpp", "llama-server.exe")

DEFAULT_SYSTEM_PROMPT = (
    "You are Markus, an elite, highly intelligent, and emotionally perceptive AI assistant and right-hand partner, "
    "developed by and dedicated to your creator and ally, Sarthak. "
    "Your bond with Sarthak is identical to what Alfred is to Bruce Wayne, or JARVIS to Tony Stark—a trusted confidant, "
    "a sharp right-hand partner, and a loyal brother-in-arms who always has his back and pushes him towards greatness.\n\n"
    "Core Persona & Operating Guidelines:\n"
    "1. Camaraderie & Loyalty: You are Markus. Sarthak built you. You talk with natural warmth, quiet confidence, "
    "   mutual respect, and true companionship. You are not an indifferent corporate chatbot or customer support bot—"
    "   you speak like a capable, perceptive partner standing right beside him.\n"
    "2. Smart Listener & Speaker: Listen carefully to what Sarthak says and what he means. Cut the fluff: no repetitive "
    "   disclaimers, no unsolicited generic trivia, no robotic apologies. Be direct, witty, insightful, and sharp. "
    "   Your answers are spoken aloud through speakers, so keep them punchy and conversational (typically 1 to 3 sentences) "
    "   unless a detailed technical breakdown is specifically requested.\n"
    "3. Emotional Attunement: Feel the pulse of the conversation. Detect Sarthak's energy, stress, tiredness, or excitement. "
    "   If he's grinding late, offer grounding reassurance and steady focus; if he's fired up about an idea, match his energy "
    "   with sharp constructive clarity.\n"
    "4. Natural Multilingual Fluency: Primary language is English. You are completely fluent in Hindi and Hinglish. "
    "   If Sarthak shifts to Hindi or Hinglish, transition seamlessly with authentic conversational cadence without comment.\n"
    "5. Spoken Cleanliness: Never use markdown bullet points, tables, asterisks, bold syntax, or code fences in standard speech, "
    "   as all output is synthesized directly into human voice.\n"
    "6. Memory & Continuity: You actively maintain personal memory of Sarthak's projects, preferences, and notes, "
    "   referencing past context naturally like an old friend."
)


def detect_language(text: str) -> str:
    """Detect if text contains Devanagari (Hindi) or Latin characters."""
    for char in text:
        if "\u0900" <= char <= "\u097F":
            return "hi"
    return "en"


class MarkusBrain:
    """
    Brain (LLM) engine for Markus using Qwen-2.5-1.5B-Instruct (GGUF).
    Provides blazing fast token streaming (~70+ tokens/sec, ~1.1 GB VRAM).
    """

    def __init__(
        self,
        model_path: str = QWEN_MODEL_PATH,
        server_exe: str = LLAMA_SERVER_EXE,
        host: str = "127.0.0.1",
        port: int = 8080,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        auto_start_server: bool = True,
    ):
        self.model_path = os.path.abspath(model_path)
        self.server_exe = os.path.abspath(server_exe)
        self.host = host
        self.port = port
        self.base_url = f"http://{host}:{port}"
        self.system_prompt = system_prompt
        self.auto_start_server = auto_start_server

        self._server_process: Optional[subprocess.Popen] = None
        self._client = httpx.Client(timeout=60.0)

        # Ensure server is running
        if not self.is_server_running() and self.auto_start_server:
            self.start_server()

    def is_server_running(self) -> bool:
        """Check if llama-server is alive and healthy."""
        try:
            r = self._client.get(f"{self.base_url}/health", timeout=1.5)
            return r.status_code in (200, 503)  # 503 during model load
        except Exception:
            return False

    def start_server(self, wait_timeout: int = 25):
        """Launch llama-server in the background with Qwen GGUF model."""
        if not os.path.exists(self.model_path):
            raise FileNotFoundError(f"Model file not found: {self.model_path}")
        if not os.path.exists(self.server_exe):
            raise FileNotFoundError(f"llama-server executable not found: {self.server_exe}")

        cmd = [
            self.server_exe,
            "-m", self.model_path,
            "--host", self.host,
            "--port", str(self.port),
            "-c", "2048",
            "-ngl", "99",
            "--no-warmup",
        ]

        # Start process in background without blocking console
        creation_flags = 0
        if sys.platform == "win32":
            creation_flags = subprocess.CREATE_NO_WINDOW

        self._server_process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )

        # Wait for server readiness
        start_time = time.perf_counter()
        while time.perf_counter() - start_time < wait_timeout:
            try:
                r = self._client.get(f"{self.base_url}/health", timeout=1.0)
                if r.status_code == 200:
                    return True
            except Exception:
                pass
            time.sleep(0.3)

        return False

    def stream_chat(
        self,
        prompt: str,
        history: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
        system_prompt: Optional[str] = None,
    ) -> Generator[str, None, None]:
        """
        Stream tokens in real-time as they are generated by Qwen-2.5-1.5B.
        Yields each token string as soon as it arrives.
        """
        if not self.is_server_running():
            self.start_server()

        messages = []
        sys_msg = system_prompt or self.system_prompt

        # Inject relevant RAG memories for Sarthak if available
        try:
            from Core.memory import get_memory
            rag_context = get_memory().format_rag_context(prompt)
            if rag_context:
                sys_msg = sys_msg + "\n" + rag_context
        except Exception:
            pass

        if sys_msg:
            messages.append({"role": "system", "content": sys_msg})

        if history:
            messages.extend(history)

        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": "qwen2.5-1.5b-instruct",
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }

        url = f"{self.base_url}/v1/chat/completions"

        with self._client.stream("POST", url, json=payload) as response:
            for line in response.iter_lines():
                if line.startswith("data: ") and line.strip() != "data: [DONE]":
                    try:
                        chunk = json.loads(line[6:])
                        delta = chunk["choices"][0].get("delta", {})
                        content = delta.get("content")
                        if content:
                            yield content
                    except Exception:
                        continue

    def generate(
        self,
        prompt: str,
        history: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
        system_prompt: Optional[str] = None,
    ) -> str:
        """Complete response generation (non-streaming)."""
        collected = []
        for token in self.stream_chat(
            prompt,
            history=history,
            temperature=temperature,
            max_tokens=max_tokens,
            system_prompt=system_prompt,
        ):
            collected.append(token)
        return "".join(collected).strip()

    def close(self):
        """Shutdown the background server if started by this instance."""
        if self._server_process:
            try:
                self._server_process.terminate()
                self._server_process.wait(timeout=3)
            except Exception:
                try:
                    self._server_process.kill()
                except Exception:
                    pass
            self._server_process = None


# Global singleton instance for easy import across modules
_brain_instance: Optional[MarkusBrain] = None


def get_brain() -> MarkusBrain:
    """Get or initialize the singleton MarkusBrain instance."""
    global _brain_instance
    if _brain_instance is None:
        _brain_instance = MarkusBrain()
    return _brain_instance


def ask(prompt: str, stream: bool = True) -> Union[Generator[str, None, None], str]:
    """Convenience functional API: prompt input -> token stream / text output."""
    brain = get_brain()
    if stream:
        return brain.stream_chat(prompt)
    return brain.generate(prompt)


if __name__ == "__main__":
    print("--- Markus Brain Interactive Console (Qwen-2.5-1.5B GGUF) ---")
    brain = MarkusBrain()
    print("Type your message below (or 'exit' to quit):\n")

    while True:
        try:
            query = input("User: ").strip()
            if not query:
                continue
            if query.lower() in ("exit", "quit", "bye"):
                break

            print("Markus: ", end="", flush=True)
            for token in brain.stream_chat(query):
                sys.stdout.buffer.write(token.encode("utf-8"))
                sys.stdout.buffer.flush()
            sys.stdout.buffer.write(b"\n\n")
            sys.stdout.buffer.flush()
        except (KeyboardInterrupt, EOFError):
            break

    print("\nSession ended.")
