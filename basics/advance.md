# Advanced Edge AI Engineering & Autonomous Agency
**Project Markus Engineering Documentation**
*Author: Sarthak & Markus Engineering Core*

---

## 1. VRAM Engineering on Constrained Edge Silicon (GTX 1650 Ti)

### 1.1 Physical Hardware Topology
- **GPU:** NVIDIA GeForce GTX 1650 Ti Mobile / Desktop
- **Architecture:** Turing (TU117 die)
- **CUDA Cores:** 896 or 1024
- **VRAM Capacity:** Exactly **4,096 MB (4.0 GB) GDDR6**
- **Memory Bus Width:** 128-bit (Bandwidth $\approx 192\text{ GB/s}$)

### 1.2 The 4GB VRAM Allocation Budget
On a consumer Windows 10/11 system, the Desktop Window Manager (DWM), browser tabs, and OS graphics buffers occupy approximately **800 MB to 1.1 GB of VRAM**. Attempting to load standard 7B models or unquantized TTS models leads to instantaneous CUDA Error: `out of memory`.

Markus enforces a strict, mathematical hardware budget:

| Subsystem | Model / Framework | Memory Type | Hard Ceiling |
| :--- | :--- | :--- | :--- |
| **OS & Display Headroom** | Windows DWM, Display Buffers | System VRAM | **$\ge$ 1,000 MB** |
| **Brain Engine (LLM)** | Qwen-2.5-1.5B-Instruct (`Q4_K_M`) | GPU VRAM | **$\le$ 1,300 MB** |
| **Listen Layer (STT)** | Whisper large-v3-turbo (`int8_float16`) | GPU VRAM | **$\le$ 450 MB** |
| **Voice Layer (TTS)** | Neural Sentence Streaming Engine | Host RAM (FP16) | **$\le$ 200 MB** |
| **Memory Vault (RAG)** | ChromaDB + `all-MiniLM-L6-v2` | Host RAM (CPU) | **$\le$ 250 MB** |
| **Total VRAM Allocated** | Models + Context Cache | GPU VRAM | **$\approx 2.6\text{ GB} \le 4.0\text{ GB}$** |

### 1.3 PyTorch / CUDA Allocator Mechanics
PyTorch and CTranslate2 do not release memory back to the OS every time an array is dereferenced. They maintain a **Caching Memory Allocator**:
- `torch.cuda.memory_allocated()`: Actual memory occupied by active model weights and tensors.
- `torch.cuda.memory_reserved()`: Total memory held by the PyTorch caching pool to avoid slow OS `cudaMalloc()` syscalls.

*Memory Fragmentation & Recovery:*
If large intermediate tensors (such as during 30-second audio transcription) create jagged blocks in the caching pool, subsequent allocations may fail even if total free VRAM appears sufficient.
Markus mitigates this in `sysutils/guardian.py` and `sysutils/system.py`:
1. Explicit calls to `gc.collect()` to free dangling Python reference cycles.
2. `torch.cuda.empty_cache()` to release unused cached blocks back to the GPU driver.
3. Strict speech duration trimming (cutting trailing silence chunks) to minimize peak FFT allocation.

---

## 2. Zero-Latency Sentence Streaming & Gapless Audio Playback

### 2.1 The Latency Formula in Voice AI
Total user-perceived turnaround time ($T_{\text{turnaround}}$) is:

$$T_{\text{turnaround}} = T_{\text{VAD\_silence}} + T_{\text{STT\_transcription}} + T_{\text{TTFT}} + T_{\text{TTS\_chunk1}} + T_{\text{audio\_buffer}}$$

Where:
- $T_{\text{VAD\_silence}}$: silence duration to confirm turn end ($700\text{ ms}$).
- $T_{\text{STT\_transcription}}$: Whisper inference on GTX 1650 Ti ($150\text{ ms}$).
- $T_{\text{TTFT}}$: Time To First Token from Qwen-2.5-1.5B ($40\text{ ms}$).
- $T_{\text{TTS\_chunk1}}$: neural synthesis of the first 4–8 words ($80\text{ ms}$).
- **Total Latency to First Spoken Word:** **$< 1.0\text{ second}$**, feeling instantaneous and human.

### 2.2 Lookahead Regex Token Buffer
The LLM emits individual tokens (often 1–3 letters). The TTS engine cannot synthesize single tokens effectively without audible stuttering.
Markus implements an on-the-fly lookahead buffer (`speech/voice_layer.py`):
```python
def split_sentences_stream(token_generator):
    buffer = ""
    sentence_end = re.compile(r"([.!?।\n])")
    for token in token_generator:
        buffer += token
        parts = sentence_end.split(buffer)
        if len(parts) > 1:
            sentence = "".join(parts[:-1]).strip()
            buffer = parts[-1]
            if sentence:
                yield sentence
    if buffer.strip():
        yield buffer.strip()
```
As soon as a punctuation boundary (`.`, `!`, `?`, Hindi `।`) is matched, the sentence is instantly dispatched to the asynchronous synthesis queue while the LLM continues generating the subsequent sentence.

