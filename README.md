# Generic Browser Voice-Agent Starter Template

A clean, reusable, zero-problem-logic starter template:

```
Microphone (MediaRecorder + VAD) -> Sarvam STT (saaras:v4)
  -> Env-driven LLM Fallback Chain (with Tool Calling)
  -> Sentence-by-Sentence Sarvam TTS (bulbul:v3 / bulbul:v4-flash)
  -> Browser Audio (with voice barge-in + speechSynthesis fallback)
```

Stack: **FastAPI (Python)** backend + **plain HTML/CSS/JS** frontend (no build step). Runs locally on `localhost`.

---

## 1. Install

```powershell
cd "C:\Users\Mahtab&minhaj\Desktop\Agentron_Hackathon"
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Configure `.env` (Keys Stay on Backend Only)

```powershell
copy .env.example .env
```

Edit `.env` and fill in your real keys. Never commit `.env` (it is in `.gitignore`).

- **No providers or models are hardcoded in `llm.py`.** Edit `LLM_CHAIN` and the `LLM_<SLOT>_*` variables in `.env`:
  - `LLM_P1_*` → Primary (`gemini-helium`, `thinkingLevel: minimal` — confirmed via `ListModels` + live tool-call probe)
  - `LLM_P2_*` → Backup 1 (`gemini-3.1-flash-lite`)
  - `LLM_P3_*` → Backup 2 (`gemini-3.5-flash-lite`)
  - `LLM_P4_*` → Last resort (Groq `openai/gpt-oss-120b`, ~100 req/day free tier)
  - Optional `LLM_P5_*` → OpenRouter `:free` (**VERIFY** active model ID & daily quota)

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

## 4. Run Tests

```powershell
python -m pytest -v tests/test_template.py
```

Covers: provider fallback on HTTP `429`, all-providers-failed error handling, `save_note` & `lookup_record` tools, `MOCK=1` end-to-end voice streaming, and text-input fallback.

## 5. Customize in 10 Minutes

1. **Prompt:** edit [system_prompt.txt](system_prompt.txt) (plain text — swap directly).
2. **Data:** edit [mock_data.json](mock_data.json) (plain JSON list — swap directly).
3. **Tools:** add a function in [tools.py](tools.py) (5 lines with `@register_tool`):
   ```python
   @register_tool(name="get_info", description="...", parameters={"x": {"type": "string"}}, required=["x"])
   def get_info(x: str) -> dict:
       return {"ok": True, "x": x}
   ```
4. **UI labels (optional):** edit headings/hints in [static/index.html](static/index.html).

## 6. Verification Notes (`VERIFY`)

- **Sarvam STT (`saaras:v4`) & TTS (`bulbul:v3` / `bulbul:v4-flash`) endpoints:** verified against `https://docs.sarvam.ai/api/llms.txt` on `2026-12-26`.
  - Verified `bulbul:v3` Telugu (`te-IN`) speakers: `priya`, `neha`, `shubh`, `ratan`.
  - **VERIFY:** exact Telugu-specific `bulbul:v4-flash` persona speaker ID (if switching `SARVAM_TTS_MODEL` to `bulbul:v4-flash`) and installed `sarvamai` SDK version if using the SDK later.
- **VERIFY — Live Telugu end-to-end latency:** no `SARVAM_API_KEY` was present in `.env` during creation, so live Telugu STT/TTS latency has **not** been measured yet. Add `SARVAM_API_KEY` to `.env`, run a Telugu turn on `http://localhost:8000`, and check the terminal `[LATENCY]` line (and the UI latency bar).
- **VERIFY — `gemini-helium` stability:** confirmed in `ListModels` with `thinkingLevel: "minimal"` (`3,539 ms`), though the first attempt returned `HTTP 503` (temporary spike). Keep `gemini-3.1-flash-lite` and `gemini-3.5-flash-lite` configured right behind it in `LLM_CHAIN`.
- **VERIFY — OpenRouter `:free`:** not probed live (no key configured).
- **VERIFY — Windows `speechSynthesis` Telugu voice & Chrome `SpeechRecognition`:** test on the actual demo laptop before hackathon day.
