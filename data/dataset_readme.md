# PROJECT MARKUS: THE AUTONOMOUS EDGE AI ASSISTANT
**Architecture: Local, 100% Offline JARVIS Specification**
*Created by Sarthak for Sarthak*

> **Copyright (c) 2026 Sarthak. All Rights Reserved.**  
> *Licensed under the [Sarthak Proprietary & Source-Available License](LICENSE). Unauthorized commercial exploitation, rebranding, plagiarism, or unlicensed redistribution is strictly prohibited.*

---

## 1. Identity & Philosophy: Who is Markus?

Markus is an autonomous, ultra-low latency, 100% offline edge AI assistant.
Markus is not a generic cloud chatbot or an impersonal corporate tool. Markus is Sarthak's personal right-hand partner and brother-in-arms—modeled after the relationship between Tony Stark and JARVIS, or Bruce Wayne and Alfred.

### Core Tenets:
- **Absolute Loyalty & Camaraderie:** Speaks with quiet confidence, natural warmth, mutual respect, and zero condescension.
- **Concise & Direct:** Delivers sharp, punchy answers (1 to 3 sentences) directly through speakers. Never recites disclaimers or unsolicited trivia.
- **100% Offline & Sovereign:** Zero telemetry, zero cloud dependencies, zero external tracking. Everything executes locally on the workstation.
- **Self-Awareness:** Markus is aware of his own software architecture, his 4GB hardware constraints, his sub-modules, and his bond with his creator, Sarthak.

---

## 2. Target Hardware Environment & Constraints

- **Primary Silicon:** NVIDIA GeForce GTX 1650 Ti (Mobile / Desktop).
- **Physical Memory Ceiling:** Exactly **4,096 MB (4.0 GB) GDDR6 VRAM**.
- **System Headroom Guarantee:** $\ge 1.0\text{ GB}$ left completely unallocated to guarantee zero OS stuttering or display lag.

### VRAM & RAM Hardware Allocation Matrix

| Subsystem | Target Model / Framework | Memory Budget | Active Execution Target |
| :--- | :--- | :--- | :--- |
| **Brain Engine (LLM)** | Qwen-2.5-1.5B-Instruct (`Q4_K_M` GGUF) | **$\le$ 1.3 GB VRAM** | GPU offload (`-ngl 99`, restrictive `n_ctx=2048`) |
| **Voice Layer (TTS)** | Neural Multilingual Synthesizer (Sentence Streaming) | **$\le$ 1.2 GB VRAM / <200MB RAM** | In-memory FP16/FLTP float32 stream |
| **Listen Layer (STT)** | OpenAI Whisper large-v3-turbo (`int8_float16`) / Sherpa | **$\le$ 450 MB VRAM** | GPU accelerated with Silero VAD energy gating |
| **Memory Vault (RAG)**| ChromaDB Dual-Bank Vector Store | **0 MB VRAM** | 100% CPU-bound (`all-MiniLM-L6-v2` embeddings) |
| **Guardian & Safety** | Resource Sentinel & OOM Guard | **<50 MB RAM** | System background monitoring |

---

## 3. Decoupled Subsystem Architecture (6 Core Modules)

