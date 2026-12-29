# Voice Agent Architecture — Root Starter to Vaayu

> Reconciled on `2026-12-29` to reflect the active v2 codebase (`server.py`, `session.py`, `llm.py`, `speech.py`, `tools.py`, `relief_rules.json`, `system_prompt.txt`, `mock_data.json`, `static/index.html`, `static/sw.js`).

## Core Voice Loop (Built in Root)
1. **Capture:** User taps Speak in `static/index.html` (`MediaRecorder`, echo-safe mic pause/resume during TTS).
2. **STT:** Audio clip sent to FastAPI (`server.py`) → Sarvam **`saaras:v4`** (forced `language_code`, `<= 50` keyterms, temp file deleted in `finally:`).
3. **Agent Brain & State Machine:** Transcript + in-memory capped history (`MAX_HISTORY = 14`, never persisted to `sessions.json`) + `system_prompt.txt` + `TOOL_SCHEMAS` sent through `llm.run_with_fallback()` (7s default per-provider timeout). Server state machine (`session.py`) owns readback (`POST /api/readback/ack`), verbatim readback speech override, and report submission (`create_damage_report` is server-only).
4. **Action (Agentic Step):** Registered citizen tools (`set_language`, `open_sector`, `fill_complaint_fields`, `prompt_photo_upload`, `get_relief_guidance`) run via `tools.execute_tool()` against `relief_rules.json` and `sessions.json`; confirmed reports save atomically to `mock_data.json`.
5. **Sentence-by-Sentence SSE TTS:** `server.py` splits the reply on sentence boundaries (`llm.split_sentences`), synthesizes sentence 1 immediately via Sarvam **`bulbul:v3`**, and streams SSE events over `fetch` + `ReadableStream`.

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

## Adapting the Root Starter for Vaayu (వాయు)
Keep the core audio/SSE/fallback loop untouched and customize these 4 files:
1. **`system_prompt.txt`** — Add Vaayu's Telugu/English cyclone-intake persona, one-question-at-a-time flow, readback confirmation, and safety guardrails (`155251`, `112`/`1070`, "may be eligible", no Aadhaar/bank details, consent).
2. **`tools.py`** — Replace the demo `save_note`/`lookup_record` tools with Vaayu domain tools (e.g., `create_damage_report`, `get_relief_guidance`, `list_reports`, `update_report_status`).
3. **`mock_data.json`** — Seed realistic AP coastal village/sector sample reports and checked relief rules (starting with Agriculture + the other 8 sectors).
4. **`static/index.html`** — Add the language + 9-sector picker (with picture buttons), damage slip + Report ID card, **My Reports** view, **Official Dashboard** tab (grouped by village/sector with `Received` / `Under review` / `Closed` status updates), and browser offline capture + reconnect sync queue.
