"""Talks to the local language model."""

import json
import re
from typing import Generator

import httpx

import settings
from Core import llama_server
from Core.llama_server import EngineError
from features.persona import MOOD_RULE, MOODS, language_note, system_prompt


SPOKEN = (
    'root ::= "[" (' + " | ".join(f'"{mood}"' for mood in MOODS) + ') "] " [^\\[\\]<>*#`_]+'
)


class NoAnswer(EngineError):
    pass


class MarkusBrain:
    """Turns what the user said into an answer, word by word."""

    def __init__(self):
        self._client = httpx.Client(timeout=httpx.Timeout(180, connect=5))
        self.turns = []  # what was said and answered, oldest first
        self._closed = False

    def answer(self, text: str, context: str = "", on_mood=lambda mood: None) -> Generator[str, None, None]:
        """Stream the answer. `context` is background the model may use."""
        pieces = self._stream([
            {"role": "system", "content": f"{system_prompt(settings.load())}\n{MOOD_RULE}\n{context}".strip()},
            *(message for turn in self.turns for message in turn),
            {"role": "user", "content": f"{text}\n{language_note(text)}"},
        ], grammar=SPOKEN)
        said = []
        try:
            for piece in self._without_mood(pieces, on_mood):
                said.append(piece)
                yield piece
        finally:  # also when the user interrupts, so that "go on" makes sense
            if said:
                self.note(text, "".join(said))
        if not said:
            raise NoAnswer("The AI model gave no answer. Please try again.")

    def note(self, text: str, answer: str):
        """Keep a finished exchange for the questions that follow."""
        self.turns = [*self.turns[-5:],
                      ({"role": "user", "content": text}, {"role": "assistant", "content": answer})]

    @staticmethod
    def _without_mood(pieces, on_mood) -> Generator[str, None, None]:
        start = ""
        for piece in pieces:
            start += piece
            if not re.fullmatch(r"\s*(\[\w*(\]\s*)?)?", start):  # the mood is complete, or there is none
                break
        tag = re.match(r"\s*\[([a-z]+)\]\s*", start)
        if tag:
            start = start[tag.end():]
            if tag[1] in MOODS:
                on_mood(tag[1])
        if start:
            yield start
        yield from pieces

    def _stream(self, messages: list, **options) -> Generator[str, None, None]:
        """Ask the model. If the engine is gone, start it again and ask once more."""
        for last_try in (False, True):
            started = False
            try:
                for piece in self._ask(messages, options):
                    started = True
                    yield piece
                return
            except httpx.ReadTimeout:
                raise EngineError("The AI model took too long to answer. Please try again.") from None
            except (httpx.TransportError, RuntimeError):  # RuntimeError: close() came first
                if started or last_try or self._closed:  # never say the same words twice
                    raise EngineError("The AI engine stopped in the middle. Please try again.") from None
            except NoAnswer:  # the model's own process can end while the engine stays
                if last_try:
                    raise

    def _ask(self, messages: list, options: dict) -> Generator[str, None, None]:
        engine = llama_server.connect()
        if self._closed:
            llama_server.stop()
            raise EngineError("The assistant is closing.")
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
                raise NoAnswer("The AI model gave no answer. Please try again.")

    def close(self):
        """Free the memory used by the model."""
        self._closed = True
        self._client.close()
        llama_server.stop()


def _reason(body) -> str:
    try:
        return json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return "unknown error"
