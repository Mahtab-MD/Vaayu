# API Notes (Free Tier Reference — Verified Docs)

> Source checked: `https://docs.sarvam.ai/api/llms.txt`, `getting-started/models.md`, `speech-to-text/overview.md`, `speech-to-text/rest-api.md`, `text-to-speech/how-to/change-the-speaker-voice.md`, `text-to-speech/how-to/set-the-language.md`, `text-to-speech/voices.md`, and `getting-started/models/deprecated-models/llms.txt`.  
> Anything not directly verified is marked **`VERIFY`**.

---

## 1. Sarvam AI (Telugu / Indic Speech)

- **Base URL:** `https://api.sarvam.ai`
- **Auth Header:** `api-subscription-key: <SARVAM_API_KEY>`
- **Python SDK:** `sarvamai` (`SarvamAI(api_subscription_key=...)`) — note: December 2026 Telugu/Kannada/Tamil voices require `sarvamai >= 0.1.53` (`VERIFY` installed version in venv).
- **Deprecation note:** **Saarika** (`saarika:v2.5` / old `saarika:v2`) is listed under **Deprecated models**. Always use **`saaras:v4`** for STT. **Bulbul v1** is obsolete; use **`bulbul:v4-flash`** (current, recommended) or **`bulbul:v3`** (still supported, 37 classic named speakers).

### Speech-to-Text (`saaras:v4`) — Telugu (`te-IN`) Supported
- **REST Endpoint:** `POST https://api.sarvam.ai/speech-to-text` (`multipart/form-data`, best for clips **≤ 30 seconds**)
- **Other APIs:** Realtime streaming (for live voice agents / VAD timing), Batch API (up to 2 hours, 20 files/job), legacy WebSocket streaming.
- **Current Model:** `saaras:v4` (current default; `saaras:v3` is legacy).
- **Parameters:**
  - `file` *(required)*: audio file object (e.g., `.wav`, `.webm`, `.mp3`, `.ogg`, `.m4a`).
  - `model`: `"saaras:v4"` (always pass explicitly).
  - `mode`: `"transcribe"` *(default)*, `"translate"`, `"verbatim"`, `"translit"`, or `"codemix"`.
  - `language_code` *(optional)*: BCP-47 code (`te-IN`, `hi-IN`, `en-IN`, etc.).
  - `keyterms` *(optional, `saaras:v4` only)*: list of up to 50 terms to bias recognition for names/brands/domain words.

### Text-to-Speech (`bulbul:v4-flash` / `bulbul:v3`) — Telugu (`te-IN`) Supported
- **Endpoints:**
  - REST: `POST https://api.sarvam.ai/text-to-speech` (JSON, up to **2,500 chars**, returns `audios` array with base64 WAV)
  - HTTP Stream: `POST https://api.sarvam.ai/text-to-speech/stream` (up to **3,500 chars**, raw chunked audio)
  - WebSocket: `GET /text-to-speech/ws` (up to **2,500 chars**/message; `target_language_code` in `configure` message on Python SDK)
- **Models:**
  - **`bulbul:v4-flash`** *(current, recommended)* — 200+ persona voices, default speaker `shubh_enhi_ads`
  - **`bulbul:v3`** *(still supported)* — 37 classic named speakers, default speaker `shubh`
