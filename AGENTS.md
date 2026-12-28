# AGENTRON 2026 — Agent Instructions

## Project Context
- **Hackathon:** Vignan Vizag Voice AI Hackathon / AGENTRON 2026 (Dec 29–30, 2026). See `event_rules.md`.
- **Project:** **Toofan Mitra (తుఫాను మిత్ర)** — Telugu + English voice app for post-cyclone recovery in Andhra Pradesh. See `idea.md`.
- **Languages:** Telugu (`te-IN`), English (`en-IN`), and Tenglish/code-mixed speech (Hindi `hi-IN` also supported by starter).
- **Existing Starter Codebase (root folder):** Python FastAPI (`server.py`, `llm.py`, `speech.py`, `tools.py`, `system_prompt.txt`, `mock_data.json`) + plain HTML/CSS/JS (`static/index.html`, no build step) + Sarvam AI (`saaras:v4` STT, `bulbul:v3` / `bulbul:v4-flash` TTS) + env-driven Gemini/Groq fallback chain. *(Legacy `voice-template/` subfolder is an earlier Dec 24 draft; keep root as the active codebase unless pivoting to Android.)*
- **Platform Note (DECISION NEEDED):** `Toofan_Mitra_Project_Plan.docx` describes an Android APK, while the root starter is a FastAPI browser web app (both mobile apps and web apps are permitted by the official rules). Confirm with the user whether to build a mobile-first web app/PWA on top of the root FastAPI starter, wrap it in Android WebView/TWA, or build a native Android app.

## Non-Negotiable Rules
- **Secrets:** API keys stay in `.env` on the server only. Never print, log, or commit `.env`.
- **Tests:** Never call paid or rate-limited APIs in automated tests (`python -m pytest -v tests/test_template.py`).
- **Errors:** Show every error on screen in plain language; never fail silently. Always keep the text-input fallback working.
- **Safety & Privacy (Toofan Mitra):** Never collect Aadhaar or bank details; request consent before recording; use "may be eligible" phrasing (never promise payout amounts/dates); route crop loss to `155251` and emergencies to `112` / `1070`; mark saved reports as not an official claim.
- **After every step:** Run tests, check server logs, commit cleanly, and update `STATUS.md`. Never invent API parameters; mark unverified details `VERIFY`.

## Official Deadlines & Targets (Dec 29–30, 2026)
- **Phase 1 — Idea Lock (Dec 29, 11:00 AM – 4:00 PM, HARD CUTOFF):**
  - Submit form (Problem <= 200 words with no tech, Solution <= 200 words, Impact & Tech Stack, AP Govt Dept from 37 options) + **1–4 slide PDF (<= 1 MB)**.
  - Target: Lock and submit Phase 1 by **3:00 PM**.
- **Phase 2 — Prototype Build (Dec 29, 4:00 PM – Dec 30, 11:00 AM, HARD CUTOFF):**
  - Submit exact Phase 1 Team ID/Name + **1–4 slide deck (`.PPT`/`.PPTX`/`.PDF`, <= 2 MB)** + **YouTube demo video** (Public/Unlisted, team voiceover + English subtitles) + **accessible GitHub repo** + optional Live Demo URL.
  - Target: Feature freeze by **7:00 AM Dec 30**, YouTube video & deck done by **9:30 AM**, submit by **10:15 AM**.
- **Evaluation & Stage (Dec 30, 12:00 PM – 2:00 PM → Finals):**
  - Top 15 selected from up to 120 teams; Main Stage pitch is **3 mins** (30s Problem / 30s Solution / 90s Live Demo / 30s Impact + Q&A).

If we are behind a target, say so immediately and suggest what to cut.
