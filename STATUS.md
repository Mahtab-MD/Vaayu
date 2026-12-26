# Project Status

## Current Phase
Pre-hackathon prep (Dec 24–28, 2026)

## Done
- Created planning & context docs (`tech_decisions.md`, `api_notes.md`, `template_notes.md`, `event_rules.md`, `idea.md`, `STATUS.md`)
- Verified current Sarvam AI docs (`saaras:v4`, `bulbul:v4-flash`, `bulbul:v3`, deprecated Saarika)
- Built starter `voice-template/` skeleton (FastAPI + plain HTML/JS + Sarvam + Groq + tool log + live JSON DB + text fallback)
- Discarded Twilio phone streaming (failed in testing; switched to browser audio)

## In Progress
- Confirming exact Gemini model IDs & valid `bulbul:v4-flash` Telugu speaker ID
- Planning VAD, sentence-by-sentence TTS, real voice barge-in, and Gemini-primary fallback chain

## Keys and quotas checked
- [ ] **Sarvam AI (`SARVAM_API_KEY`)** — verified STT (`saaras:v4`) + TTS (`bulbul:v4-flash` / `bulbul:v3` Telugu speaker) + credits/quota
- [ ] **Google Gemini (`GEMINI_API_KEY`)** — verified exact active model IDs + free-tier RPM/RPD quota (primary brain)
- [ ] **Google Gemini Backup (`GEMINI_API_KEY_BACKUP` / secondary key)** — verified active & separate quota if applicable
- [ ] **Groq (`GROQ_API_KEY`)** — verified ~100 RPD cap & active model ID (`BACKUP ONLY`)
- [ ] **Provider 3 Fallback (e.g., OpenRouter `:free`)** — verified active key & daily cap
- [ ] **Chrome `SpeechRecognition` & Windows `speechSynthesis` (`te-IN` voice)** — tested on demo laptop + backup laptop
- [ ] **`.env` verified in `.gitignore` and `.env.example` committed with placeholders only**

## Team roles
- **Member 1 (Mahtab):** [e.g., Backend, FastAPI, LLM fallback chain, tool integrations]
- **Member 2:** [e.g., Voice UX, Sarvam STT/TTS tuning, VAD / barge-in, frontend]
- **Member 3:** [e.g., Domain logic, mock data, prompt tuning, testing on backup laptop]
- **Member 4:** [e.g., Demo script, pitch slides, Action Log storytelling, timing]

## Deliverables
- [ ] **Architecture diagram** — Owner: [TBD]
- [ ] **End-to-end demo** — Owner: [TBD]
- [ ] **Backup video** — Owner: [TBD]
- [ ] **Demo deck** — Owner: [TBD]
- [ ] **Repo and README** — Owner: [TBD]
- [ ] **Submission** — Owner: [TBD]
- [ ] **Pitch rehearsal** — Owner: [TBD]

## Twilio accounts (owner, minutes left; no secrets)
- [ ] **Account 1 (Mahtab):** Owner: Mahtab | Verified phone: [TBD] | Minutes left: [TBD] | Trial Media Streams tested: [ ]
- [ ] **Account 2:** Owner: [TBD] | Verified phone: [TBD] | Minutes left: [TBD] | Trial Media Streams tested: [ ]

## Blocked / Issues
- None (Twilio already discarded)
- Need to confirm organisers' rules on pre-built starter templates (`event_rules.md`)
- Need exact Telugu-specific `bulbul:v4-flash` persona speaker ID verified live via `test_keys.py`

## Next Steps
1. Ask user for exact active Gemini model IDs to lock into `api_notes.md`
2. Run `voice-template/test_keys.py` on demo laptop + backup laptop and check remaining quotas
3. Confirm Windows `speechSynthesis` voices (`te-IN`) and Chrome `SpeechRecognition` behavior on venue hotspot
4. Update `event_rules.md` and `idea.md` immediately after PS release on Dec 29