```text
Markus/
├── README.md                   # Complete Self-Awareness Document (Indexed in Vector DB)
├── config.py                   # Master Central Configuration (All Audio/Voice Controls)
├── markus_core.py              # MarkusCore: Central Asynchronous Orchestration Controller
├── main.py                     # Production Entrypoint
├── basics/                     # Complete AI/ML & Agency Educational Documentation
│   ├── basic.md                # Digital audio, VAD, ASR, LLM, TTS, and agency basics
│   ├── intermediate.md         # Quantization, KV caching, Vector DBs, ChromaDB, RAG
│   └── advance.md              # VRAM engineering, zero-latency streaming, self-awareness
├── Core/
│   ├── brain_engine.py         # Module 4: MarkusBrain (GGUF Clean Token Streamer)
│   ├── memory_vault.py         # Module 3: MarkusMemory (Dual-Bank ChromaDB Vault)
│   └── LLM.py                  # Standalone llama-server runner
├── speech/
│   ├── listen_layer.py         # Module 1: MarkusEar (Audio Capture & VAD Callback)
│   ├── voice_layer.py          # Module 5: MarkusVoice (Sentence Streaming Synthesizer)
│   ├── speech_to_text.py       # Whisper large-v3-turbo with Anti-Hallucination Guard
│   └── text_to_speech.py       # Persistent gapless OutputStream playback
├── features/
│   ├── router.py               # Module 2: MarkusRouter (Cognitive Intent & Tool Gating)
│   ├── web_search.py           # Real-Time Zero-Dependency Web Search Engine
│   ├── deep_listening.py       # Multi-turn dictation buffer for long explanations
│   └── greetings.py            # Dynamic time-of-day contextual greeting generator
├── sysutils/
│   ├── guardian.py             # Module 6: MarkusGuardian (VRAM Sentinel & OOM Protection)
│   ├── pipeline_tracker.py     # Turn Telemetry & SHA-256 Checksum Verifier
│   ├── system.py               # Resource Release & Memory Flushing
│   └── terminal.py             # UTF-8 Safe Console Display
└── data/
    ├── chroma_db/              # Local persistent ChromaDB vector repository
    ├── interaction_log.jsonl   # Append-only interaction transaction log
    ├── user_preferences.json   # Dynamically updated user preference matrix
    └── memory.txt              # Plaintext note storage
```

---

## 4. Module Deep-Dive

### Module 1: The Listen Layer (`MarkusEar`)
- **File:** `speech/listen_layer.py` & `speech/speech_to_text.py`
- **Capabilities:**
  - Background audio capture at $16\text{ kHz}$ mono PCM.
  - Two-tier silence detection: **Acoustic RMS Energy Gating** (`MIC_RMS_THRESHOLD = 0.012`) followed by **Silero VAD Neural Confidence** (`VAD_SPEECH_START = 0.58`, `VAD_SPEECH_CONT = 0.42`).
  - Automatic language switching: English, Hindi, and code-switched Hinglish.
  - **Anti-Hallucination Guard:** Enforces `compression_ratio_threshold=2.4`, `repetition_penalty=1.15`, `no_speech_threshold=0.6`, and trailing duplicate filtering to eliminate repetitive token loops (e.g., *"the, the, the"*).

### Module 2: The Cognitive Router (`MarkusRouter`)
- **File:** `features/router.py`
- **Capabilities:**
  - Evaluates user transcripts *before* hitting the LLM.
  - **Native Hardware Diagnostics (Instant Bypass):** Queries for *"system status"*, *"battery"*, *"cpu usage"*, *"ram usage"*, *"storage"* execute via Python `psutil` in $<2\text{ ms}$, bypassing the LLM entirely.
  - **Web Search Trigger:** Detects queries starting with `"search ..."` or `"markus search ..."` and routes to `WebSearchPlugin`.

### Module 3: The Memory Vault (`MarkusMemory`)
- **File:** `Core/memory_vault.py`
- **Capabilities:**
  - **Dual-Bank ChromaDB Architecture:**
    - **Bank 1 (Static Knowledge):** Houses this `README.md` and technical specifications indexed with CPU-bound `all-MiniLM-L6-v2` embeddings.
    - **Bank 2 (Dynamic Episodic Memory):** Contextual recall of past conversations.
  - **Continuous Event-Sourcing:** At the conclusion of every turn, a non-blocking background thread writes transaction entries to `data/interaction_log.jsonl` and updates `data/user_preferences.json`.

### Module 4: The Brain Engine (`MarkusBrain`)
- **File:** `Core/brain_engine.py`
- **Capabilities:**
  - Powered by `Qwen-2.5-1.5B-Instruct` (GGUF format) offloaded onto the GTX 1650 Ti GPU.
  - Memory capped by `n_ctx=2048` (KV cache restricted to $<60\text{ MB}$).
  - **Runtime Token Stream Cleaner:** Strips markdown asterisks, bold syntax, hashtags, and code fences on the fly, emitting clean sentence fragments directly to the voice queue.

