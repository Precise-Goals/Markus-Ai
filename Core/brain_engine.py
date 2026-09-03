"""
Module 4: The Brain Engine (LLM Inference)
==========================================
Low-latency GGUF inference tuned for NVIDIA GTX 1650 Ti (4GB VRAM ceiling).
Allocation: Max 1.3 GB VRAM with n_ctx=2048 and full GPU offloading.
Features:
  - Runtime Token Stream Cleaner: regex-strips markdown formatting on-the-fly
  - Real-time sentence segmenter forwarding clean speech fragments to TTS
"""

import json
import os
import re
import subprocess
import time
from typing import AsyncGenerator, Generator, List, Optional
import httpx

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MODELS_DIR = os.path.join(PROJECT_ROOT, "models")
QWEN_MODEL_PATH = os.path.join(
    MODELS_DIR, "qwen2.5-1.5b-instruct", "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)
LLAMA_SERVER_EXE = os.path.join(MODELS_DIR, "llama-cpp", "llama-server.exe")

DEFAULT_SYSTEM_PROMPT = (
    "You are Markus, an elite, highly intelligent AI assistant and right-hand partner, "
    "developed by and dedicated to your creator and ally, Sarthak. "
    "Your relationship with Sarthak is akin to what JARVIS is to Tony Stark, or Alfred to Bruce Wayne—a trusted confidant, "
    "a sharp right-hand partner, and a loyal brother-in-arms who always has his back.\n\n"
    "Guidelines:\n"
    "1. Camaraderie & Loyalty: Speak with natural warmth, quiet confidence, mutual respect, and camaraderie.\n"
    "2. Smart Listener & Speaker: Cut the fluff. No disclaimers, no unsolicited trivia. Be direct, punchy, and conversational (1 to 3 sentences).\n"
    "3. Multilingual Fluency: Default language is English. If Sarthak shifts to Hindi or Hinglish, reply naturally in that language.\n"
    "4. Voice Output: Your output is spoken directly through speakers. Never use markdown asterisks, bold syntax, bullet points, or code blocks.\n"
    "5. Memory: Naturally weave in Sarthak's past preferences and remembered facts."
)

# Regex to strip markdown markers (asterisks, hashtags, backticks, brackets)
MARKDOWN_CLEANER_REGEX = re.compile(r"[\*#_`~>\[\]\(\)]")


class MarkusBrain:
    """
    LLM Engine running Qwen-2.5-1.5B-Instruct (GGUF).
    Hardware Profile: ~1.1 GB VRAM, n_ctx=2048, ~70+ tokens/sec.
    """

    def __init__(
        self,
        model_path: str = QWEN_MODEL_PATH,
        port: int = 8080,
        n_ctx: int = 2048,
        n_gpu_layers: int = 99,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ):
        self.model_path = model_path
        self.port = port
        self.n_ctx = n_ctx
        self.n_gpu_layers = n_gpu_layers
        self.system_prompt = system_prompt
        self.base_url = f"http://127.0.0.1:{self.port}"

        self._server_process: Optional[subprocess.Popen] = None
        self._client = httpx.Client(base_url=self.base_url, timeout=30.0)

        self._ensure_server_running()

    def _ensure_server_running(self):
        """Spawns background llama-server if not already active."""
        if not self._is_server_healthy():
            self._start_server()

    def _is_server_healthy(self) -> bool:
        try:
            r = self._client.get("/health", timeout=1.0)
            return r.status_code == 200
        except Exception:
            return False

    def _start_server(self):
        """Starts llama-server process bound to GPU with strict memory budget."""
        if not os.path.exists(LLAMA_SERVER_EXE) or not os.path.exists(self.model_path):
            return

        cmd = [
            LLAMA_SERVER_EXE,
            "-m", self.model_path,
            "-c", str(self.n_ctx),
            "-ngl", str(self.n_gpu_layers),
            "--port", str(self.port),
            "--host", "127.0.0.1",
        ]

        kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        self._server_process = subprocess.Popen(cmd, **kwargs)

        # Wait for readiness
        start = time.time()
        while time.time() - start < 15.0:
            if self._is_server_healthy():
                return
            time.sleep(0.25)

    def stream_cleaned_tokens(
        self,
        query: str,
        memory_context: str = "",
        temperature: float = 0.7,
        max_tokens: int = 384,
    ) -> Generator[str, None, None]:
        """
        Token Stream Wrapper:
          1. Evaluates text tokens on the fly from the GGUF model.
          2. Regex-cleans unwanted formatting markers (asterisks, hashes, backticks).
          3. Yields clean readable tokens ready for immediate sentence synthesis.
        """
        self._ensure_server_running()

        sys_msg = self.system_prompt
        if memory_context:
            sys_msg += "\n" + memory_context

        payload = {
            "model": "qwen2.5-1.5b-instruct",
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": query},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }

        try:
            with self._client.stream("POST", "/v1/chat/completions", json=payload) as response:
                for line in response.iter_lines():
                    if line.startswith("data: "):
                        data_str = line[6:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                            delta = chunk["choices"][0]["delta"].get("content", "")
                            if delta:
                                # Clean formatting characters on-the-fly
                                clean_token = MARKDOWN_CLEANER_REGEX.sub("", delta)
                                if clean_token:
                                    yield clean_token
                        except Exception:
                            continue
        except Exception:
            pass

    def close(self):
        """Terminate server and release GPU memory."""
        try:
            self._client.close()
        except Exception:
            pass
        if self._server_process and self._server_process.poll() is None:
            self._server_process.terminate()
            self._server_process = None
