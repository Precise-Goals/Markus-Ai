"""
Module 3: The Memory Vault (RAG & Personalization)
=================================================
Implements a local dual-bank vector database using ChromaDB:
  - Bank 1 (Static Memory): Local documents & domain knowledge (CPU-bound all-MiniLM-L6-v2 embeddings).
  - Bank 2 (Dynamic Continuous Memory): Interaction log tracker & preference matrix.
At the end of every exchange, a background thread writes an append-only log entry
to data/interaction_log.jsonl and updates the preference matrix.
"""

import json
import os
import sqlite3
import struct
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
import chromadb
from chromadb.config import Settings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

import settings
from config import PROJECT_ROOT, DATA_DIR
from sysutils.terminal import safe_print

CHROMA_DIR = os.path.join(DATA_DIR, "chroma_db")
INTERACTION_LOG = os.path.join(DATA_DIR, "interaction_log.jsonl")
PREFERENCES_FILE = os.path.join(DATA_DIR, "user_preferences.json")



class MarkusMemory:
    """
    Dual-Bank Local Vector Store and Continuous Profile Learning Engine.
    All embedding computations execute strictly on CPU to preserve GTX 1650 Ti VRAM.
    """

    def __init__(self, persist_dir: str = CHROMA_DIR, embedding=None):
        embedding = embedding or DefaultEmbeddingFunction()
        self.persist_dir = persist_dir
        os.makedirs(DATA_DIR, exist_ok=True)

        # Initialize local persistent ChromaDB client (loopback isolated)
        self.client = chromadb.PersistentClient(
            path=self.persist_dir,
            settings=Settings(anonymized_telemetry=False, is_persistent=True),
        )

        # Bank 1: Static Knowledge Collection (Docs, Specs, Technical Reference)
        self.static_bank = self.client.get_or_create_collection(
            name="markus_static_knowledge",
            embedding_function=embedding,
            metadata={"description": "Static parsed reference index"},
        )

        # Bank 2: Dynamic Context & Conversation History Collection
        self.dynamic_bank = self.client.get_or_create_collection(
            name="markus_dynamic_memory",
            embedding_function=embedding,
            metadata={"description": "Long-term episodic user memory"},
        )

        self.user_profile = self._load_profile()
        self._log_lock = threading.Lock()

        # Seed Self-Awareness from README.md & System Specification
        self.seed_self_awareness()

    def seed_self_awareness(self, readme_path: Optional[str] = None):
        """
        Indexes README.md and system architecture into the Static Knowledge Bank,
        making Markus fully self-aware of his identity, creator Sarthak, 4GB VRAM limits, and modules.
        """
        import re
        import shutil

        path = readme_path or os.path.join(PROJECT_ROOT, "README.md")
        if not os.path.exists(path):
            return

        # Ensure a copy exists in data/ dataset directory
        dataset_copy = os.path.join(DATA_DIR, "dataset_readme.md")
        try:
            shutil.copyfile(path, dataset_copy)
        except Exception:
            pass

        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()

            # Split by markdown headers
            sections = re.split(r"\n(?=##\s+)", content)
            for i, section in enumerate(sections):
                sec_text = section.strip()
                if not sec_text or len(sec_text) < 30:
                    continue
                header_match = re.match(r"^#+\s+(.+)", sec_text)
                title = header_match.group(1).strip() if header_match else f"section_{i}"
                doc_id = f"self_aware_{i}_{re.sub(r'\W+', '_', title.lower())[:30]}"
                self.static_bank.upsert(
                    ids=[doc_id],
                    documents=[sec_text],
                    metadatas=[{"source": "README.md", "topic": title}],
                )
        except Exception:
            pass

    def _load_profile(self) -> Dict[str, Any]:
        """Load user preferences matrix."""
        if os.path.exists(PREFERENCES_FILE):
            try:
                with open(PREFERENCES_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "creator": "Sarthak",
            "preferred_tone": "sharp, loyal, conversational",
            "hardware": "NVIDIA GTX 1650 Ti (4GB VRAM ceiling)",
            "languages": ["English", "Hindi", "Hinglish"],
            "learned_preferences": {},
        }

    def _save_profile(self):
        """Save user preferences matrix to disk."""
        try:
            with open(PREFERENCES_FILE, "w", encoding="utf-8") as f:
                json.dump(self.user_profile, f, indent=2)
        except Exception:
            pass

    def index_static_document(self, doc_id: str, content: str, metadata: Optional[Dict[str, Any]] = None):
        """Add or update an entry in the static knowledge bank."""
        self.static_bank.upsert(
            ids=[doc_id],
            documents=[content],
            metadatas=[metadata or {"source": "manual_entry"}],
        )

    def retrieve_context(self, query: str, top_k: int = 3) -> str:
        """
        Dual-bank search: retrieves relevant records from both static knowledge
        and dynamic personal memory to inject into LLM reasoning context.
        """
        if not settings.load()["memory"]:
            return ""
        results_text = []

        try:
            # Query Dynamic Bank
            dyn_res = self.dynamic_bank.query(query_texts=[query], n_results=top_k)
            if dyn_res and dyn_res.get("documents"):
                for doc_list in dyn_res["documents"]:
                    for d in doc_list:
                        if d:
                            results_text.append(f"[Personal Memory]: {d}")
        except Exception:
            pass

        try:
            # Query Static Bank
            stat_res = self.static_bank.query(query_texts=[query], n_results=top_k)
            if stat_res and stat_res.get("documents"):
                for doc_list in stat_res["documents"]:
                    for d in doc_list:
                        if d:
                            results_text.append(f"[Reference Data]: {d}")
        except Exception:
            pass

        if not results_text:
            return ""

        return "\n".join(["\n[Retrieved Memory Context]:"] + results_text + ["[End Retrieved Context]\n"])

    def record_interaction_async(self, user_query: str, assistant_response: str):
        """
        Spawns non-blocking background worker to write transaction log
        and update user preferences matrix.
        """
        if not settings.load()["memory"]:
            return
        worker = threading.Thread(
            target=self._log_transaction_worker,
            args=(user_query, assistant_response),
            daemon=True,
        )
        worker.start()

    def _log_transaction_worker(self, query: str, response: str):
        """Background worker appending interaction summary and updating ChromaDB."""
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = {
            "timestamp": timestamp,
            "query": query,
            "response": response[:160],
        }

        doc_id = f"tx_{int(time.time() * 1000)}"
        summary = f"User inquired: '{query}'. Markus answered: '{response[:120]}'"
        with self._log_lock:  # both at once, so that erase() cannot come in between
            try:
                with open(INTERACTION_LOG, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry) + "\n")
                self.dynamic_bank.upsert(ids=[doc_id], documents=[summary], metadatas=[{"timestamp": timestamp}])
            except Exception as e:
                safe_print(f"[This exchange could not be remembered: {e}]")

    def count(self) -> int:
        """How many past exchanges are stored."""
        return self.dynamic_bank.count()

    def recent(self, limit: int = 10) -> List[str]:
        """The latest stored exchanges, newest first."""
        found = self.dynamic_bank.get(include=["documents", "metadatas"])
        newest = sorted(zip(found["ids"], found["documents"], found["metadatas"]), reverse=True)[:limit]
        return [f"{meta['timestamp']}  {text}" for _, text, meta in newest]

    def erase(self):
        """Delete every past exchange, including the traces a normal delete leaves on disk."""
        with self._log_lock:
            ids = self.dynamic_bank.get(include=[])["ids"]
            if ids:
                self.dynamic_bank.delete(ids=ids)
            # An empty file stays, so the log of an older version is not copied back in.
            open(INTERACTION_LOG, "w").close()
            db = sqlite3.connect(
                os.path.join(self.persist_dir, "chroma.sqlite3"), timeout=10, isolation_level=None
            )
            try:
                db.execute("UPDATE embeddings_queue SET metadata = NULL WHERE id LIKE 'tx_%'")
                db.execute("INSERT INTO embedding_fulltext_search(embedding_fulltext_search) VALUES ('optimize')")
                db.execute("VACUUM")
            finally:
                db.close()
            self._blank_unused_index_space()

    def _blank_unused_index_space(self):
        """Chroma writes index files with whatever was in memory, sometimes text from past exchanges."""
        for bank in (self.static_bank, self.dynamic_bank):
            if bank.count():
                bank.get(limit=1, include=["embeddings"])  # opens the index, so no new file is made later
        for header in Path(self.persist_dir).glob("*/header.bin"):
            used, size = struct.unpack("<2Q", header.read_bytes()[20:36])
            for name, width in (("data_level0.bin", size), ("length.bin", 4)):
                with open(header.with_name(name), "r+b") as file:
                    end = file.seek(0, os.SEEK_END)
                    file.seek(used * width)
                    file.write(bytes(max(0, end - used * width)))
