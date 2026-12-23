"""Talks to the local language model."""

import json
from typing import Generator

import httpx

import settings
from Core import llama_server
from Core.llama_server import EngineError
from features.persona import language_note, system_prompt


class MarkusBrain:
    """Turns what the user said into an answer, word by word."""

    def __init__(self):
        self._client = httpx.Client(timeout=httpx.Timeout(180, connect=5))

    def answer(self, text: str, context: str = "") -> Generator[str, None, None]:
        """Stream the answer. `context` is background the model may use."""
        yield from self._stream([
            {"role": "system", "content": f"{system_prompt(settings.load())}\n{context}".strip()},
            {"role": "user", "content": f"{text}\n{language_note(text)}"},
        ])

    def _stream(self, messages: list, **options) -> Generator[str, None, None]:
        engine = llama_server.connect()
        body = {"model": llama_server.pick("chat"), "messages": messages, "stream": True,
                "temperature": 0.7, "max_tokens": 384,
                "chat_template_kwargs": {"enable_thinking": False}, **options}
        with self._client.stream("POST", f"{engine.url}/v1/chat/completions",
                                 headers=engine.headers(), json=body) as reply:
            if reply.status_code != 200:
                raise EngineError(f"The AI model reported a problem: {_reason(reply.read())}")
            empty = True
            for line in reply.iter_lines():
                if line.startswith("data: ") and line != "data: [DONE]":
                    chunk = json.loads(line[6:])
                    if "error" in chunk:
                        raise EngineError(f"The AI model reported a problem: {_reason(line[6:])}")
                    piece = chunk["choices"][0]["delta"].get("content")
                    if piece:
                        empty = False
                        yield piece
            if empty:
                raise EngineError("The AI model gave no answer. Please try again.")

    def close(self):
        """Free the memory used by the model."""
        self._client.close()
        llama_server.stop()


def _reason(body) -> str:
    try:
        return json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return "unknown error"
