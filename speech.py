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


_EXT_MIME = {
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
}

_DG_LANG_MAP = {
    "te-IN": "te",
    "hi-IN": "hi",
    "en-IN": "en",
}
_BCP47_FROM_DG = {v: k for k, v in _DG_LANG_MAP.items()}


def transcribe_deepgram(audio_bytes: bytes, filename: str, language_code: str = "unknown") -> tuple[str, str, float]:
    """Call Deepgram pre-recorded REST STT (POST /v1/listen, model=nova-3).

    Verified from developers.deepgram.com:
      - Header: Authorization: Token <DEEPGRAM_API_KEY>
      - Header: Content-Type: audio/wav (raw binary body)
      - Query: model=nova-3, language=te (or detect_language=true when unknown)
    """
    key = os.getenv("DEEPGRAM_API_KEY", "").strip()
    if not key:
        raise SpeechError("DEEPGRAM_API_KEY is not set in .env.")
    if not audio_bytes:
        raise SpeechError("Empty audio clip received.")

    model = os.getenv("DEEPGRAM_MODEL", "nova-3").strip() or "nova-3"
    default_lang = os.getenv("SARVAM_DEFAULT_LANG", "te-IN").strip() or "te-IN"
    ext = os.path.splitext(filename or "")[1].lower()
    content_type = _EXT_MIME.get(ext, "audio/wav")

    params: dict[str, str] = {"model": model, "smart_format": "true"}
    if language_code in _DG_LANG_MAP:
        params["language"] = _DG_LANG_MAP[language_code]
    else:
        params["detect_language"] = "true"

    url = "https://api.deepgram.com/v1/listen"
    headers = {
        "Authorization": f"Token {key}",
        "Content-Type": content_type,
        "User-Agent": USER_AGENT,
    }

    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=_timeout()) as client:
            resp = client.post(url, headers=headers, params=params, content=audio_bytes)
    except httpx.TimeoutException as exc:
        raise SpeechError(f"Deepgram STT timed out after {_timeout():.0f}s.") from exc
    except httpx.HTTPError as exc:
        raise SpeechError(f"Deepgram STT network error: {type(exc).__name__}") from exc
    ms = (time.perf_counter() - t0) * 1000

    if resp.status_code != 200:
        raise SpeechError(f"Deepgram STT returned HTTP {resp.status_code}.")

    try:
        body = resp.json()
        ch = body["results"]["channels"][0]
        transcript = str(ch["alternatives"][0].get("transcript") or "").strip()
        detected = str(ch.get("detected_language") or "").strip().lower()
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise SpeechError("Deepgram STT returned an unexpected JSON format.") from exc

    lang = _BCP47_FROM_DG.get(detected, language_code if language_code in SUPPORTED_LANGS else default_lang)
    return transcript, lang, round(ms, 1)


def transcribe_with_provider(
    audio_bytes: bytes,
    filename: str,
    language_code: str = "unknown",
) -> tuple[str, str, float, str, str]:
    """Dispatch STT according to STT_PROVIDER env var (default: sarvam).

    If STT_PROVIDER=deepgram fails, falls back automatically to Sarvam saaras:v4
    and returns a plain-language fallback error message for the UI.
    Returns (transcript, language_code, latency_ms, provider_used, fallback_error).
    """
    provider = os.getenv("STT_PROVIDER", "sarvam").strip().lower() or "sarvam"
    if provider == "deepgram":
        try:
            transcript, lang, ms = transcribe_deepgram(audio_bytes, filename, language_code)
            return transcript, lang, ms, "deepgram", ""
        except SpeechError as exc:
            dg_err = (
                f"Deepgram speech-to-text failed ({exc}). "
                "Automatically switched to Sarvam speech-to-text for this turn."
            )
            print(f"[STT fallback] {dg_err}")
            transcript, lang, ms = transcribe_audio(audio_bytes, filename, language_code)
            return transcript, lang, ms, "sarvam (fallback)", dg_err

    transcript, lang, ms = transcribe_audio(audio_bytes, filename, language_code)
    return transcript, lang, ms, "sarvam", ""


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
