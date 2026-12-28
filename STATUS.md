# Project Status — Toofan Mitra (AGENTRON 2026)

> Last updated: `2026-12-28`

## Current Phase
Pre-hackathon final prep (Hackathon starts tomorrow, **Dec 29, 2026**).

## Done
- Synced official rules (`Vignan_Vizag_VoiceAI_Hackathon_Rules_Phase1_Phase2.docx` → `event_rules.md`)
- Synced project plan (`Toofan_Mitra_Project_Plan.docx` → `idea.md`)
- Reconciled all workspace docs (`AGENTS.md`, `tech_decisions.md`, `api_notes.md`, `template_notes.md`, `README.md`, `STATUS.md`): removed stale Twilio/`live.py`/`voice-template/` references, documented Deepgram `nova-3` fallback and tested `bulbul:v4-flash` speaker (`kavitha_te_conversation`), and aligned on the root FastAPI mobile-first web app path
- Built root browser voice-agent starter (`server.py`, `llm.py`, `speech.py`, `tools.py`, `static/index.html`, `tests/test_template.py`) with `MOCK=1` offline mode, SSE sentence streaming, and env-driven LLM fallback chain
- Verified Sarvam AI (`saaras:v4`, `bulbul:v3` / `shubh`, `bulbul:v4-flash` / `kavitha_te_conversation`) and generated test audio (`bulbul_v3.wav`, `bulbul_v4-flash.wav`)
- Verified Gemini `ListModels` + tool calling (`gemini-helium` with `thinkingLevel: minimal`, `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`)

## Open Decisions Before Kickoff (Dec 29)
1. **Exact AP Govt Department Name:** Pick the exact department from the official 37-department list for the Phase 1 form.
2. **Optional Android APK Wrap:** Build mobile-first web app on the root FastAPI starter first; only wrap as an Android WebView/TWA APK if time remains after core demo + dashboard + offline sync work.

## Keys & Environment Checklist
- [x] **`.env` excluded in `.gitignore`** (verified; never track or log `.env`)
- [x] **Tests passing:** `python -m pytest -v tests/test_template.py` (6/6 passed)
- [x] **Workspace cleaned:** removed duplicate `venv/` and legacy `voice-template/`; ignored `.vscode/`, `*.wav`, and `sarvamai_models_overview.py`
- [ ] **Live Telugu end-to-end turn:** run `uvicorn server:app --port 8000` and test a full Telugu turn (check `[LATENCY]` log)
- [ ] **Tests passing:** `python -m pytest -v tests/test_template.py`
- [ ] **Backup laptop ready** + Windows `speechSynthesis` `te-IN` voice check

## Phase 1 Deliverables (Due Dec 29, 4:00 PM HARD CUTOFF)
- [ ] **Team Identity Info** (Team ID, Team Name, Lead, Email, WhatsApp, Member Names & Roll Numbers)
- [ ] **Problem Statement** (<= 200 words, citizen pain point only, NO tech mentioned)
- [ ] **Proposed Solution** (<= 200 words, Telugu/English voice workflow)
- [ ] **Impact & Planned Tech Stack** + optional 20–25 word one-liner
- [ ] **Phase 1 Pitch Deck** (Strictly **1–4 slides**, **PDF only**, **<= 1 MB**)

## Phase 2 Deliverables (Due Dec 30, 11:00 AM HARD CUTOFF)
- [ ] **Working Prototype** (Toofan Mitra: Telugu/English voice flow, Agriculture + 8 sector modules, damage slip + Report ID, offline capture/sync, Official Dashboard)
- [ ] **Final Pitch Deck** (Strictly **1–4 slides**, `.PPT`/`.PPTX`/`.PDF`, **<= 2 MB**)
- [ ] **YouTube Demo Video** (Public or Unlisted, **team voiceover**, English subtitles)
- [ ] **Public GitHub Repository Link** (verified accessible)
- [ ] **Optional Live Demo URL** (or optional Android WebView APK)
- [ ] **3-Minute Main Stage Rehearsal** (30s Problem / 30s Solution / 90s Live Demo / 30s Impact)

## Team Roles
- **Member 1 (Mahtab):** Backend, FastAPI, LLM fallback chain, tool/dashboard architecture
- **Member 2:** Voice UX, Sarvam STT/TTS tuning, frontend / offline capture
- **Member 3:** Relief rules data, 9 sector templates, Telugu/English testing
- **Member 4:** Phase 1 & Phase 2 1–4 slide deck, YouTube demo video, pitch timing
