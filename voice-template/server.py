"""Browser-based Agentic Voice Assistant backend (FastAPI + Sarvam AI + Groq).

Run locally:
    uvicorn server:app --reload --port 8000
"""

from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import tempfile
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from groq import Groq
from pydantic import BaseModel, Field
from sarvamai import SarvamAI

from config.prompt import SYSTEM_PROMPT
from config.tools import TOOL_SCHEMAS, execute_tool, load_records

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

load_dotenv(BASE_DIR / ".env")

SUPPORTED_LANGS = {
    "te-IN", "hi-IN", "en-IN", "ta-IN", "kn-IN",
    "ml-IN", "mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN",
}
DEFAULT_LANG = "te-IN"
MAX_HISTORY_MESSAGES = 12
MAX_TOOL_ITERATIONS = 3

sarvam_api_key = os.getenv("SARVAM_API_KEY", "").strip()
groq_api_key = os.getenv("GROQ_API_KEY", "").strip()

sarvam_client: Optional[SarvamAI] = SarvamAI(api_subscription_key=sarvam_api_key) if sarvam_api_key else None
groq_client: Optional[Groq] = Groq(api_key=groq_api_key) if groq_api_key else None

sessions: dict[str, list[dict]] = {}


def _require_groq() -> Groq:
    if groq_client is None:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is missing. Copy .env.example to .env and set GROQ_API_KEY.",
        )
    return groq_client


def _require_sarvam() -> SarvamAI:
    if sarvam_client is None:
        raise HTTPException(
            status_code=500,
            detail="SARVAM_API_KEY is missing. Copy .env.example to .env and set SARVAM_API_KEY.",
        )
    return sarvam_client


def _trim_history(history: list[dict]) -> list[dict]:
    """Keep up to the last 12 messages without starting on an orphaned tool message."""
    if len(history) <= MAX_HISTORY_MESSAGES:
        return history
    trimmed = history[-MAX_HISTORY_MESSAGES:]
    while trimmed and trimmed[0].get("role") == "tool":
        trimmed = trimmed[1:]
    return trimmed


def _message_to_dict(message) -> dict:
    """Serialize a Groq ChatCompletionMessage cleanly for multi-turn tool loops."""
    d: dict = {"role": "assistant", "content": message.content or ""}
    if getattr(message, "tool_calls", None):
        d["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments or "{}",
                },
            }
            for tc in message.tool_calls
        ]
    return d


def run_agent_turn(session_id: str, user_text: str) -> tuple[str, list[dict]]:
    """Run one conversational turn with Groq function calling (up to 3 tool rounds)."""
    client = _require_groq()
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile"

    history = sessions.setdefault(session_id, [])
    history.append({"role": "user", "content": user_text})
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + _trim_history(history)

    executed_tools: list[dict] = []
    final_reply = ""

    for _ in range(MAX_TOOL_ITERATIONS):
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=TOOL_SCHEMAS,
            tool_choice="auto",
            temperature=0.3,
            max_tokens=200,
        )
        assistant_msg = resp.choices[0].message
        tool_calls = getattr(assistant_msg, "tool_calls", None) or []

        if not tool_calls:
            final_reply = (assistant_msg.content or "").strip()
            messages.append({"role": "assistant", "content": final_reply})
            break

        messages.append(_message_to_dict(assistant_msg))
        for tc in tool_calls:
            fn_name = tc.function.name
            raw_args = tc.function.arguments or "{}"
            try:
                parsed_args = json.loads(raw_args)
                if not isinstance(parsed_args, dict):
                    parsed_args = {}
            except json.JSONDecodeError:
                parsed_args = {}

            result = execute_tool(fn_name, parsed_args)
            executed_tools.append({
                "tool_name": fn_name,
                "arguments": parsed_args,
                "result": result,
            })
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "name": fn_name,
                "content": json.dumps(result, ensure_ascii=False),
            })
    else:
        # Tool loop exhausted all 3 rounds; force one concise spoken summary without tools.
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.3,
            max_tokens=160,
        )
        final_reply = (resp.choices[0].message.content or "").strip()
        messages.append({"role": "assistant", "content": final_reply})

    if not final_reply:
        final_reply = "Done. I have completed your request."

    # Persist conversation (excluding system prompt), capped to last 12 messages.
    sessions[session_id] = _trim_history(messages[1:])
    return final_reply, executed_tools


