# Foundations of Edge AI & Voice Agency: Basic Level
**Project Markus Engineering Documentation**
*Author: Sarthak & Markus Engineering Core*

---

## 1. Digital Audio & Acoustic Foundations

### 1.1 What is Sound in Digital Systems?
Sound is a mechanical pressure wave traveling through air. To process speech on an edge device (like an NVIDIA GTX 1650 Ti system), physical analog vibrations must be captured by a microphone diaphragm, transduced into voltage, and digitized via an **Analog-to-Digital Converter (ADC)**.

### 1.2 Pulse-Code Modulation (PCM)
Digital audio is stored as **Pulse-Code Modulation (PCM)**. PCM is governed by two key parameters:
1. **Sampling Rate ($f_s$):** The number of discrete amplitude measurements captured per second (measured in Hertz, Hz).
   - **16 kHz (16,000 samples/sec):** The universal standard for Speech-to-Text (STT) and VAD (e.g., Whisper, Silero VAD). According to the **Nyquist-Shannon Sampling Theorem**, a 16 kHz sampling rate can accurately reconstruct frequencies up to $8\text{ kHz}$, which covers 99% of human vocal intelligibility.
   - **24 kHz or 48 kHz:** Used for high-fidelity Text-to-Speech (TTS) to reproduce human breath, micro-inflections, and warmth.
2. **Bit Depth & Data Types:**
   - `int16` (16-bit integer): Ranges from $-32,768$ to $+32,767$.
   - `float32` (32-bit floating point): Normalized between $-1.0$ and $+1.0$. This is the internal representation used by Markus for mathematical signal processing and VAD computation.

### 1.3 Audio Chunking & Framing
In real-time conversational agents, waiting for an entire audio file before processing creates unacceptable latency. Instead, the microphone stream is processed in **chunks** (windows of time):

$$\text{Chunk Duration (sec)} = \frac{\text{Chunk Size (samples)}}{\text{Sampling Rate (Hz)}}$$

*Real-time Markus Example (`config.py` & `speech/speech_to_text.py`):*
```python
SAMPLE_RATE = 16000
CHUNK_SIZE = 512  # 512 / 16000 = 0.032 seconds = 32 ms per frame
```
Every 32 milliseconds, a new array of 512 `float32` numbers is pushed into Markus's real-time queue.

### 1.4 Root-Mean-Square (RMS) Energy & Noise Gating
Before sending audio to neural networks, a simple statistical calculation evaluates the signal power:

$$\text{RMS} = \sqrt{\frac{1}{N} \sum_{i=1}^{N} x_i^2}$$

- If $\text{RMS} < \text{MIC\_RMS\_THRESHOLD}$ (e.g., $0.012$), the frame is discarded as background ambient hiss (PC fans, air conditioning).
- If $\text{RMS} \ge 0.012$, the frame is forwarded to neural Voice Activity Detection.

---

## 2. Voice Activity Detection (VAD)

### 2.1 The Need for VAD
Sending 24/7 continuous silence or room noise to heavy neural ASR models (like Whisper large-v3) wastes GPU cycles, causes memory fragmentation, and leads to hallucinations. A **VAD** acts as the acoustic gatekeeper:
- Detects the exact moment human vocal cords start vibrating (**Speech Onset**).
- Detects the exact moment speech concludes (**Speech Offset / Turn Pause**).

### 2.2 Neural VAD vs Energy Gating
While simple thresholding checks volume, it cannot distinguish between a table thump, a dog bark, a keyboard click, and human speech.
Markus uses **Silero VAD**, an ultra-lightweight ONNX-optimized convolutional neural network:
- **Input:** 512 samples (32 ms of 16 kHz audio).
- **Output:** A scalar probability value $P \in [0.0, 1.0]$ representing the neural confidence that the chunk contains human speech.