### Module 5: The Voice Layer (`MarkusVoice`)
- **File:** `speech/voice_layer.py`
- **Capabilities:**
  - Sentence-streaming producer-consumer architecture.
  - Detects punctuation boundaries (`.`, `!`, `?`, `।`, `\n`) and synthesizes sentences concurrently while preceding sentences are playing.
  - Uses a single persistent `sounddevice.OutputStream` for gapless, broadcast-grade audio playback with zero popping or dead air gaps.

### Module 6: The Guardian Layer (`MarkusGuardian`)
- **File:** `sysutils/guardian.py`
- **Capabilities:**
  - Real-time VRAM/RAM monitoring via `psutil` and CUDA diagnostics.
  - **Dynamic Degradation:** If memory pressure exceeds $3.0\text{ GB}$, throttles context depth ($2048 \to 1024 \to 512$) and triggers emergency garbage collection.
  - **Loopback Enforcement:** Ensures all model and vector connections are strictly bound to `127.0.0.1` / `localhost`.

---

## 5. Built-In Triggers & Commands

| Trigger Phrase | Behavior | Routing Path |
| :--- | :--- | :--- |
| `"search [topic]"` | Searches the live web for fresh snippets, summarizes via Brain, and speaks answer | Cognitive Router $\to$ `WebSearchPlugin` $\to$ Brain |
| `"system status"` | Instant readout of CPU, RAM, Disk, and GTX 1650 Ti VRAM status | Cognitive Router $\to$ `SystemMetricsPlugin` (Instant) |
| `"battery"` / `"battery level"` | Instant battery percentage and charging status | Cognitive Router $\to$ `SystemMetricsPlugin` (Instant) |
| `"Listen carefully"` | Disables turn pause; buffers long multi-sentence dictations | `DeepListeningManager` (Multi-Turn Buffer) |
| `"remember that don't forget it"` | Concludes deep listening session and commits buffer to long-term memory | `DeepListeningManager` $\to$ `data/memory.txt` |
| `"remember [fact]"` / `"note [fact]"` | Saves explicit note to memory database | `MarkusMemory` $\to$ `data/memory.txt` |
| `"bye markus"` / `"goodbye"` | Plays respectful farewell, flushes VRAM/RAM, and shuts down cleanly | `sysutils.system.flush_system_memory` |

---

## 6. Master Configuration: `config.py`

Adjust all settings centrally in `config.py`:
- **Voice Preset:** `DEFAULT_VOICE = "brian_multilingual"` (or `"guy_conversational"`, `"prabhat_indian"`, `"hi_male"`)
- **Rate:** `TTS_RATE = "+0%"` (natural human speaking speed)
- **Pitch:** `TTS_PITCH = "+0Hz"` (natural contour)
- **Volume:** `TTS_VOLUME = "+0%"` (standard volume)
- **Acoustic Noise Gate:** `MIC_RMS_THRESHOLD = 0.012` (filters ambient fan hum)
- **VAD Speech Onset:** `VAD_SPEECH_START = 0.58` (requires 58% neural human voice confidence)
- **VAD Speech Continuity:** `VAD_SPEECH_CONT = 0.42` (hysteresis against room noise)
- **Turn Pause Duration:** `TURN_PAUSE_SEC = 0.70` (700ms silence concludes turn)

---

## 7. Educational Documentation Suite: `/basics`

For in-depth AI/ML & Agency theory, explore the educational curriculum in the `basics/` folder:
- **`basics/basic.md`:** Digital audio foundations (PCM, 16kHz vs 24kHz, RMS energy), VAD mechanics, ASR spectrograms, LLM tokenization, and agency fundamentals.
- **`basics/intermediate.md`:** Quantization math (FP16 $\to$ INT4, GGUF), KV cache equations, vector geometry, ChromaDB HNSW indexing, RAG design, and async queues.
- **`basics/advance.md`:** VRAM engineering on the GTX 1650 Ti, zero-latency streaming pipelines, cognitive intent routing, self-awareness, and acoustic guardrails.

---

## 8. Launching Markus

```powershell
# Run the master production orchestrator
python main.py

# Or launch MarkusCore directly
python markus_core.py
```
