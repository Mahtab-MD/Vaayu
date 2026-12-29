# Vaayu (వాయు) — Voice Agent Workspace (AGENTRON 2026)

Telugu + English voice-agent starter for **AGENTRON 2026 (Vignan Vizag Voice AI Hackathon, Dec 29–30, 2026)**, currently being adapted for **Vaayu (వాయు)** — post-cyclone recovery reporting and relief guidance for coastal Andhra Pradesh.

```
Microphone (MediaRecorder + VAD) -> Sarvam STT (saaras:v4) [or Deepgram nova-3 -> Sarvam fallback]
  -> Env-driven LLM Fallback Chain (Gemini -> Groq, with Tool Calling)
  -> Sentence-by-Sentence SSE + Sarvam TTS (bulbul:v3 / bulbul:v4-flash)
  -> Browser Audio (with voice barge-in + speechSynthesis & text fallback)
```

Stack: **FastAPI (Python)** backend + **plain HTML/CSS/JS** frontend (no build step). Runs locally on `localhost:8000`.

## Reference Docs
- [event_rules.md](event_rules.md) — Official Phase 1 & Phase 2 rules, deadlines, disqualification triggers, and 50-mark rubric
- [idea.md](idea.md) — Vaayu project plan, 9 sector modules, safety guardrails, 19-hour plan, and 3-minute demo script
- [tech_decisions.md](tech_decisions.md) — Stack choices, constraints, and platform notes
- [api_notes.md](api_notes.md) — Verified Sarvam, Deepgram, and Gemini/Groq API notes
- [template_notes.md](template_notes.md) — Core voice loop and 4-file customization guide
- [STATUS.md](STATUS.md) — Phase 1 & Phase 2 checklists and open decisions

## 1. Install

```powershell
cd "C:\Users\Mahtab&minhaj\Downloads\Desktop\Agentron_Hackathon"
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Configure `.env` (Keys Stay on Backend Only)

```powershell
copy .env.example .env
```

Edit `.env` with your keys. Never commit `.env` (already excluded in `.gitignore`).

- **No providers or models are hardcoded in `llm.py`.** Configure `LLM_CHAIN` and `LLM_<SLOT>_*` in `.env`:
  - `LLM_P1_*` → Primary (`gemini-helium`, `thinkingLevel: minimal` — verified via `ListModels` + tool-call probe)
  - `LLM_P2_*` → Backup 1 (`gemini-3.1-flash-lite`)
  - `LLM_P3_*` → Backup 2 (`gemini-3.5-flash-lite`)
  - `LLM_P4_*` → Last resort (Groq `openai/gpt-oss-120b`, ~100 req/day free tier)
  - Optional `LLM_P5_*` → OpenRouter `:free` (**VERIFY** active model ID & quota)
- **STT provider:** Defaults to `STT_PROVIDER=sarvam` (`saaras:v4`). Optional `STT_PROVIDER=deepgram` (`nova-3`) auto-falls back to Sarvam on error; benchmark both with `python compare_stt.py --lang te-IN`.

## 3. Run Locally

### Normal (Live APIs)
```powershell
uvicorn server:app --reload --port 8000
```
Open **http://localhost:8000**.

### Offline Mock Mode (No Internet Needed)
```powershell
$env:MOCK="1"
uvicorn server:app --port 8000
```
Fakes STT, LLM, and TTS while still executing real tools against `mock_data.json`.

## 4. Run Tests & Reset Demo Data

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_template.py
```

Covers: 9-sector `relief_rules.json` structure and owner/tenant CCRC guidance, natural-language English/Telugu sector matching, server-owned 6-state readback & confirmation machine (`classify_reply`, `"ok"` excluded, `"know"`/`"now"`/`"yesterday"` safe, targeted corrections), verbatim readback override, `photo_attached` blocking from LLM, `create_damage_report` server-only submission, `X-Session-Token` & `X-Official-Code` gating, memory-only transcript history, Sarvam temp-file deletion in `finally:`, LLM fallback on `429`/timeout, PWA service worker + offline safety audio, and `MOCK=1` end-to-end streaming.

To reset `mock_data.json` to the 6 clean seed reports and clear `sessions.json` after rehearsals:
```powershell
.\.venv\Scripts\python.exe scripts\reset_demo_data.py
```

## 5. Key Files (v2 Architecture)

1. **Prompt & Rules:** [system_prompt.txt](system_prompt.txt) and [relief_rules.json](relief_rules.json)
2. **State Machine & Tools:** [session.py](session.py) and [tools.py](tools.py)
3. **Speech & LLM:** [speech.py](speech.py) and [llm.py](llm.py)
4. **Server & UI/PWA:** [server.py](server.py), [static/index.html](static/index.html), and [static/sw.js](static/sw.js)

## 6. Verification Notes (`VERIFY`)

- **Sarvam STT (`saaras:v4`) & TTS (`bulbul:v3` / `bulbul:v4-flash`):** verified against `https://docs.sarvam.ai/api/llms.txt` (`2026-12-26`).
  - Verified `bulbul:v3` Telugu (`te-IN`) speakers: `priya` (default in `speech.py`), `neha`, `shubh` (tested → `bulbul_v3.wav`), `ratan`.
  - Tested `bulbul:v4-flash` Telugu (`te-IN`) speaker: **`kavitha_te_conversation`** (tested via `sarvamai_models_overview.py` → `bulbul_v4-flash.wav`).
- **VERIFY — End-to-end live Telugu latency:** run a full Telugu voice turn on `http://localhost:8000` and check the `[LATENCY]` log and UI latency bar.
- **VERIFY — `gemini-helium` multi-turn stability:** confirmed in `ListModels` with `thinkingLevel: "minimal"` (`3,539 ms`), with `gemini-3.1-flash-lite` and `gemini-3.5-flash-lite` behind it in `LLM_CHAIN`.
- **VERIFY — Windows `speechSynthesis` `te-IN` voice:** test on the demo laptop before kickoff.
