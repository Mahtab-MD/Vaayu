"""Sarvam AI STT (saaras:v4) and TTS (bulbul:v4-flash / bulbul:v3) REST client.

Verified directly against https://docs.sarvam.ai/api/llms.txt (2026-12-26):
  - Auth header: api-subscription-key: <SARVAM_API_KEY>
  - STT: POST /speech-to-text (multipart/form-data) -> file, model=saaras:v4, mode=transcribe, [language_code]
  - TTS: POST /text-to-speech (application/json)   -> text, language_code, model, speaker, pace
"""

import os
import time

import httpx

USER_AGENT = "AgentronTemplate/1.0"
SUPPORTED_LANGS = {
    "te-IN", "hi-IN", "en-IN", "ta-IN", "kn-IN",
    "ml-IN", "mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN",
}


class SpeechError(Exception):
    """Raised when STT fails."""


def _base_url() -> str:
    return os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai").strip().rstrip("/")


def _api_key() -> str:
    return os.getenv("SARVAM_API_KEY", "").strip()


def _timeout() -> float:
    return float(os.getenv("SPEECH_TIMEOUT_SECONDS", "20"))


def transcribe_audio(audio_bytes: bytes, filename: str, language_code: str = "unknown") -> tuple[str, str, float]:
    """Call Sarvam saaras:v4 STT. Returns (transcript, detected_language_code, latency_ms)."""
    key = _api_key()
    if not key:
        raise SpeechError("SARVAM_API_KEY is not set in .env.")
    if not audio_bytes:
        raise SpeechError("Empty audio clip received.")

    model = os.getenv("SARVAM_STT_MODEL", "saaras:v4").strip() or "saaras:v4"
    default_lang = os.getenv("SARVAM_DEFAULT_LANG", "te-IN").strip() or "te-IN"
    data = {"model": model, "mode": "transcribe"}
    if language_code and language_code != "unknown" and language_code in SUPPORTED_LANGS:
        data["language_code"] = language_code

    url = f"{_base_url()}/speech-to-text"
    headers = {"api-subscription-key": key, "User-Agent": USER_AGENT}
    files = {"file": (filename, audio_bytes)}

    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=_timeout()) as client:
            resp = client.post(url, headers=headers, data=data, files=files)
    except httpx.TimeoutException as exc:
        raise SpeechError(f"Sarvam STT timed out after {_timeout():.0f}s.") from exc
    except httpx.HTTPError as exc:
        raise SpeechError(f"Sarvam STT network error: {type(exc).__name__}") from exc
    ms = (time.perf_counter() - t0) * 1000

    if resp.status_code != 200:
        raise SpeechError(f"Sarvam STT returned HTTP {resp.status_code}.")

    try:
        body = resp.json()
    except ValueError as exc:
        raise SpeechError("Sarvam STT returned invalid JSON.") from exc

    transcript = str(body.get("transcript") or "").strip()
    lang = str(body.get("language_code") or "").strip()
    if lang not in SUPPORTED_LANGS:
        lang = language_code if language_code in SUPPORTED_LANGS else default_lang
    return transcript, lang, round(ms, 1)


def synthesize_tts(text: str, language_code: str) -> tuple[str | None, float, str]:
    """Call Sarvam Bulbul TTS. Returns (audio_base64_or_None, latency_ms, error_msg).

    Never raises on TTS failure so the UI can fall back to browser speechSynthesis.
    """
    clean_text = (text or "").strip()
    if not clean_text:
        return None, 0.0, "empty text"
    key = _api_key()
    if not key:
        return None, 0.0, "SARVAM_API_KEY not set"

    default_lang = os.getenv("SARVAM_DEFAULT_LANG", "te-IN").strip() or "te-IN"
    lang = language_code if language_code in SUPPORTED_LANGS else default_lang
    model = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3").strip() or "bulbul:v3"
    speaker = os.getenv("SARVAM_TTS_SPEAKER", "priya").strip() or "priya"

    url = f"{_base_url()}/text-to-speech"
    headers = {
        "api-subscription-key": key,
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    payload = {
        "text": clean_text,
        "language_code": lang,
        "model": model,
        "speaker": speaker,
        "pace": 1.05,
    }

    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=_timeout()) as client:
            resp = client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException:
        return None, round((time.perf_counter() - t0) * 1000, 1), "TTS timeout"
    except httpx.HTTPError as exc:
        return None, round((time.perf_counter() - t0) * 1000, 1), f"TTS network error: {type(exc).__name__}"
    ms = (time.perf_counter() - t0) * 1000

    if resp.status_code != 200:
        return None, round(ms, 1), f"TTS HTTP {resp.status_code}"

    try:
        audios = resp.json().get("audios") or []
    except ValueError:
        return None, round(ms, 1), "TTS invalid JSON"

    if not audios:
        return None, round(ms, 1), "TTS returned empty audio"
    return audios[0], round(ms, 1), ""
