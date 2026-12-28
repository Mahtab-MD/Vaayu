# API Notes (Free Tier Reference — Verified Docs & Code)

> Sources checked: `https://docs.sarvam.ai/api/llms.txt` (2026-12-26), Deepgram REST docs (`developers.deepgram.com`), Gemini `ListModels` + live tool-call probe (2026-12-26), and root codebase (`speech.py`, `llm.py`, `sarvamai_models_overview.py`).
> Anything not directly verified is marked **`VERIFY`**.

## 1. Sarvam AI (Telugu / Indic Speech — Primary)

- **Base URL:** `https://api.sarvam.ai`
- **Auth Header:** `api-subscription-key: <SARVAM_API_KEY>`
- **Implementation:** Direct `httpx` REST calls in `speech.py` (no SDK required for the FastAPI server). `sarvamai` Python SDK was used in `sarvamai_models_overview.py` for quick model checks.
- **Deprecation Note:** **Saarika** (`saarika:v2.5` / `saarika:v2`) is deprecated — always use **`saaras:v4`** for STT. **Bulbul v1** is obsolete — use **`bulbul:v3`** or **`bulbul:v4-flash`**.

### Speech-to-Text (`saaras:v4`) — Telugu (`te-IN`) Supported
- **REST Endpoint:** `POST https://api.sarvam.ai/speech-to-text` (`multipart/form-data`, best for clips **≤ 30 seconds**).
- **Parameters used in `speech.py`:**
  - `file`: audio bytes (`.wav`, `.webm`, `.ogg`, `.mp3`, `.m4a`, `.flac`)
  - `model`: `SARVAM_STT_MODEL` (default `"saaras:v4"`)
  - `mode`: `"transcribe"` *(other API modes: `"translate"`, `"verbatim"`, `"translit"`, `"codemix"`)*
  - `language_code` *(optional)*: BCP-47 code (`te-IN`, `hi-IN`, `en-IN`, etc.; omitted when `"unknown"`)
  - `keyterms` *(optional, `saaras:v4` only)*: up to 50 domain terms to bias recognition (useful for AP village names, crops, and `Toofan Mitra` terms).

### Text-to-Speech (`bulbul:v3` / `bulbul:v4-flash`) — Telugu (`te-IN`) Supported
- **REST Endpoint:** `POST https://api.sarvam.ai/text-to-speech` (`application/json`, up to 2,500 chars, returns `audios` base64 WAV array).
- **Parameters used in `speech.py`:**
  - `text`: plain spoken text (write Telugu words in Telugu script `తెలుగు` for natural pronunciation)
  - `language_code`: `te-IN`, `hi-IN`, `en-IN`, etc. (default `SARVAM_DEFAULT_LANG=te-IN`)
  - `model`: `SARVAM_TTS_MODEL` (default `"bulbul:v3"` in `speech.py`; also supports `"bulbul:v4-flash"`)
  - `speaker`: lowercase, case-sensitive (speaker sets are **not** interchangeable between `bulbul:v3` and `bulbul:v4-flash` — mismatch returns HTTP `400`)
  - `pace`: `1.05` (valid range `0.5`–`2.0`)
- **Verified Telugu (`te-IN`) Speakers:**
  - **`bulbul:v3`:** `priya` *(default in `speech.py`)*, `neha`, `shubh` *(tested → `bulbul_v3.wav`)*, `ratan`.
  - **`bulbul:v4-flash`:** **`kavitha_te_conversation`** *(tested live via `sarvamai_models_overview.py` → `bulbul_v4-flash.wav`)*.
- **Failure Behavior:** `synthesize_tts()` never raises; on error it returns `(None, ms, error_msg)` so the frontend renders text and attempts `window.speechSynthesis` fallback.

---

## 2. Deepgram STT (Optional Alternate / Benchmark — Implemented in `speech.py`)

