# Tech Decisions & Constraints

## Hard Constraints
- **Budget:** Strictly FREE tier tools/APIs only. Do not suggest paid plans unless explicitly asked.
- **Languages:** Must support Telugu, Hindi, English, and code-mixed speech (Tenglish/Hinglish).
- **Audio Transport:** Browser-based only (`MediaRecorder` / WebSockets / WebRTC).
- **Network:** Venue wifi is good. Keep the text fallback anyway.
- **Live link:** ngrok, via `live.py`.
- **Secrets & Security:** API keys **only in `.env` on the backend** (never in frontend HTML/JS or git). Confirm `.env` is in **`.gitignore`**, and always provide a placeholder **`.env.example`**.

## Audio Paths
- **Main:** Browser-based microphone/speaker loop (`MediaRecorder` / AudioWorklet / WebSocket).
- **Twilio:** allowed, second path. Call connects (the 3s call length was set on purpose to save credits). Two-way audio stream still to be tested.

## Failed Approaches (DO NOT SUGGEST)
- None currently.

## Chosen Stack (ONE Stack — Keep It Simple)
- **Backend:** **FastAPI (Python)** running locally on **`localhost`** for the demo.
- **Frontend:** **Plain HTML + vanilla JS** (Tailwind via CDN, **no build step**, no React/Next.js) served directly by FastAPI.
- **State / Database:** Local JSON file (`data/records.json`) with atomic writes (avoids external DB outages on venue Wi-Fi).
- **Deployment (Demo):** Run **locally on `localhost`** (`uvicorn server:app --port 8000`) with a backup laptop ready.

## Free-Tier API Choices
### Speech-to-Text (STT) & Text-to-Speech (TTS)
- **Primary (Telugu / Indian Languages):** Sarvam AI (**`saaras:v4`** for STT, **`bulbul:v4-flash`** recommended or **`bulbul:v3`** fallback for TTS).
- **Last-Resort Backups (test first):** Chrome Web Speech API (`SpeechRecognition` needs internet, not instant; `speechSynthesis` may lack a Telugu voice on Windows) or Groq Whisper (`whisper-large-v3-turbo`, tight free-tier daily cap).

### LLM & Reasoning (Brain)
- **Primary:** **Google Gemini API** (AI Studio free tier — exact model IDs verified from your active keys; ask before locking model names).
- **Backup Only:** **Groq API** (Llama 3 / Qwen / `openai/gpt-oss-120b` — ~100 req/day free tier, so backup only!).
- **Third Fallback:** **OpenRouter** (`:free` models) or a secondary verified backup key.
