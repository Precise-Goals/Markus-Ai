"""
Markus Memory & Local RAG System
================================
Maintains persistent textual memory in data/memory.txt.
Features:
  - Automatic note/memory extraction when user says 'remember', 'note down', etc.
  - Relevance-based retrieval (RAG) to inject knowledge into the LLM context.
  - Self-learning context accumulation for personal facts, preferences, and tasks.
"""

import datetime
import os
import re
from typing import List, Optional

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)
MEMORY_FILE = os.path.join(DATA_DIR, "memory.txt")

# Regex triggers for explicit memory storage
MEMORY_TRIGGERS = [
    r"^(?:markus[, ]*)?(?:please )?(?:remember|note down|note that|note|keep in mind that|save this[: ]*)(.*)$",
    r"^(?:markus[, ]*)?(?:make a note(?: of)?[: ]*)(.*)$",
]


class MarkusMemory:
    """Persistent text memory and retrieval engine for Markus."""

    def __init__(self, file_path: str = MEMORY_FILE):
        self.file_path = file_path
        if not os.path.exists(self.file_path):
            with open(self.file_path, "w", encoding="utf-8") as f:
                f.write("# Markus Memory & Knowledge Base\n")
                f.write(f"# Created for Sarthak on {datetime.date.today()}\n\n")

    def save_memory(self, content: str) -> str:
        """Appends a new fact or note to the text memory."""
        clean_content = content.strip().strip(".!?,")
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        entry = f"[{timestamp}] {clean_content}\n"

        with open(self.file_path, "a", encoding="utf-8") as f:
            f.write(entry)

        return clean_content

    def get_all_memories(self) -> List[str]:
        """Read all memory entries from the file."""
        if not os.path.exists(self.file_path):
            return []

        entries = []
        with open(self.file_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    entries.append(line)
        return entries

    def retrieve_relevant(self, query: str, top_k: int = 4) -> List[str]:
        """
        RAG Retrieval: finds memories relevant to the user's query.
        Uses keyword overlap and fuzzy token matching.
        """
        memories = self.get_all_memories()
        if not memories:
            return []

        query_lower = query.lower()

        # If user asks to recall all notes / what did I ask you to remember
        recall_triggers = ["what did i tell you", "what do you remember", "my notes", "what did i ask you to remember", "recall"]
        if any(trig in query_lower for trig in recall_triggers):
            return memories[-top_k:]

        query_words = set(re.findall(r"\w+", query_lower))
        stop_words = {"what", "when", "where", "how", "who", "did", "you", "remember", "tell", "me", "about", "the", "is", "a", "my"}
        query_keywords = query_words - stop_words

        if not query_keywords:
            query_keywords = query_words

        scored = []
        for mem in memories:
            mem_lower = mem.lower()
            mem_words = set(re.findall(r"\w+", mem_lower))
            overlap = len(query_keywords.intersection(mem_words))
            if overlap > 0:
                scored.append((overlap, mem))

        # Sort by overlap score descending
        scored.sort(key=lambda x: x[0], reverse=True)
        return [mem for _, mem in scored[:top_k]]

    def check_and_extract_memory_trigger(self, text: str) -> Optional[str]:
        """
        Checks if the input speech is an instruction to remember something.
        Returns the extracted content if found, else None.
        """
        clean = text.strip()
        for pattern in MEMORY_TRIGGERS:
            match = re.search(pattern, clean, re.IGNORECASE)
            if match:
                extracted = match.group(1).strip()
                if extracted:
                    return extracted
        return None

    def format_rag_context(self, query: str) -> str:
        """Formats retrieved memories into a system prompt context block."""
        relevant = self.retrieve_relevant(query)
        if not relevant:
            return ""

        context_lines = [
            "\n[Relevant Memories & Notes for Sarthak]:"
        ]
        for item in relevant:
            context_lines.append(f"- {item}")
        context_lines.append(
            "[Use the above remembered facts to answer Sarthak accurately if applicable.]\n"
        )
        return "\n".join(context_lines)


# Singleton memory instance
_memory_instance: Optional[MarkusMemory] = None


def get_memory() -> MarkusMemory:
    """Get or create singleton memory instance."""
    global _memory_instance
    if _memory_instance is None:
        _memory_instance = MarkusMemory()
    return _memory_instance
