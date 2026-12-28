# Tech Decisions & Constraints — Toofan Mitra (AGENTRON 2026)

> Reconciled on `2026-12-28` with the root FastAPI codebase, `event_rules.md`, and `idea.md`.

## Hard Constraints
- **Budget:** Strictly FREE-tier tools/APIs only. Do not suggest paid plans unless explicitly asked.
- **Languages:** Must support **Telugu (`te-IN`)**, **English (`en-IN`)**, and code-mixed speech (**Tenglish**); Hindi (`hi-IN`) also works out of the box.
- **Audio Transport:** **Browser-based only** (`MediaRecorder` + VAD + SSE sentence-by-sentence audio playback) with an always-available **text-input fallback** (`POST /api/text`) and offline mock mode (`MOCK=1`).
- **Secrets & Security:** API keys stay **only in `.env` on the backend** (never in frontend HTML/JS or git). `.env` is excluded in `.gitignore`, and `.env.example` holds placeholders only.
- **Privacy (Toofan Mitra):** Never collect Aadhaar or bank details; ask consent before recording; keep saved reports clearly labeled as not an official claim.

## App Delivery Platform
- **Official Rules:** Allow a **mobile app, web app, or chatbot** (Phase 2 requires 1–4 slides, Public/Unlisted YouTube demo, and GitHub repo; live URL is optional, no APK required).
- **Chosen Build Path (Root Codebase):** **Mobile-first Web App / PWA** built on the existing root FastAPI + plain HTML/CSS/JS starter (`server.py`, `static/index.html`).
  - *Note:* `Toofan_Mitra_Project_Plan.docx` originally described an Android APK; if an installable Android APK is still desired after the web flow + dashboard + offline mode are solid, wrap the mobile-first web app in an Android WebView/TWA rather than rewriting the backend.

## Discarded / Not Used in v1
- **Twilio Phone Streaming:** Discarded (failed in testing; not needed for Toofan Mitra v1). Phone line / IVR for basic phones is kept strictly in **Future Scope**.
- **`live.py` / Custom ngrok Script:** Not present in repo. Run locally on `localhost:8000` for demo/recording, or optionally deploy/tunnel only if a live URL is needed for Phase 2.
- **Legacy `voice-template/` Subfolder:** Earlier Dec 24 draft (`config/prompt.py`, `config/tools.py`, `data/records.json`). Do not edit; use the root codebase instead.

## Chosen Stack (Root Codebase)
- **Backend:** **FastAPI (Python)** (`server.py`, `llm.py`, `speech.py`, `tools.py`) running on `localhost:8000` via `uvicorn server:app --port 8000` (`requirements.txt`).
- **Frontend:** **Plain HTML + vanilla CSS/JS** (`static/index.html`, no build step) served directly by FastAPI, with browser `localStorage` / IndexedDB for offline report capture + reconnect sync.
- **State / Storage:** Local JSON file (`mock_data.json`) with atomic writes (`_save_data_atomic` in `tools.py`), avoiding external DB outages on venue Wi-Fi.
- **Prompt & Tools:** `system_prompt.txt` (plain text) and `tools.py` (`@register_tool` decorator).

## Free-Tier API Choices
### Speech-to-Text (STT) & Text-to-Speech (TTS)
- **Primary STT:** Sarvam AI **`saaras:v4`** (`POST /speech-to-text`, `mode=transcribe`).
- **Optional Alternate STT (Implemented in `speech.py`):** Deepgram **`nova-3`** (`STT_PROVIDER=deepgram`), which automatically falls back to Sarvam `saaras:v4` on failure (benchmark via `compare_stt.py`).
- **Primary TTS:** Sarvam AI **`bulbul:v3`** (default in `speech.py`, verified Telugu speakers: `priya`, `neha`, `shubh`, `ratan`) or **`bulbul:v4-flash`** (tested Telugu speaker: **`kavitha_te_conversation`** via `sarvamai_models_overview.py`).
- **Last-Resort Browser Fallback:** `window.speechSynthesis` (test `te-IN` OS voice availability on demo laptop first) and text-input box (`POST /api/text`).

### LLM & Reasoning (Env-Driven Fallback Chain in `llm.py`)
No provider or model is hardcoded in `llm.py`; configure via `LLM_CHAIN` in `.env`:
1. **Primary (`p1`):** Google Gemini **`gemini-helium`** (`thinkingLevel: "minimal"`, verified via `ListModels` + tool-call probe).
2. **Backup 1 (`p2`):** Google Gemini **`gemini-3.1-flash-lite`**.
3. **Backup 2 (`p3`):** Google Gemini **`gemini-3.5-flash-lite`**.
4. **Last Resort (`p4`):** Groq **`openai/gpt-oss-120b`** (~100 req/day free tier — backup only).
5. **Optional (`p5`):** OpenRouter `:free` (**VERIFY** active model ID & daily quota if added).
