# Intermediate Edge AI Architecture & Memory Systems
**Project Markus Engineering Documentation**
*Author: Sarthak & Markus Engineering Core*

---

## 1. Model Quantization Mechanics

### 1.1 The Precision-Memory Tradeoff
Standard neural networks are trained in 32-bit Single Precision (`FP32`, 4 bytes per parameter) or 16-bit Half Precision (`FP16`/`BF16`, 2 bytes per parameter).
For an LLM like Qwen-2.5-1.5B:
- **FP16 Size:** $1.54 \times 10^9 \text{ parameters} \times 2\text{ bytes} \approx 3.08\text{ GB VRAM}$.
On a card like the NVIDIA GeForce GTX 1650 Ti with a strict **4.0 GB physical ceiling**, running a 3.1 GB model leaves only 900 MB for OS operations, display output, VAD, ASR, and TTS—inevitably causing Out-Of-Memory (OOM) crashes and system lockups.

### 1.2 Integer Quantization (INT8 & INT4)
Quantization maps a continuous range of 32-bit floating-point weights into low-bit discrete integer values:

$$q = \text{round}\left(\frac{w}{S}\right) + Z$$

Where:
- $w$: original floating-point weight.
- $S$: Scale factor ($S = \frac{w_{\max} - w_{\min}}{2^b - 1}$).
- $Z$: Zero-point offset.
- $b$: Bit width (e.g., $b = 4$ for 16 discrete bins: $-8$ to $+7$).

### 1.3 The GGUF Format & Block Quantization (`Q4_K_M`)
In pure uniform 4-bit quantization, sensitive layers (e.g., attention output projections, initial embedding tables) lose representational capacity, causing perplexity degradation.
Markus utilizes **GGUF `Q4_K_M` (k-quant medium)**:
- Critical attention and gate weights are preserved with 6-bit scales.
- Bulk feed-forward tensors are quantized to 4-bit blocks.
- **Footprint:** Shrinks Qwen-2.5-1.5B from $3.08\text{ GB}$ down to **$1.04\text{ GB}$**, achieving over $70+\text{ tokens/sec}$ on the GTX 1650 Ti with zero perceptible cognitive degradation.

---

## 2. Key-Value (KV) Cache Architecture

### 2.1 Why Does Autoregressive Generation Need a KV Cache?
In standard Transformer attention:

$$\text{Attention}(Q, K, V) = \text{softmax}\left(\frac{Q K^T}{\sqrt{d_k}}\right)V$$

During step $t$, the query vector $q_t$ attends to the keys ($K$) and values ($V$) of all previous tokens $1 \dots t-1$. Without a **KV Cache**, the model would have to recompute the self-attention projections of all preceding tokens at every single generated token, transforming token generation complexity from $O(N)$ into $O(N^2)$.

### 2.2 KV Cache VRAM Formula
The memory consumed by the KV cache in VRAM is defined as:

$$\text{Memory}_{\text{KV}} = 2 \times N_{\text{layers}} \times N_{\text{kv\_heads}} \times d_{\text{head}} \times N_{\text{ctx}} \times \text{BytesPerElement}$$

*Example: Markus Qwen-2.5-1.5B Configuration:*
- Layers: 28
- KV Heads: 2 (Grouped-Query Attention)
- Head Dimension ($d_{\text{head}}$): 128
- Element Type: FP16 (2 bytes)

$$\text{At } N_{\text{ctx}} = 2048: \quad 2 \times 28 \times 2 \times 128 \times 2048 \times 2 \approx 58.7\text{ MB}$$

By strictly capping context depth at `n_ctx=2048` in `Core/brain_engine.py`, Markus ensures that KV cache allocation never exceeds **60 MB**, eliminating runtime VRAM creep.

---

## 3. Vector Embeddings & High-Dimensional Geometry

### 3.1 What is an Embedding?
An embedding model converts a text string into a dense mathematical vector $\mathbf{v} \in \mathbb{R}^D$ (where $D = 384$ for `all-MiniLM-L6-v2`).
Semantically similar phrases map to points that are clustered closely together in high-dimensional space:
- *"Markus hardware specs"* and *"What GPU is installed?"* have nearly identical directional vectors.

### 3.2 Distance Metrics: Cosine Similarity
To measure semantic relevance between a user query vector $\mathbf{q}$ and a stored document vector $\mathbf{d}$:

$$\text{Cosine Similarity} = \cos(\theta) = \frac{\mathbf{q} \cdot \mathbf{d}}{\|\mathbf{q}\|_2 \|\mathbf{d}\|_2} = \frac{\sum_{i=1}^D q_i d_i}{\sqrt{\sum_{i=1}^D q_i^2} \sqrt{\sum_{i=1}^D d_i^2}}$$

When vectors are $L_2$-normalized ($\|\mathbf{v}\|_2 = 1$), cosine similarity simplifies to a fast vector dot product:

$$\text{Similarity} = \mathbf{q} \cdot \mathbf{d}$$

---

## 4. ChromaDB & Hierarchical Navigable Small World (HNSW)

### 4.1 The Exact-Search Bottleneck
Calculating the dot product against millions of stored vectors (Brute-Force / Flat search) has $O(N \cdot D)$ time complexity, causing unacceptable query delays.

### 4.2 HNSW Indexing Internals
Markus employs **ChromaDB**, which utilizes the **HNSW (Hierarchical Navigable Small World)** graph algorithm:
1. Constructs a multi-layer geometric graph structure inspired by skip-lists.
2. The top layers contain sparse long-distance links for fast global routing.
3. The bottom layers contain dense short-distance links for fine-grained local nearest-neighbor search.
- **Search Complexity:** Reduced from $O(N)$ to $O(\log N)$, allowing Markus to perform semantic retrieval in under **10 milliseconds** on CPU.

---

## 5. Retrieval-Augmented Generation (RAG) Architecture

### 5.1 The Dual-Bank Architecture of Markus
Generic RAG systems dump everything into a single monolithic database. Markus splits long-term memory into two distinct physical banks:
1. **Bank 1 (Static Knowledge):**
   - Contains immutable technical reference documents, system specs, and project manuals.
   - Seeded once or updated via batch ingestion.
2. **Bank 2 (Dynamic Continuous Memory):**
   - Episodic memory of interactions with Sarthak.
   - Populated automatically at the conclusion of every turn via non-blocking background workers writing to `data/interaction_log.jsonl`.

### 5.2 Context Injection & Deduplication
When Sarthak speaks, Markus queries both banks concurrently:

$$\text{Context} = \text{TopK}(\text{Dynamic Bank}, 2) + \text{TopK}(\text{Static Bank}, 2)$$

The retrieved strings are injected into the system prompt prefix:
```text
[Retrieved Memory Context]:
[Personal Memory]: User inquired: 'what GPU do you use'. Markus answered: 'GTX 1650 Ti'
[Reference Data]: Markus hardware profile specifies 4GB VRAM ceiling.
[End Retrieved Context]
```
This enables Markus to maintain continuous conversational recall across boots without fine-tuning.

---

## 6. Multi-Threading & Asynchronous Producer-Consumer Architecture

### 6.1 Python GIL & Non-Blocking Design
The Python Global Interpreter Lock (GIL) prevents multiple native OS threads from executing Python bytecode simultaneously on multiple CPU cores. However, the GIL is released during:
- I/O operations (reading microphone frames, network sockets).
- Compiled C/C++ library executions (`ctranslate2`, `llama.cpp`, `sounddevice`, `numpy`).

### 6.2 The Markus Producer-Consumer Pipeline
To achieve zero-latency voice interaction, Markus decouples components using thread-safe queues and asynchronous event loops:

```mermaid
graph LR
    Mic[Microphone 16kHz] -->|Audio Chunks| Ear[MarkusEar Worker]
    Ear -->|Transcripts| Router[Cognitive Router]
    Router -->|Query + RAG| Brain[MarkusBrain GGUF Stream]
    Brain -->|Tokens on-the-fly| Voice[MarkusVoice Synthesizer]
    Voice -->|float32 Chunks| Speaker[sounddevice OutputStream]
```

1. `MarkusEar` captures audio frames into an internal queue.
2. `MarkusBrain` yields tokens one by one into `MarkusVoice`.
3. `MarkusVoice` aggregates tokens into complete sentences, synthesizes them asynchronously, and feeds a persistent audio output worker thread.
4. **Result:** Speech playback begins within **250–350 ms** of the user finishing speaking—long before the LLM finishes generating the complete answer.