### 2.3 Gapless Audio Output via Persistent PortAudio Streams
Opening and closing an audio device for every sentence introduces a $150\text{ ms}$ hardware driver initialization delay and an audible "pop".
Markus uses a single persistent `sounddevice.OutputStream` managed by a dedicated playback thread:
- Sentences are synthesized into continuous `float32` numpy arrays.
- Pushed into a thread-safe `queue.Queue`.
- The playback thread writes arrays continuously to the soundcard, ensuring silky smooth, broadcast-grade transitions between sentences.

---

## 3. Cognitive Intent Routing & Local Tool Execution

### 3.1 Deterministic vs Stochastic Routing
Asking a large language model whether to execute a tool introduces:
1. Significant latency (waiting for LLM token generation).
2. Hallucination risk (executing tools when not asked, or misinterpreting syntax).
3. VRAM and compute waste for trivial queries (e.g. checking battery status).

### 3.2 The Pre-LLM Cognitive Interceptor
Markus uses a **Two-Tier Cognitive Router** (`features/router.py`):
- **Tier 1 (Deterministic Regex Gater):** Scans the raw user transcript before it ever touches the LLM. If regex patterns match native metrics (CPU, RAM, Battery, Disk space, VRAM), the command is executed instantly via Python `psutil` in $<2\text{ ms}$, wrapped into a clean spoken sentence, and returned immediately.
- **Tier 2 (Cognitive Reasoning):** All conversational, multi-step, or analytical queries are enriched with RAG context and routed to the Brain LLM.

```mermaid
graph TD
    Input[User Transcript] --> Router{Cognitive Router}
    Router -->|Matches System Patterns| NativeTool[psutil / Local Script]
    Router -->|Matches Web Search| WebTool[Web Search Engine]
    Router -->|Conversational / Analytical| RAG[Retrieve Dual-Bank Context]
    NativeTool --> SpokenResult[Instant TTS Output]
    WebTool --> Summarizer[LLM Synthesis & Voice]
    RAG --> LLM[Qwen-2.5-1.5B Inference]
    LLM --> StreamTTS[Sentence Streaming Voice]
```

---

## 4. Continuous Episodic Learning & Self-Awareness

### 4.1 Append-Only Transactional Event Sourcing
Rather than retraining the model or altering weight matrices, Markus employs **Event-Sourced Episodic Memory**:
1. At the conclusion of every turn, a non-blocking background thread writes a structured JSON entry to `data/interaction_log.jsonl`:
   ```json
   {"timestamp": "2026-09-04 02:30:15", "query": "remember my favorite editor is VSCode", "response": "Noted, Sarthak. I will remember that."}
   ```
2. The interaction is embedded and upserted into ChromaDB's Dynamic Bank.
3. Markus's long-term user preference matrix (`data/user_preferences.json`) dynamically evolves.

### 4.2 Architectural Self-Awareness
By indexing its own system architecture documentation (`Readme.md` and `/basics` specs) into its Static Memory Bank (`markus_static_knowledge`), Markus becomes **architecturally self-aware**:
- When asked: *"Markus, what is your VRAM budget and how does your ear work?"*, Markus performs a semantic similarity search against his own codebase documentation, retrieves the exact hardware constraints and pipeline modules, and explains his internal workings with complete fidelity.

---

## 5. Security, Guardrails & Failure Gating

### 5.1 Acoustic Feedback & Echo Cancellation
If Markus's microphone remains open while his speakers are playing, the microphone will capture Markus's own voice, transcribe it, and trigger a recursive, runaway hallucination loop.
Markus solves this through **Strict State Locking**:
- State: $\text{LISTENING} \longrightarrow \text{SPEAKING} \longrightarrow \mathbf{\text{TRANSCRIBING}} \longrightarrow \mathbf{\text{PROCESSING}} \longrightarrow \text{LISTENING}$.
- While in `TRANSCRIBING` or `PROCESSING`, the microphone callback drops all incoming audio chunks.
- The pipeline only returns to `LISTENING` after the last audio buffer has completely finished playing through the speakers.

### 5.2 Loopback Network Isolation
To ensure absolute offline privacy and defense against remote code execution, `MarkusGuardian` enforces loopback isolation:
- All HTTP/Socket connections for LLM inference, vector storage, and local endpoints must resolve strictly to `127.0.0.1` or `localhost`. Any external network request without explicit user consent is intercepted and terminated.
