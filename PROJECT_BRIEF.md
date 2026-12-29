# PROJECT BRIEF — Vaayu (వాయు)

## Product
- **Name:** Vaayu (వాయు)
- **Purpose:** Voice-first, mobile-first web app for post-cyclone damage intake and checked relief guidance in coastal Andhra Pradesh.
- **Department:** Department #16 (Revenue) — marked `VERIFY` until officially confirmed at kickoff.
- **Scope Boundary:** Pre-claim citizen intake and guidance tool only — **not** an official claim approval system.

## Languages
- **Required:** Telugu (`te-IN`) and English (`en-IN`).
- **Stretch (cut-first if behind at 6 PM):** Hindi (`hi-IN`).
- **Mixed Speech:** Tenglish accepted and tested separately.

## Stack & Files
- **Stack:** FastAPI (Python), plain HTML/CSS/JS with zero build step, single `uvicorn` worker.
- **Secrets:** API keys stay on the server only (`.env` ignored by git; `.env.example` holds placeholders only).
- **Root Files:** `PROJECT_BRIEF.md`, `relief_rules.json`, `mock_data.json` (reports only), `sessions.json` (session state only), `session.py`, `tools.py`, `llm.py`, `speech.py`, `server.py`, `system_prompt.txt`, `static/index.html`, `static/sw.js`, `static/audio/`, `scripts/make_safety_audio.py`, `tests/test_template.py`.

## Fixed 9 Sectors
1. `agriculture` — Agriculture
2. `aquaculture` — Aquaculture
3. `fisheries` — Fisheries
4. `livestock` — Livestock
5. `housing` — Housing
6. `water_supply` — Water Supply
7. `roads_infra` — Roads & Infrastructure
8. `electricity_comm` — Electricity & Communication
9. `health_relief` — Health & Relief

## Readback & Confirmation State Machine (Server-Owned)
- **States:** `language_chosen`, `sector_open`, `intake`, `readback_pending`, `readback_sent`, `confirmed`.
- `readback_sent` is set **only** when the frontend calls `POST /api/readback/ack` with the matching `readback_version` after the readback is shown on screen — never when the text is generated.
- A TTS failure means `"text shown"`, not `"heard"`.
- **Confirmation Rules:**
  - Accepted **only** on the turn directly after `readback_sent`.
  - Spoken confirm: whole-utterance match (max 3 words) of `yes`, `correct`, `అవును`, `సరే`, `हाँ`, `हां`, `ठीक है`. **`"ok"` is NOT a confirm word.**
  - UI confirm: `POST /api/reports/confirm` with matching `readback_version`.
  - Deny words (whole words only): `no`, `కాదు`, `नहीं`. (`"know"`, `"now"`, `"yesterday"` must never match.)
  - Corrections (e.g. `"No, Duvvada"`): server updates only the named field (via `locality_aliases`), rebuilds readback with a new `readback_version`, and sets `readback_pending`.
  - Anything else cancels confirmation and returns to `intake`.
  - **Only the server decides readback and confirmation — never the LLM.**
- **Save Rules:** The server saves **only** the fields stored in the session; it rejects any `create_damage_report` call where the LLM passes field arguments differing from stored readback fields.

## Speech, Access & Privacy Rules
- **STT:** Sarvam `saaras:v4`, `language_code` forced to the chosen language on every turn, curated `keyterms` (≤ 50). Raw audio temp file deleted immediately in a `finally` block. Transcripts are never logged.
- **STT Fallback:** Deepgram `nova-3`, used **only** if `DEEPGRAM_API_KEY` is set; shown in UI as `VERIFY` until a live test passes.
- **TTS:** Sarvam `bulbul:v3` (`te-IN`: `priya` verified; `en-IN` and `hi-IN` marked `VERIFY` until live check). Default gender female via `.env`. On failure return `audio_base64: null` and still show text.
- **Access:** `ACCESS_CODE` in `.env`. When set, every `/api` route requires `X-Access-Code`. Blank on localhost.
- **Official Dashboard:** Official code typed at login (`POST /api/official/login`), checked against `OFFICIAL_CODE` in `.env` on the server (never in `index.html`). Labelled `"demo access"`.
- **Privacy:** Aadhaar and bank details are never requested. Raw audio is deleted right after transcription. Transcripts are not logged. Consent screen states this explicitly.
- **Relief Text:** `"may be eligible"` wording only. Never promise amounts or dates. Crop loss directs to `155251`. Immediate danger directs to `112` or `1070`.
- **Unlisted Localities:** Accepted and flagged `unlisted_locality: true` — never rejected.
