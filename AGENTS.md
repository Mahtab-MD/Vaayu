# AGENTRON 2026 — Agent Instructions

## Brief
- A **GENERIC** voice-agent starter for **AGENTRON 2026 (Dec 29–30)**. No problem-specific logic: problem statements are given at the event.
- **Languages:** Telugu (`te-IN`), Hindi (`hi-IN`), English (`en-IN`), mixed speech.
- **Backend:** Python, FastAPI, plain `uvicorn` + `websockets` (not `uvicorn[standard]`), one worker. **Frontend:** plain HTML/CSS/JS, no build step.
- **Two ways to talk:** browser (main) and Twilio phone call (second).
- **Secrets:** keys stay on the server. Never print, log, or commit `.env`.
- **Tests:** never call paid or rate-limited APIs.
- **Live link:** when asked `"give me a live link"`, run `python live.py` and reply with the HTTPS URL it prints.
- **Errors:** every error, including ones found by stress tests and feature tests, is shown on screen in plain language (never fail silently).
- **After every step:** run tests, check the server log, commit, update `STATUS.md`, and state exactly what to open or try. Never invent API parameters; write `VERIFY` if unsure.

## Deadlines
Build time is **10:00 AM Dec 29 to 5:00 AM Dec 30**.

Our own targets:
- **by 11:00 AM:** problem statement chosen, `idea.md` written
- **by 6:00 PM:** first end-to-end demo and a one-page architecture diagram
- **2:00 AM:** feature freeze, bug fixes only
- **by 3:00 AM:** backup demo video recorded
- **by 4:00 AM:** deck and README finished
- **by 4:30 AM:** submitted

If we are behind a target, say so and suggest what to cut.