- **Endpoint:** `POST https://api.deepgram.com/v1/listen`
- **Auth Header:** `Authorization: Token <DEEPGRAM_API_KEY>`
- **Content-Type:** Raw audio binary matching file extension (`audio/wav`, `audio/webm`, `audio/ogg`, `audio/mpeg`, etc.)
- **Query Params:** `model` (`DEEPGRAM_MODEL`, default `nova-3`), `smart_format=true`, `language=te|hi|en` (or `detect_language=true` when unknown).
- **Routing (`transcribe_with_provider` in `speech.py`):**
  - Default is `STT_PROVIDER=sarvam`.
  - Setting `STT_PROVIDER=deepgram` routes STT to Deepgram `nova-3` and **automatically falls back to Sarvam `saaras:v4`** on any Deepgram error, surfacing a plain-language notice in the UI.
  - Use `python compare_stt.py --lang te-IN` with clips in `test_audio/` to benchmark Sarvam vs. Deepgram side by side.

---

## 3. LLM Brain (Env-Driven Fallback Chain in `llm.py`)

### Primary & Gemini Backups — Verified Live via `ListModels` + Tool-Calling Probe (2026-12-26)
- **Endpoint Pattern:** `POST https://generativelanguage.googleapis.com/v1beta/models/<MODEL_ID>:generateContent`
- **Auth Header:** `x-goog-api-key: <GEMINI_API_KEY>`

| Role | Model ID | `ListModels` | Tool Calling | Thinking Setting | Live Probe Latency |
|---|---|---|---|---|---|
| **Primary (`p1`)** | **`gemini-helium`** | FOUND (`1M` in / `65k` out) | **CONFIRMED** | `thinkingLevel: "minimal"` | **`3,539 ms`** *(1st try hit `HTTP 503` — keep fallback active)* |
| **Backup 1 (`p2`)** | **`gemini-3.1-flash-lite`** | FOUND (`1M` in / `65k` out) | **CONFIRMED** | `minimal` supported | **`1,502 ms`** |
| **Backup 2 (`p3`)** | **`gemini-3.5-flash-lite`** | FOUND (`1M` in / `65k` out) | **CONFIRMED** | `minimal` (default) | **`961 ms`** |

- **Thinking config note:** In live tests on `gemini-helium`, `thinkingLevel: "minimal"` succeeded in `3,539 ms` while omitting it or using `"low"` timed out at `25s`. **`VERIFY`** stability under multi-turn voice load before demo day.

### Last Resort (`p4`): Groq (Free Tier — ~100 req/day)
- **Base URL:** `https://api.groq.com/openai/v1` (OpenAI-compatible; sends `User-Agent: AgentronTemplate/1.0` to avoid Cloudflare HTTP `403`).
- **Auth Header:** `Authorization: Bearer <GROQ_API_KEY>`
- **Model:** `openai/gpt-oss-120b` — observed at **~100 req/day** on free tier (**`VERIFY`** current limits in Groq Console). Use as **backup only**.

### Optional Final Fallback (`p5`): OpenRouter (`:free`)
- **Base URL:** `https://openrouter.ai/api/v1` — **`VERIFY`** active `:free` tool-calling model ID and daily cap if configured.

### Fallback Behavior
- On `HTTP 429` / `503` / timeout / format error, `llm.run_with_fallback()` immediately steps to the next slot in `LLM_CHAIN`.
- If all providers fail, returns a clear UI error message and keeps the text-input box usable.

---

## 4. Browser Audio (Capture & Last-Resort Fallback)

- **Mic Capture:** `navigator.mediaDevices.getUserMedia({ audio: true })` + `MediaRecorder` + VAD in `static/index.html`.
- **Last-Resort Fallback TTS:** `window.speechSynthesis.speak(...)` — **test on demo laptop** whether a `te-IN` OS voice pack is installed (Windows may skip or mispronounce Telugu script without one).
- **Text Fallback:** Always-on chat input hitting `POST /api/text` (skips STT completely).

---

## 5. Optional Live Demo URL (Phase 2)
- Official Phase 2 rules mark a Live Demo URL as **optional** (required deliverables are 1–4 slides, Public/Unlisted YouTube demo with team voiceover, and GitHub repo).
- Demo can run cleanly on `http://localhost:8000`. If a public URL is desired later, deploy via Vercel/Replit/Render or tunnel `localhost:8000` with ngrok (and add an access code if exposing backend API keys publicly).