- **Core Parameters (REST / SDK):**
  - `text` *(required)*: text string to synthesize (write Indic words in native script for natural pronunciation).
  - `language_code` *(required)*: `te-IN`, `hi-IN`, `en-IN`, `ta-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `bn-IN`, `gu-IN`, `pa-IN`, `od-IN`.
  - `model`: `"bulbul:v4-flash"` or `"bulbul:v3"`.
  - `speaker`: lowercase, case-sensitive. Speaker sets are **not** interchangeable between v3 and v4-flash (mismatch returns HTTP `400` listing valid speakers).
  - `pace`: `0.5` to `2.0` (default `1.0`).
  - `pitch`: `-0.5` to `0.5` (default `0.0`).
  - `loudness`: `0.1` to `2.5` (default `1.0`).
  - `temperature`: `0.01` to `1.0` (default `0.6`).
  - `enable_preprocessing`: boolean (normalizes numbers, dates, currencies, mixed-script text).
  - `dict_id` *(optional)*: custom pronunciation dictionary ID.
- **Verified Telugu (`te-IN`) Speakers:**
  - **`bulbul:v3` (verified from docs):** Male: `shubh`, `ratan` · Female: `neha`, `priya` *(docs also highlight `ishita` as a top cross-language female pick)*
  - **`bulbul:v4-flash`:** docs show persona format `<name>_<language>_<style>` (examples verified in docs: `simran_en_customer`, `kavya_hi_conversational`, `ishita_hi_ads`). Exact Telugu-specific `bulbul:v4-flash` persona IDs are **VERIFY** (check Sarvam Playground/Voices catalog or trigger a test `400` response listing valid speakers for `bulbul:v4-flash`; test with `test_keys.py`!).

### Real Working Request Format (Copied from `voice-template/server.py`)
```python
from sarvamai import SarvamAI

sarvam_client = SarvamAI(api_subscription_key=os.getenv("SARVAM_API_KEY"))

# STT (saaras:v4)
stt_kwargs = {"model": "saaras:v4", "mode": "transcribe"}
if language_code and language_code != "unknown" and language_code in SUPPORTED_LANGS:
    stt_kwargs["language_code"] = language_code
with open(tmp_path, "rb") as audio_file:
    stt_response = sarvam_client.speech_to_text.transcribe(file=audio_file, **stt_kwargs)

