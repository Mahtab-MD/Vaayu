# Voice Agent Architecture — Root Starter to Toofan Mitra

> Reconciled on `2026-12-28` to reflect the active root codebase (`server.py`, `llm.py`, `speech.py`, `tools.py`, `system_prompt.txt`, `mock_data.json`, `static/index.html`).

## Core Voice Loop (Already Built in Root)
1. **Capture:** User taps Talk or speaks with **Voice Activity Detection (VAD)** in `static/index.html` (`MediaRecorder`).
2. **STT:** Audio clip sent to FastAPI (`server.py`) → Sarvam **`saaras:v4`** (or optional Deepgram **`nova-3`** with auto-fallback to Sarvam via `speech.py`).
3. **Agent Brain:** Transcript + capped conversation history (`MAX_HISTORY = 12`) + `system_prompt.txt` + `TOOL_SCHEMAS` sent through `llm.run_with_fallback()` (`gemini-helium` → `gemini-3.1-flash-lite` → `gemini-3.5-flash-lite` → Groq).
4. **Action (Agentic Step):** When the LLM emits a tool call, `tools.execute_tool()` runs the registered Python function against `mock_data.json` (atomic writes) and feeds the result back for a short spoken confirmation.
5. **Sentence-by-Sentence SSE TTS:** `server.py` splits the reply on sentence boundaries (`llm.split_sentences`), synthesizes sentence 1 immediately via Sarvam **`bulbul:v3`** / **`bulbul:v4-flash`**, and streams SSE events so playback starts while remaining sentences synthesize.

## Built-In Resilience & UX Features
- **UI States:** Clear status badges for `Idle` / `Listening...` / `Thinking...` / `Speaking...`.
- **Voice Activity Detection (VAD) & Barge-In:** Auto-stops recording on silence and lets the user interrupt playback (`AbortController` + audio stop).
- **Text-Input Fallback:** Always-accessible chat bar hitting `POST /api/text` (skips STT if mic/noise fails).
- **Offline Mock Mode (`MOCK=1`):** Fakes STT, LLM, and TTS while still running real tools against `mock_data.json`.
- **Action Log & Live Data Panel:** Displays every tool call (`tool_name`, `arguments`, `result`) and live JSON records so judges see real agentic execution.

## Error Handling Rules
- **Empty STT result:** Never send empty text to the LLM; inform the user plainly and return to `Idle`.
- **HTTP `429` / `503` / timeout:** Step down `LLM_CHAIN` automatically and log the fallback without crashing or hanging in `Thinking...`.
- **TTS failure:** Return `audio_base64: null` instead of HTTP `500` so the transcript still renders and `window.speechSynthesis` can attempt fallback.

## Adapting the Root Starter for Toofan Mitra (తుఫాను మిత్ర)
Keep the core audio/SSE/fallback loop untouched and customize these 4 files:
1. **`system_prompt.txt`** — Add Toofan Mitra's Telugu/English cyclone-intake persona, one-question-at-a-time flow, readback confirmation, and safety guardrails (`155251`, `112`/`1070`, "may be eligible", no Aadhaar/bank details, consent).
2. **`tools.py`** — Replace the demo `save_note`/`lookup_record` tools with Toofan Mitra domain tools (e.g., `create_damage_report`, `get_relief_guidance`, `list_reports`, `update_report_status`).
3. **`mock_data.json`** — Seed realistic AP coastal village/sector sample reports and checked relief rules (starting with Agriculture + the other 8 sectors).
4. **`static/index.html`** — Add the language + 9-sector picker (with picture buttons), damage slip + Report ID card, **My Reports** view, **Official Dashboard** tab (grouped by village/sector with `Received` / `Under review` / `Closed` status updates), and browser offline capture + reconnect sync queue.
