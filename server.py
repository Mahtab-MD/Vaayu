"""Generic browser voice-agent starter template (FastAPI backend).

Run locally:
    uvicorn server:app --reload --port 8000
Offline test mode (fakes STT, LLM, and TTS — no internet needed):
    MOCK=1 uvicorn server:app --port 8000
"""

import base64
import io
import json
import os
from pathlib import Path
import time
import wave

try:
    from dotenv import load_dotenv
except ImportError:  # tiny fallback if python-dotenv is not installed yet
    def load_dotenv(path):
        p = Path(path)
        if not p.is_file():
            return
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v:
                os.environ.setdefault(k, v)
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

import llm
import speech
import tools

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
PROMPT_PATH = BASE_DIR / "system_prompt.txt"
MAX_HISTORY = 12

try:
    load_dotenv(BASE_DIR / ".env")
except PermissionError:
    pass

app = FastAPI(title="Generic Voice-Agent Starter Template")
sessions: dict[str, list[dict]] = {}


def is_mock_mode() -> bool:
    return os.getenv("MOCK", "0").strip() == "1"


def read_system_prompt() -> str:
    if PROMPT_PATH.is_file():
        return PROMPT_PATH.read_text(encoding="utf-8").strip()
    return "You are a helpful voice assistant. Reply in 1 to 2 short sentences in the user's language."