# TTS (bulbul:v4-flash)
response = sarvam_client.text_to_speech.convert(
    text=text,
    language_code=lang,
    model=os.getenv("SARVAM_TTS_MODEL", "bulbul:v4-flash"),
    speaker=os.getenv("SARVAM_TTS_SPEAKER", "simran_en_customer"),
    pace=1.05,
)
audio_base64 = response.audios[0]
```
*(Note: `simran_en_customer` is currently in `voice-template/.env.example` — **VERIFY** Telugu pronunciation quality in `test_keys.py`, or switch to a verified `bulbul:v3` Telugu speaker like `priya` / `shubh` or a verified Telugu `bulbul:v4-flash` persona ID.)*

---

## 2. LLM Brain (Primary, Backup & Fallback Chain)

### Primary & Gemini Backups — Verified Live via `ListModels` + Tool-Calling Probe
- **Endpoint pattern:** `POST https://generativelanguage.googleapis.com/v1beta/models/<MODEL_ID>:generateContent`
- **Auth Header:** `x-goog-api-key: <GEMINI_API_KEY>` *(preferred over query string so keys don't end up in logs/URLs)*
- **Confirmed active IDs (verified `2026-12-26` via `ListModels` + live `functionCall` test):**

| Role | Model ID | `ListModels` | Tool Calling | Thinking Setting | Live Probe Latency |
|---|---|---|---|---|---|
| **Primary** | **`gemini-helium`** | FOUND (`1M` in / `65k` out, `thinking=True`) | **CONFIRMED** (`save_record`) | **`thinkingLevel: "minimal"`** *(REST: `generationConfig.thinkingConfig.thinkingLevel`)* | **`3,539 ms`** *(1st try hit `HTTP 503` — keep fallback active!)* |
| **Backup 1** | **`gemini-3.1-flash-lite`** | FOUND (`1M` in / `65k` out, `thinking=True`) | **CONFIRMED** (`save_record`) | `minimal` supported (per docs) | **`1,502 ms`** |
| **Backup 2** | **`gemini-3.5-flash-lite`** | FOUND (`1M` in / `65k` out, `thinking=True`) | **CONFIRMED** (`save_record`) | `minimal` (default per docs) | **`961 ms`** |

- **Thinking config note:** Official Gemini thinking docs list `minimal` for `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.6-flash`, and `gemini-3-flash-preview` (and note not supported on `gemini-4-*` models). In our live test on the **`gemini-helium`** alias, `thinkingLevel: "minimal"` succeeded in `3,539 ms` (`thoughtsTokenCount=None`) while omitting config or passing `"low"` timed out at `25s` — **`VERIFY`** stability under sustained multi-turn voice load before demo day.

### Last Resort (Provider 4): Groq (Free Tier — ~100 req/day!)
- **Base URL:** `https://api.groq.com/openai/v1` (OpenAI-compatible; **send a standard `User-Agent` header** because Cloudflare blocks default Python `urllib` UA with HTTP `403`).
- **Auth Header:** `Authorization: Bearer <GROQ_API_KEY>`
- **Rate-limit warning:** Free tier observed at **~100 requests/day** for **`openai/gpt-oss-120b`** (and tight daily/minute limits for Whisper STT) — **`VERIFY`** exact current limits in Groq Console (`Settings > Limits`) on your account. Because of the low daily cap, Groq is **LAST-RESORT BACKUP ONLY**.
- **Chat / Tool Calling:** `POST /chat/completions` (`openai/gpt-oss-120b`).
- **Backup STT:** `POST /audio/transcriptions` (`whisper-large-v3-turbo` — **`VERIFY`** daily cap).

### Final Emergency Fallback (Provider 5): OpenRouter (`:free`)
- **Base URL:** `https://openrouter.ai/api/v1` — **`VERIFY`** (no OpenRouter key probed in this repo; verify active `:free` model ID with tool-calling support and current daily cap — historically ~50 RPD without credits).

### Fallback Chain (Voice Turns)
1. **Primary:** `gemini-helium` (`thinkingLevel: "minimal"`)
2. **On `HTTP 429` / `503` / timeout → Backup 1:** `gemini-3.1-flash-lite`
3. **On `HTTP 429` / `503` / timeout → Backup 2:** `gemini-3.5-flash-lite`
4. **On `HTTP 429` / `503` / timeout → Last Resort:** Groq `openai/gpt-oss-120b` (~100 RPD)
5. **On `HTTP 429` / `503` / timeout → Final Fallback:** OpenRouter `:free` (**`VERIFY`**)
6. If all providers fail, return a clear spoken/UI error message and keep the **text-input box** usable — never silently hang or crash.

---

## 3. Browser Audio (Last-Resort Backup Only)

- **Mic Capture:** `navigator.mediaDevices.getUserMedia({ audio: true })` + `MediaRecorder` API (primary capture for sending clips to Sarvam STT).
- **Last-Resort Fallback STT:** `window.SpeechRecognition || window.webkitSpeechRecognition`
  - **Requires internet in Chrome** (sends audio to Google's servers — **not offline**).
  - **Not instant** — noticeable start/end latency and weaker on Telugu/Tenglish code-mixing.
  - **Test first** on the actual demo laptop and Wi-Fi before relying on it.
- **Last-Resort Fallback TTS:** `window.speechSynthesis.speak(new SpeechSynthesisUtterance(text))`
  - **May lack a Telugu voice on Windows** (often silently skips or reads Telugu script poorly/blank if no `te-IN` OS voice pack is installed).
  - **Test first** by checking `speechSynthesis.getVoices()` for `te-IN` on the demo laptop before the hackathon.

---

## 4. Twilio (Second Path — Phone Calls & Media Streams)
- **Auth:** `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` in `.env` (never committed).
- **Media Streams:** TwiML `<Connect><Stream url="wss://<ngrok-domain>/ws/twilio">` (check `connected`, `start`, `media`, `stop`, and `clear` events for barge-in).
- **Audio format:** 8 kHz mu-law (no WAV header) — convert to 16 kHz 16-bit PCM for STT and back to 8 kHz mu-law for Twilio playback.
- **Trial limits:** limited minutes, can only call verified numbers. **`VERIFY`** whether two-way Media Streams work on each teammate's trial account.

---

## 5. ngrok (Live HTTPS Link)
- **Setup:** Free ngrok account; run `ngrok config add-authtoken <token>` once locally (never paste tokens in chat).
- **Command:** `ngrok http 8000` (managed by `live.py`, which reads the HTTPS tunnel URL from `http://127.0.0.1:4040/api/tunnels`).
- **Browser warning page:** Free ngrok shows a `"Visit Site"` interstitial on first visit; send header `ngrok-skip-browser-warning` on `fetch` calls.
- **Security:** Require `ACCESS_CODE` from `.env` on the public link and API/WebSocket calls so strangers cannot spend your API keys.