def synthesize_speech(text: str, language_code: str) -> Optional[str]:
    """Synthesize spoken audio with Sarvam Bulbul TTS. Returns base64 WAV or None on error."""
    if sarvam_client is None or not text.strip():
        return None
    lang = language_code if language_code in SUPPORTED_LANGS else DEFAULT_LANG
    model = os.getenv("SARVAM_TTS_MODEL", "bulbul:v4-flash").strip() or "bulbul:v4-flash"
    speaker = os.getenv("SARVAM_TTS_SPEAKER", "simran_en_customer").strip() or "simran_en_customer"
    try:
        response = sarvam_client.text_to_speech.convert(
            text=text,
            language_code=lang,
            model=model,
            speaker=speaker,
            pace=1.05,
        )
        audios = getattr(response, "audios", None) or []
        return audios[0] if audios else None
    except Exception as exc:
        print(f"[TTS fallback] Sarvam TTS failed ({type(exc).__name__}): {exc}")
        return None


def _pick_output_language(requested_lang: str, stt_lang: Optional[str]) -> str:
    req = (requested_lang or "unknown").strip()
    if req and req != "unknown" and req in SUPPORTED_LANGS:
        return req
    if stt_lang and stt_lang in SUPPORTED_LANGS:
        return stt_lang
    return DEFAULT_LANG


class TextTurnRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=2000)
    language_code: str = Field(default="unknown", max_length=20)
    speak: bool = True


class ResetRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=100)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not sarvam_api_key:
        print("[WARN] SARVAM_API_KEY is not set. Voice STT/TTS will fail until configured in .env.")
    if not groq_api_key:
        print("[WARN] GROQ_API_KEY is not set. Agent turns will fail until configured in .env.")
    yield


app = FastAPI(title="Agentron Voice Assistant Template", lifespan=lifespan)


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/records")
def get_records():
    return {"records": load_records()}


@app.post("/api/reset")
def reset_session(req: ResetRequest):
    sessions.pop(req.session_id, None)
    return {"reset": True, "session_id": req.session_id}


@app.post("/api/voice")
async def voice_turn(
    audio: UploadFile = File(...),
    session_id: str = Form("default"),
    language_code: str = Form("unknown"),
):
    stt_client = _require_sarvam()
    orig_name = audio.filename or "recording.webm"
    ext = Path(orig_name).suffix.lower()
    if ext not in (".webm", ".wav", ".ogg", ".mp3", ".m4a"):
        ext = ".webm"

    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        stt_kwargs = {"model": "saaras:v4", "mode": "transcribe"}
        if language_code and language_code != "unknown" and language_code in SUPPORTED_LANGS:
            stt_kwargs["language_code"] = language_code

        with open(tmp_path, "rb") as audio_file:
            stt_response = stt_client.speech_to_text.transcribe(file=audio_file, **stt_kwargs)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sarvam STT failed: {exc}") from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    transcript = (getattr(stt_response, "transcript", "") or "").strip()
    detected_lang = getattr(stt_response, "language_code", None)
    out_lang = _pick_output_language(language_code, detected_lang)

    if not transcript:
        return {
            "transcript": "",
            "language_code": out_lang,
            "reply_text": "I could not catch that. Please try speaking again.",
            "tool_calls": [],
            "audio_base64": None,
            "records": load_records(),
        }

    try:
        reply_text, executed_tools = run_agent_turn(session_id, transcript)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Groq agent failed: {exc}") from exc

    audio_b64 = synthesize_speech(reply_text, out_lang)
    return {
        "transcript": transcript,
        "language_code": out_lang,
        "reply_text": reply_text,
        "tool_calls": executed_tools,
        "audio_base64": audio_b64,
        "records": load_records(),
    }


@app.post("/api/text")
def text_turn(req: TextTurnRequest):
    user_text = req.text.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Text cannot be empty.")

    out_lang = _pick_output_language(req.language_code, None)
    try:
        reply_text, executed_tools = run_agent_turn(req.session_id, user_text)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Groq agent failed: {exc}") from exc

    audio_b64 = synthesize_speech(reply_text, out_lang) if req.speak else None
    return {
        "transcript": user_text,
        "language_code": out_lang,
        "reply_text": reply_text,
        "tool_calls": executed_tools,
        "audio_base64": audio_b64,
        "records": load_records(),
    }
