# Tech Decisions & Constraints — Vaayu (AGENTRON 2026)

> Reconciled on `2026-12-29` with the v2 FastAPI codebase (`PROJECT_BRIEF.md`, `session.py`, `tools.py`, `server.py`, `static/sw.js`).

## Hard Constraints
- **Budget:** Strictly FREE-tier tools/APIs only. Do not suggest paid plans unless explicitly asked.
- **Languages:** Must support **Telugu (`te-IN`)**, **English (`en-IN`)**, and code-mixed speech (**Tenglish**); Hindi (`hi-IN`) is a cut-first stretch item.
- **Audio Transport:** **Browser-based only** (`MediaRecorder` + `fetch`/`ReadableStream` SSE sentence-by-sentence audio playback) with an always-available **text-input fallback** (`POST /api/text`) and offline mock mode (`MOCK=1`).
- **Secrets & Security:** API keys stay **only in `.env` on the backend** (never in frontend HTML/JS or git). `OFFICIAL_CODE` fails closed (`503`) if unset; `X-Session-Token` gates session endpoints; `X-Official-Code` gates `/api/reports` and status updates.
- **Privacy (Vaayu):** Never collect Aadhaar or bank details; disclose Sarvam AI, Google, and Groq on consent screen; delete raw audio temp files in `finally:`; never persist citizen transcripts to `sessions.json`.

## App Delivery Platform
- **Official Rules:** Allow a **mobile app, web app, or chatbot** (Phase 2 requires 1–4 slides, Public/Unlisted YouTube demo, and GitHub repo; live URL is optional, no APK required).
- **Chosen Build Path (Root Codebase):** **Mobile-first Web App / PWA** built on the existing root FastAPI + plain HTML/CSS/JS starter (`server.py`, `static/index.html`).
  - *Note:* `Toofan_Mitra_Project_Plan.docx` originally described an Android APK; if an installable Android APK is still desired after the web flow + dashboard + offline mode are solid, wrap the mobile-first web app in an Android WebView/TWA rather than rewriting the backend.

## Discarded / Not Used in v1
- **Twilio Phone Streaming:** Discarded (failed in testing; not needed for Vaayu v1). Phone line / IVR for basic phones is kept strictly in **Future Scope**.
- **`live.py` / Custom ngrok Script:** Not present in repo. Run locally on `localhost:8000` for demo/recording, or optionally deploy/tunnel only if a live URL is needed for Phase 2.
- **Legacy `voice-template/` Subfolder:** Earlier Dec 24 draft (`config/prompt.py`, `config/tools.py`, `data/records.json`). Do not edit; use the root codebase instead.

## Chosen Stack (Root Codebase)
- **Backend:** **FastAPI (Python)** (`server.py`, `session.py`, `llm.py`, `speech.py`, `tools.py`) running on `localhost:8000` via single-worker `uvicorn server:app --port 8000` (`requirements.txt`).
- **Frontend & PWA:** **Plain HTML + vanilla CSS/JS** (`static/index.html`, no build step) + Service Worker (`static/sw.js`) precaching `/`, `/static/index.html`, `/api/rules`, and offline safety audio (`static/audio/safety_guide_*.wav`), plus `localStorage` offline queue synced via `POST /api/reports/sync`.
- **State / Storage:** Separate atomic JSON stores — `mock_data.json` (reports only, resettable via `scripts/reset_demo_data.py`), `sessions.json` (server-owned 6-state machine without raw transcripts), and `relief_rules.json` (static 9-sector rules & offline FAQs).
- **Prompt & Tools:** `system_prompt.txt` (plain text) and `tools.py` (`@register_tool` decorator; `create_damage_report` and `update_report_status_official` excluded from `TOOL_SCHEMAS`).

## Free-Tier API Choices
### Speech-to-Text (STT) & Text-to-Speech (TTS)
- **Primary STT:** Sarvam AI **`saaras:v4`** (`POST /speech-to-text`, `mode=transcribe`, forced `language_code`, `<= 50` keyterms, temp file deleted in `finally:`).
- **Optional Alternate STT (Implemented in `speech.py`):** Deepgram **`nova-3`** (used only if `DEEPGRAM_API_KEY` is set; marked `VERIFY`).
- **Primary TTS:** Sarvam AI **`bulbul:v3`** (`te-IN: priya` verified; `en-IN` and `hi-IN` speakers from `.env`, marked `VERIFY`). On failure returns `audio_base64: null`.
- **Last-Resort Browser Fallback:** `window.speechSynthesis` and text-input box (`POST /api/text`).

### LLM & Reasoning (Env-Driven Fallback Chain in `llm.py`)
No provider or model is hardcoded in `llm.py`; configure via `LLM_CHAIN` in `.env`:
1. **Primary (`p1`):** Google Gemini **`gemini-helium`** (`thinkingLevel: "minimal"`, verified via `ListModels` + tool-call probe).
2. **Backup 1 (`p2`):** Google Gemini **`gemini-3.1-flash-lite`**.
3. **Backup 2 (`p3`):** Google Gemini **`gemini-3.5-flash-lite`**.
4. **Last Resort (`p4`):** Groq **`openai/gpt-oss-120b`** (~100 req/day free tier — backup only).
5. **Optional (`p5`):** OpenRouter `:free` (**VERIFY** active model ID & daily quota if added).
