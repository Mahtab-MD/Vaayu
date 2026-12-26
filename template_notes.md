# Voice Agent Template Architecture

## Core Loop (Swap prompt/tools/data/UI labels on hackathon day)
1. **Capture:** User taps "Talk" (or speaks with **Voice Activity Detection**) in the browser (`MediaRecorder`).
2. **STT:** Audio sent to FastAPI backend → Sarvam **`saaras:v4`** (for Telugu/Hindi/English/mixed) or backup STT.
3. **Agent Brain:** Transcript + capped conversation history + System Prompt + Tool Definitions sent to LLM (**Gemini primary** → **Groq backup** → **Provider 3 fallback**).
4. **Action (Agentic Step):** If LLM returns a tool call → execute local Python function (e.g., lookup/save in `data/records.json`) → return result to LLM for the final short spoken response.
5. **TTS:** Final short text response (1–2 sentences max) sent to Sarvam **`bulbul:v4-flash`** (or **`bulbul:v3`**) → browser plays audio.

## Built-in Must-Haves (and Target Upgrades)
- **UI States:** Clear visual badge for `Idle` / `Listening...` / `Thinking...` / `Speaking...`.
- **Voice Activity Detection (VAD):** Auto-stop recording when the user stops talking (silence threshold + max clip cap of ~30s for Sarvam REST) so conversations feel natural without extra clicks.
- **Sentence-by-Sentence TTS:** Split the agent's reply on sentence boundaries and synthesize/speak the **first sentence immediately** while the remaining sentence(s) are generated in parallel to cut perceived latency.
- **Real Barge-In by Voice:** Monitor mic energy while `Speaking...` (with echo cancellation enabled); when sustained user speech is detected, immediately pause playback, abort active `fetch` via `AbortController`, and switch back to `Listening...`. *(Button click interruption is already the fallback.)*
- **Text-Input Fallback:** Always-accessible chat input box that skips STT and hits `/api/text` directly (saves the demo if venue mic/Wi-Fi acts up).
- **Action Log Panel:** Live side panel showing every tool call (`tool_name`, `arguments`, `result`) and live database state so judges see real agentic action.

## Error Handling Rules
- **Empty STT result:** Do not send an empty string to the LLM. Respond briefly in UI/voice ("I couldn't catch that, please try again.") and return cleanly to `Idle`.
- **HTTP `429` (rate limit):** Immediately step down the **Fallback Chain** (Gemini primary → Groq backup → Provider 3 / backup key). Show a subtle status note in the log; never crash or leave the UI stuck on `Thinking...`.
- **Timeout / Network drop:** Apply request timeouts (`AbortController` on frontend, SDK/HTTP timeouts on backend). Surface a clear error banner with a retry hint and keep the **text-input box** ready.
- **TTS failure:** Return `audio_base64: null` instead of HTTP `500` so the transcript still renders and `speechSynthesis` can attempt last-resort fallback (if a voice exists for the language).

## Two Audio Paths (Shared Brain & Tools)
- **Browser path (main):** `MediaRecorder` / AudioWorklet mic capture + sentence-by-sentence TTS playback + voice barge-in + text fallback.
- **Twilio phone path (second):** Media Streams over **`wss://<ngrok-domain>/ws/twilio`**, converting Twilio's 8 kHz mu-law audio to/from 16 kHz PCM for STT/TTS. Both browser and phone share the **exact same LLM brain, prompt, and tools**.
- **Live link:** public HTTPS link via **`ngrok` (`python live.py`)** protected by `ACCESS_CODE`.

## What Changes Per Problem Statement
- **Mostly edit:** `config/prompt.py`, `config/tools.py`, and `data/records.json` (plus light UI text/labels in `static/index.html` for the chosen problem statement). Do not rewrite the core audio loop unless the PS requires it.
