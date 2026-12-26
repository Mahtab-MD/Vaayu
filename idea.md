# Project Idea (Fill on Dec 29 After PS Release)

## Problem
[What real user pain point from the chosen problem statement are we solving? One or two crisp sentences.]

## User
[Who is the target user, what language(s) do they speak (Telugu / Hindi / English / mixed), and in what setting do they use this?]

## 3-minute demo flow
- **0:00–0:30** — Hook & problem statement (1 sentence).
- **0:30–1:30** — Live voice interaction in Telugu/mixed language showing real listening + thinking + speaking.
- **1:30–2:15** — Autonomous tool call visible in **Agent Action Log** + live **Database State** updating on screen.
- **2:15–2:45** — Barge-in / follow-up turn or edge case (and show text fallback readiness).
- **2:45–3:00** — Real-world impact, what's verified, and honest limits/next steps.

## Why hard to copy
[What makes this genuinely agentic, India-first/multilingual, or workflow-specific rather than a thin chat wrapper?]

## Tools and APIs
- **STT:** Sarvam AI `saaras:v4`
- **TTS:** Sarvam AI `bulbul:v4-flash` (or `bulbul:v3` Telugu speaker backup)
- **LLM Primary:** Google Gemini (exact verified model ID from active key)
- **LLM Backup:** Groq (backup only, ~100 RPD free tier) → Provider 3 fallback
- **Backend / Frontend:** FastAPI + plain HTML/JS (localhost, no build step)
- **Custom PS tools:** [List the 2–4 domain tools added to `config/tools.py`]

## Mock data
[Describe seed records in `data/records.json` — realistic Telugu/Indian names, statuses, and edge cases needed for the 3-minute demo.]

## Risks and fallbacks
- **Venue Wi-Fi drops / mic noise** → Switch to text-input bar (`POST /api/text`) and headphones.
- **Primary LLM `429` / timeout** → Fallback chain (Gemini → Groq → Provider 3).
- **Sarvam TTS failure** → Show transcript + test whether Windows has a `te-IN` `speechSynthesis` voice ahead of time.
- **Wrong speaker ID on `bulbul:v4-flash`** → Fall back to verified `bulbul:v3` Telugu speaker (`priya` / `shubh`).

## What to cut first
- [Feature 1 to drop if behind schedule at hour 12]
- [Feature 2 to drop if behind schedule at hour 18]
- [Polish items to skip so the core voice → tool → live DB demo stays rock-solid]