*Markus Calibration Strategy:*
```python
VAD_SPEECH_START = 0.58  # 58% confidence required to trigger speech onset
VAD_SPEECH_CONT = 0.42   # 42% confidence required to sustain ongoing speech
TURN_PAUSE_SEC = 0.70    # 700ms silence triggers end-of-turn transcription
```

---

## 3. Automatic Speech Recognition (ASR / STT)

### 3.1 Mel-Spectrogram Transformation
Neural speech recognizers do not read raw 1D waveforms directly. They convert the time-domain signal into a frequency-domain representation called a **Mel-Spectrogram**:
1. **Short-Time Fourier Transform (STFT):** Decomposes chunks of speech into constituent frequencies over time.
2. **Mel Scale Mapping:** Warps linear frequencies onto the non-linear human auditory scale (where pitch discrimination is sharper at lower frequencies).

### 3.2 Acoustic Models: Whisper & Conformers
- **OpenAI Whisper (large-v3-turbo):** An encoder-decoder Transformer. The encoder converts 80-channel Mel-spectrograms into dense semantic representations, while the autoregressive decoder generates text tokens conditioned on language prompts.
- **IndicConformer:** A hybrid architecture combining Conformer (Convolution + Self-Attention) layers with Connectionist Temporal Classification (CTC) loss for low-latency streaming of Indian regional languages.

---

## 4. Large Language Models (LLMs) & Tokenization

### 4.1 What is a Token?
LLMs do not read letters or whole words. They read **tokens**—sub-word units assigned unique integer IDs by a tokenizer (such as Byte-Pair Encoding, BPE).
- *"Markus is online"* $\to$ `["Mark", "us", " is", " online"]` $\to$ `[14210, 482, 374, 5231]`.

### 4.2 Autoregressive Generation
An LLM generates text one token at a time by predicting the probability distribution over its vocabulary:

$$P(w_t \mid w_1, w_2, \dots, w_{t-1})$$

In a conversational voice assistant, waiting for all 200 tokens to generate before speaking introduces 3–5 seconds of awkward silence. Markus solves this using **Token Streaming**: tokens are pushed into a regex boundary detector as they arrive, emitting sentence units to the TTS queue in real-time.

---

## 5. Text-to-Speech (TTS) & Vocoding

### 5.1 The Two-Stage TTS Pipeline
Modern neural TTS consists of two decoupled components:
1. **Acoustic Model:** Converts normalized text and phonemes into intermediate acoustic features (Mel-spectrograms).
2. **Neural Vocoder (e.g., HiFi-GAN, VITS):** Inverts the 2D Mel-spectrogram into a continuous 1D audio waveform ($24\text{ kHz}$ float32 PCM) with natural phase reconstruction.

### 5.2 Sentence Streaming Paradigm
Rather than synthesizing full paragraphs, Markus splits incoming LLM tokens on sentence terminals (`.`, `!`, `?`, `।`, `\n`). While Sentence 1 is playing through the speakers via a non-blocking `sounddevice.OutputStream`, Sentence 2 is being synthesized concurrently in the background.

---

## 6. Fundamentals of AI Agency

### 6.1 What is an AI Agent?
An AI Agent is a system that possesses:
1. **Perception:** Sensors to perceive environment state (Markus Ear capturing audio waveforms).
2. **Reasoning & Planning:** A brain engine evaluating state and deciding on goals (Markus Brain & Cognitive Router).
3. **Action:** Actuators to execute actions upon the environment (Markus Voice, native system scripts, RAG lookups).
4. **Memory:** Short-term conversational context and long-term episodic knowledge (Markus Dual-Bank Memory Vault).

### 6.2 The JARVIS Philosophy
Like Tony Stark's JARVIS or Batman's Alfred, Markus is not designed as a generic chatbot that recites encyclopedia articles. Markus is a **proactive, loyal, context-aware collaborator** to Sarthak, optimized for:
- Low-latency voice interaction.
- Instant local hardware execution (bypassing the LLM for native metrics).
- Strict local data sovereignty (zero cloud data leakage).
