# Project Status — Vaayu (AGENTRON 2026)

> Last updated: `2026-12-29`

## Current Phase
Hackathon Day 1 (**Dec 29, 2026**) — v2 prototype & security/demo audit fixes complete.

## Done
- Locked v2 specification in `PROJECT_BRIEF.md` and generated unified Word document (`Toofan_Mitra_Project_Document.docx`)
- Built full v2 Vaayu prototype (`server.py`, `session.py`, `tools.py`, `llm.py`, `speech.py`, `relief_rules.json`, `mock_data.json`, `system_prompt.txt`, `static/index.html`, `static/sw.js`, `static/audio/`, `scripts/make_safety_audio.py`, `scripts/reset_demo_data.py`)
- Implemented all 9 fixed damage sectors, server-owned 6-state readback/confirmation gate (`POST /api/readback/ack`), verbatim readback TTS override, owner + tenant CCRC relief guidance, `X-Session-Token` & `X-Official-Code` gating, memory-only transcript history, and tap-based Offline FAQ + local sync queue
- Verified Sarvam AI (`saaras:v4`, `bulbul:v3` / `priya` for `te-IN`; `en-IN`/`hi-IN` marked `VERIFY`) and Gemini `ListModels` + tool calling
- Offline test suite passing (`tests/test_template.py`: 39/39 passed, zero paid API calls)

## Open Decisions Before Kickoff (Dec 29)
1. **Exact AP Govt Department Name:** Pick the exact department from the official 37-department list for the Phase 1 form.
2. **Optional Android APK Wrap:** Build mobile-first web app on the root FastAPI starter first; only wrap as an Android WebView/TWA APK if time remains after core demo + dashboard + offline sync work.

## Keys & Environment Checklist
- [x] **`.env` excluded in `.gitignore`** (verified; never track or log `.env`)
- [x] **Tests passing:** `.\.venv\Scripts\python.exe -m pytest -v tests/test_template.py` (39/39 passed)
- [x] **Demo reset script ready:** `.\.venv\Scripts\python.exe scripts\reset_demo_data.py`
- [ ] **Live Telugu end-to-end turn:** run `uvicorn server:app --port 8000` and test a full Telugu turn + live `LLM_CHAIN` providers
- [ ] **Backup laptop ready** + Windows `speechSynthesis` `te-IN` voice check

## Phase 1 Deliverables (Due Dec 29, 4:00 PM HARD CUTOFF)
- [ ] **Team Identity Info** (Team ID, Team Name, Lead, Email, WhatsApp, Member Names & Roll Numbers)
- [ ] **Problem Statement** (<= 200 words, citizen pain point only, NO tech mentioned)
- [ ] **Proposed Solution** (<= 200 words, Telugu/English voice workflow)
- [ ] **Impact & Planned Tech Stack** + optional 20–25 word one-liner
- [ ] **Phase 1 Pitch Deck** (Strictly **1–4 slides**, **PDF only**, **<= 1 MB**)

## Phase 2 Deliverables (Due Dec 30, 11:00 AM HARD CUTOFF)
- [ ] **Working Prototype** (Vaayu: Telugu/English voice flow, Agriculture + 8 sector modules, damage slip + Report ID, offline capture/sync, Official Dashboard)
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