def _silent_wav_b64(duration_s: float = 0.25, sample_rate: int = 16000) -> str:
    """Return a tiny valid silent WAV (base64) for MOCK=1 offline playback."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * int(duration_s * sample_rate))
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _trim_history(history: list[dict]) -> list[dict]:
    return history[-MAX_HISTORY:] if len(history) > MAX_HISTORY else history


def _run_mock_agent(user_text: str) -> dict:
    """Offline mock LLM that executes a real tool call so judges/students can test offline."""
    lower = user_text.lower()
    executed = []
    if any(w in lower for w in ("save", "note", "remember", "సేవ్", "నమోదు", "नोट")):
        res = tools.execute_tool("save_note", {"title": "Mock Voice Note", "content": user_text})
        executed.append({"tool_name": "save_note", "arguments": {"title": "Mock Voice Note", "content": user_text}, "result": res})
        rid = res.get("record", {}).get("id", "REC-?")
        reply = f"Saved your note as {rid}. You can look it up anytime."
    else:
        res = tools.execute_tool("lookup_record", {"query": "REC-101"})
        executed.append({"tool_name": "lookup_record", "arguments": {"query": "REC-101"}, "result": res})
        reply = f"Found {res.get('count', 0)} matching record in mock data. Mock mode is working cleanly."
    return {
        "reply_text": reply,
        "tool_calls": executed,
        "provider_used": "mock-offline",
        "llm_first_token_ms": 12.0,
        "fallback_errors": [],
    }


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _process_turn_events(session_id: str, user_text: str, language_code: str, stt_ms: float, speak: bool, t_end_speech: float):
    """Generator yielding SSE events so sentence 1 plays while sentence 2 TTS is synthesized."""
    yield _sse("transcript", {"transcript": user_text, "language_code": language_code, "stt_ms": round(stt_ms, 1)})

    history = sessions.setdefault(session_id, [])
    history.append({"role": "user", "content": user_text})
    trimmed = _trim_history(history)

    try:
        if is_mock_mode():
            llm_out = _run_mock_agent(user_text)
        else:
            llm_out = llm.run_with_fallback(read_system_prompt(), trimmed)
    except llm.AllProvidersFailedError as exc:
        print(f"[ERROR] {exc}")
        yield _sse("error", {"message": str(exc)})
        return

    reply_text = llm_out["reply_text"]
    history.append({"role": "assistant", "content": reply_text})
    sessions[session_id] = _trim_history(history)

    yield _sse("tool_calls", {
        "tool_calls": llm_out["tool_calls"],
        "records": tools.load_data(),
        "provider_used": llm_out["provider_used"],
        "fallback_errors": llm_out["fallback_errors"],
    })

    sentences = llm.split_sentences(reply_text) or [reply_text]
    first_tts_ms = 0.0
    total_first_audio_ms = 0.0
    tts_error_note = ""

    for idx, sent in enumerate(sentences):
        audio_b64 = None
        sent_tts_ms = 0.0
        err = ""
        if speak:
            if is_mock_mode():
                audio_b64 = _silent_wav_b64()
                sent_tts_ms = 15.0
            else:
                audio_b64, sent_tts_ms, err = speech.synthesize_tts(sent, language_code)
            if err and not tts_error_note:
                tts_error_note = err
        if idx == 0:
            first_tts_ms = sent_tts_ms
            total_first_audio_ms = round((time.perf_counter() - t_end_speech) * 1000, 1)
        yield _sse("sentence", {
            "index": idx,
            "text": sent,
            "audio_base64": audio_b64,
            "tts_ms": round(sent_tts_ms, 1),
            "tts_error": err,
            "language_code": language_code,
        })

    latency = {
        "stt_ms": round(stt_ms, 1),
        "llm_first_token_ms": round(llm_out["llm_first_token_ms"], 1),
        "tts_first_audio_ms": round(first_tts_ms, 1),
        "total_to_first_audio_ms": total_first_audio_ms,
        "provider_used": llm_out["provider_used"],
        "tts_error": tts_error_note,
    }
    print(
        f"[LATENCY] stt={latency['stt_ms']}ms | llm_first={latency['llm_first_token_ms']}ms "
        f"| tts_first={latency['tts_first_audio_ms']}ms | total={latency['total_to_first_audio_ms']}ms "
        f"| provider={latency['provider_used']}"
    )
    yield _sse("done", {"reply_text": reply_text, "latency": latency})


class TextRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=2000)
    language_code: str = Field(default="te-IN", max_length=20)
    speak: bool = True


class ResetRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=100)


@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "mock_mode": is_mock_mode(),
        "providers_configured": [f"{c['name']} ({c['model']})" for c in llm.load_chain_from_env()],
        "sarvam_configured": bool(os.getenv("SARVAM_API_KEY", "").strip()),
    }


@app.get("/api/data")
def get_data():
    return {"records": tools.load_data()}


@app.post("/api/reset")
def reset_session(req: ResetRequest):
    sessions.pop(req.session_id, None)
    return {"reset": True}


@app.post("/api/text")
def text_turn(req: TextRequest):
    """Non-streaming JSON endpoint (handy for tests, curl, and simple clients)."""
    t0 = time.perf_counter()
    user_text = req.text.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Text cannot be empty.")

    history = sessions.setdefault(req.session_id, [])
    history.append({"role": "user", "content": user_text})
    trimmed = _trim_history(history)

    try:
        llm_out = _run_mock_agent(user_text) if is_mock_mode() else llm.run_with_fallback(read_system_prompt(), trimmed)
    except llm.AllProvidersFailedError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    reply_text = llm_out["reply_text"]
    history.append({"role": "assistant", "content": reply_text})
    sessions[req.session_id] = _trim_history(history)

    audio_b64, tts_ms, tts_err = (None, 0.0, "")
    if req.speak:
        if is_mock_mode():
            audio_b64, tts_ms = _silent_wav_b64(), 15.0
        else:
            audio_b64, tts_ms, tts_err = speech.synthesize_tts(reply_text, req.language_code)

    total_ms = round((time.perf_counter() - t0) * 1000, 1)
    return {
        "transcript": user_text,
        "language_code": req.language_code,
        "reply_text": reply_text,
        "tool_calls": llm_out["tool_calls"],
        "audio_base64": audio_b64,
        "records": tools.load_data(),
        "latency": {
            "stt_ms": 0.0,
            "llm_first_token_ms": round(llm_out["llm_first_token_ms"], 1),
            "tts_first_audio_ms": round(tts_ms, 1),
            "total_to_first_audio_ms": total_ms,
            "provider_used": llm_out["provider_used"],
            "tts_error": tts_err,
        },
    }


@app.post("/api/text/stream")
def text_turn_stream(req: TextRequest):
    t0 = time.perf_counter()
    user_text = req.text.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Text cannot be empty.")
    return StreamingResponse(
        _process_turn_events(req.session_id, user_text, req.language_code, 0.0, req.speak, t0),
        media_type="text/event-stream",
    )


@app.post("/api/voice/stream")
async def voice_turn_stream(
    audio: UploadFile = File(...),
    session_id: str = Form("default"),
    language_code: str = Form("unknown"),
):
    t0 = time.perf_counter()
    audio_bytes = await audio.read()
    filename = audio.filename or "clip.webm"

    def _gen():
        if is_mock_mode():
            transcript = "Save a mock note for offline testing"
            lang = language_code if language_code in speech.SUPPORTED_LANGS else "en-IN"
            stt_ms = 10.0
            stt_warning = ""
        else:
            try:
                transcript, lang, stt_ms, _stt_used, stt_warning = speech.transcribe_with_provider(
                    audio_bytes, filename, language_code
                )
            except speech.SpeechError as exc:
                yield _sse("error", {"message": f"Speech recognition failed: {exc}"})
                return

        if stt_warning:
            yield _sse("warning", {"message": stt_warning})

        if not transcript:
            yield _sse("error", {"message": "Empty transcript — could not catch speech. Please try again."})
            return

        yield from _process_turn_events(session_id, transcript, lang, stt_ms, True, t0)

    return StreamingResponse(_gen(), media_type="text/event-stream")
