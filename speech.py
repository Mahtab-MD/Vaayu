"""Sarvam AI STT (saaras:v4) and TTS (bulbul:v3) REST client with privacy cleanup.

Privacy & Verification rules:
- Raw audio bytes are written to a temp file and deleted in a finally: block right
  after transcription so raw audio is never retained.
- Citizen transcripts are NEVER logged to stdout/stderr.
- Sarvam STT receives forced language_code (when chosen) and up to 50 keyterms
  from relief_rules.json.
- Deepgram is used ONLY if DEEPGRAM_API_KEY is set (Telugu support: VERIFY).
- Sarvam TTS uses bulbul:v3 with te-IN speaker 'priya' (verified); en-IN and hi-IN
  speakers are read from .env and marked VERIFY until tested live.
- TTS failures return (None, ms, error_msg) so the API returns audio_base64: null
  and the UI continues with text + browser fallback.
"""

from __future__ import annotations

import atexit
from collections import OrderedDict
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time

import httpx

BASE_DIR = Path(__file__).resolve().parent
RULES_PATH = BASE_DIR / "relief_rules.json"
USER_AGENT = "Vaayu/2.0"

_DEFAULT_HTTPX_CLIENT_CLS = httpx.Client
_STT_CLIENT: httpx.Client | None = None
_TTS_CLIENT: httpx.Client | None = None
_STT_LOCK = threading.Lock()
_TTS_LOCK = threading.Lock()
_KEYTERMS_CACHE: tuple[tuple[int, int] | None, tuple[str, ...]] = (None, ())
_KEYTERMS_LOCK = threading.Lock()
_TTS_CACHE: OrderedDict[str, str] = OrderedDict()
_TTS_CACHE_MAX = 64
_TTS_CACHE_MAX_BYTES = 16 * 1024 * 1024  # 16 MB total base64 cache cap
_TTS_CACHE_LOCK = threading.Lock()


def _close_http_client() -> None:
    global _STT_CLIENT, _TTS_CLIENT
    with _STT_LOCK:
        if _STT_CLIENT is not None:
            try:
                _STT_CLIENT.close()
            except Exception:
                pass
            _STT_CLIENT = None
    with _TTS_LOCK:
        if _TTS_CLIENT is not None:
            try:
                _TTS_CLIENT.close()
            except Exception:
                pass
            _TTS_CLIENT = None


atexit.register(_close_http_client)


def _get_pooled_client(kind: str = "stt") -> httpx.Client:
    """Return a dedicated shared keep-alive httpx.Client for STT or TTS."""
    global _STT_CLIENT, _TTS_CLIENT
    if kind == "tts":
        with _TTS_LOCK:
            if _TTS_CLIENT is None or _TTS_CLIENT.is_closed:
                _TTS_CLIENT = _DEFAULT_HTTPX_CLIENT_CLS(
                    limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
                )
            return _TTS_CLIENT
    with _STT_LOCK:
        if _STT_CLIENT is None or _STT_CLIENT.is_closed:
            _STT_CLIENT = _DEFAULT_HTTPX_CLIENT_CLS(
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
            )
        return _STT_CLIENT


def _build_timeout(seconds: float) -> httpx.Timeout:
    t = seconds if (math.isfinite(seconds) and seconds > 0) else 12.0
    cap = min(5.0, t)
    return httpx.Timeout(connect=cap, read=t, write=t, pool=cap)


def _post_speech(url: str, timeout: float, kind: str = "stt", **kwargs) -> httpx.Response:
    """POST using dedicated pooled client unless httpx.Client has been monkeypatched by tests."""
    timeout_obj = _build_timeout(timeout)
    if httpx.Client is not _DEFAULT_HTTPX_CLIENT_CLS:
        with httpx.Client(timeout=timeout_obj) as client:
            return client.post(url, **kwargs)
    return _get_pooled_client(kind).post(url, timeout=timeout_obj, **kwargs)

EMPTY_TRANSCRIPT_MESSAGE = "I couldn't catch that, please try again."

SUPPORTED_LANGS = {
    "te-IN", "hi-IN", "en-IN", "ta-IN", "kn-IN",
    "ml-IN", "mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN",
}
_LANG_LOOKUP = {code.lower(): code for code in SUPPORTED_LANGS}
_LANG_SHORT_SET = {code.split("-")[0].lower() for code in SUPPORTED_LANGS}

_EXT_MIME = {
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".mp3": "audio/mpeg",
    ".mpeg": "audio/mpeg",
    ".mpga": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
}

_DG_LANG_MAP = {
    "te-IN": "te",  # VERIFY: Deepgram Telugu accuracy/availability on nova-3
    "hi-IN": "hi",
    "en-IN": "en",
}
_BCP47_FROM_DG = {v: k for k, v in _DG_LANG_MAP.items()}


class SpeechError(Exception):
    """Raised when STT fails."""

    def __init__(self, message: str, *, status_code: int | None = None, retriable: bool = True):
        super().__init__(message)
        self.status_code = status_code
        self.retriable = retriable


def _normalize_lang(language_code: str | None) -> str:
    raw = str(language_code or "").strip()
    if not raw or raw.lower() == "unknown":
        return "unknown"
    return _LANG_LOOKUP.get(raw.lower(), raw)


def _ext_and_mime(filename: str | None) -> tuple[str, str]:
    ext = os.path.splitext(filename or "clip.webm")[1].lower()
    if ext not in _EXT_MIME:
        ext = ".webm"
    return ext, _EXT_MIME[ext]


def _base_url() -> str:
    return os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai").strip().rstrip("/")


def _api_key() -> str:
    return os.getenv("SARVAM_API_KEY", "").strip()


def _timeout() -> float:
    raw = os.getenv("SPEECH_TIMEOUT_SECONDS", "12").strip()
    try:
        val = float(raw)
    except (ValueError, TypeError):
        return 12.0
    if not math.isfinite(val) or val <= 0:
        return 12.0
    return val


def load_stt_keyterms(limit: int = 50) -> list[str]:
    """Load up to 50 STT keyterms from relief_rules.json (cached atomically by mtime & size)."""
    global _KEYTERMS_CACHE
    if limit <= 0 or not RULES_PATH.is_file():
        return []
    try:
        st = RULES_PATH.stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        return []
    with _KEYTERMS_LOCK:
        cached_sig, cached_terms = _KEYTERMS_CACHE
    if cached_sig == sig:
        return list(cached_terms[:limit])
    try:
        with open(RULES_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("relief_rules.json root must be an object")
        raw_terms = data.get("stt_keyterms") or []
        if not isinstance(raw_terms, list):
            raw_terms = []
        terms = tuple(str(t).strip() for t in raw_terms if t is not None and str(t).strip())
        with _KEYTERMS_LOCK:
            _KEYTERMS_CACHE = (sig, terms)
        return list(terms[:limit])
    except (OSError, ValueError, AttributeError):
        return []


def _speaker_matches_lang(speaker: str, lang_code: str) -> bool:
    """Return False when a speaker name carries an explicit conflicting _<lang>_ marker."""
    if not speaker or lang_code not in SUPPORTED_LANGS:
        return bool(speaker)
    target_short = lang_code.split("-")[0].lower()
    for match in re.finditer(r"_([a-z]{2})(?:_|$)", speaker.lower()):
        tag = match.group(1)
        if tag in _LANG_SHORT_SET and tag != target_short:
            return False
    return True


def resolve_tts_speaker(language_code: str) -> str:
    """Resolve Sarvam TTS speaker by language, honoring explicit model/speaker .env settings.

    - Speaker sets are NOT interchangeable between bulbul:v3 and bulbul:v4-flash (mismatch -> HTTP 400).
    - If SARVAM_TTS_SPEAKER_<LANG> is set, use it.
    - Otherwise honor SARVAM_TTS_SPEAKER only when compatible with the requested language
      (never leak a *_te_* speaker into non-te-IN requests).
    - Only default te-IN to 'priya' when using bulbul:v3 with gender='female'.
    - Return '' when no compatible speaker is configured so TTS falls back cleanly.
    """
    lang = _normalize_lang(language_code)
    model = (os.getenv("SARVAM_TTS_MODEL", "bulbul:v3").strip() or "bulbul:v3").lower()
    gender = os.getenv("SARVAM_VOICE_GENDER", "female").strip().lower() or "female"

    if lang in SUPPORTED_LANGS:
        lang_short = lang.split("-")[0].upper()
        env_lang = os.getenv(f"SARVAM_TTS_SPEAKER_{lang_short}", "").strip()
        if env_lang:
            return env_lang

    explicit_speaker = os.getenv("SARVAM_TTS_SPEAKER", "").strip()
    if explicit_speaker:
        if _speaker_matches_lang(explicit_speaker, lang):
            return explicit_speaker
        return ""

    if lang == "te-IN" and model == "bulbul:v3" and gender == "female":
        return "priya"
    return ""


def _write_temp_audio(audio_bytes: bytes, filename: str) -> str:
    ext, _ = _ext_and_mime(filename)
    fd, tmp_path = tempfile.mkstemp(prefix="tm_audio_", suffix=ext)
    try:
        fh = os.fdopen(fd, "wb")
        fd = -1  # ownership transferred to file object
        with fh:
            fh.write(audio_bytes)
    except BaseException:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return tmp_path


def _delete_temp_file(path: str | None) -> None:
    if not path:
        return
    last_err: OSError | None = None
    for attempt in range(3):
        try:
            os.unlink(path)
            return
        except FileNotFoundError:
            return
        except PermissionError as exc:
            last_err = exc
            if attempt < 2:
                time.sleep(0.05)
        except OSError as exc:
            last_err = exc
            break
    if last_err is not None:
        print(f"[speech] temp audio cleanup failed: {type(last_err).__name__}", file=sys.stderr)


def transcribe_audio(
    audio_bytes: bytes,
    filename: str,
    language_code: str = "unknown",
    keyterms: list[str] | None = None,
) -> tuple[str, str, float]:
    """Call Sarvam saaras:v4 STT via a temp file that is deleted in finally:.

    Returns (transcript, detected_language_code, latency_ms).
    Never logs transcripts.
    """
    key = _api_key()
    if not key:
        raise SpeechError("SARVAM_API_KEY is not set in .env.")
    if not audio_bytes:
        raise SpeechError("Empty audio clip received.", retriable=False)

    norm_lang = _normalize_lang(language_code)
    model = os.getenv("SARVAM_STT_MODEL", "saaras:v4").strip() or "saaras:v4"
    default_lang = _normalize_lang(os.getenv("SARVAM_DEFAULT_LANG", "te-IN"))
    if default_lang not in SUPPORTED_LANGS:
        default_lang = "te-IN"
    data: dict[str, str] = {"model": model, "mode": "transcribe"}
    if norm_lang in SUPPORTED_LANGS:
        data["language_code"] = norm_lang

    terms = (keyterms if keyterms is not None else load_stt_keyterms(50))[:50]
    if terms:
        data["keyterms"] = json.dumps(terms, ensure_ascii=False)

    ext, content_type = _ext_and_mime(filename)
    base_name = os.path.basename(filename or "")
    safe_name = base_name if (base_name and os.path.splitext(base_name)[1].lower() in _EXT_MIME) else f"audio{ext}"

    url = f"{_base_url()}/speech-to-text"
    headers = {"api-subscription-key": key, "User-Agent": USER_AGENT}
    timeout_s = _timeout()

    try:
        tmp_path = _write_temp_audio(audio_bytes, filename)
    except OSError as exc:
        raise SpeechError(f"Sarvam STT failed to buffer audio: {type(exc).__name__}") from exc

    t0 = time.perf_counter()
    try:
        with open(tmp_path, "rb") as audio_fh:
            files = {"file": (safe_name, audio_fh, content_type)}
            resp = _post_speech(url, timeout_s, kind="stt", headers=headers, data=data, files=files)
    except httpx.TimeoutException as exc:
        raise SpeechError(f"Sarvam STT timed out after {timeout_s:.0f}s.") from exc
    except httpx.HTTPError as exc:
        raise SpeechError(f"Sarvam STT network error: {type(exc).__name__}") from exc
    finally:
        _delete_temp_file(tmp_path)

    ms = (time.perf_counter() - t0) * 1000
    if resp.status_code != 200:
        raise SpeechError(
            f"Sarvam STT returned HTTP {resp.status_code}.",
            status_code=resp.status_code,
            retriable=resp.status_code not in (400, 413),
        )

    try:
        body = resp.json()
        if not isinstance(body, dict):
            raise TypeError("STT JSON response is not an object")
    except (ValueError, TypeError, AttributeError) as exc:
        raise SpeechError("Sarvam STT returned invalid JSON.") from exc

    transcript = str(body.get("transcript") or "").strip()
    lang = _normalize_lang(body.get("language_code"))
    if lang not in SUPPORTED_LANGS:
        lang = norm_lang if norm_lang in SUPPORTED_LANGS else default_lang
    return transcript, lang, round(ms, 1)


def transcribe_deepgram(
    audio_bytes: bytes,
    filename: str,
    language_code: str = "unknown",
) -> tuple[str, str, float]:
    """Call Deepgram pre-recorded REST STT (POST /v1/listen, model=nova-3).

    Only called when DEEPGRAM_API_KEY is configured. Sends bytes directly without disk write.
    NOTE (VERIFY): Verify Deepgram Telugu (te) accuracy in Prompt 10.
    """
    key = os.getenv("DEEPGRAM_API_KEY", "").strip()
    if not key:
        raise SpeechError("DEEPGRAM_API_KEY is not set in .env.")
    if not audio_bytes:
        raise SpeechError("Empty audio clip received.", retriable=False)

    norm_lang = _normalize_lang(language_code)
    model = os.getenv("DEEPGRAM_MODEL", "nova-3").strip() or "nova-3"
    default_lang = _normalize_lang(os.getenv("SARVAM_DEFAULT_LANG", "te-IN"))
    if default_lang not in SUPPORTED_LANGS:
        default_lang = "te-IN"
    _, content_type = _ext_and_mime(filename)

    params: dict[str, str] = {"model": model, "smart_format": "true"}
    if norm_lang in _DG_LANG_MAP:
        params["language"] = _DG_LANG_MAP[norm_lang]
    else:
        params["detect_language"] = "true"

    url = "https://api.deepgram.com/v1/listen"
    headers = {
        "Authorization": f"Token {key}",
        "Content-Type": content_type,
        "User-Agent": USER_AGENT,
    }
    timeout_s = _timeout()

    t0 = time.perf_counter()
    try:
        resp = _post_speech(url, timeout_s, kind="stt", headers=headers, params=params, content=audio_bytes)
    except httpx.TimeoutException as exc:
        raise SpeechError(f"Deepgram STT timed out after {timeout_s:.0f}s.") from exc
    except httpx.HTTPError as exc:
        raise SpeechError(f"Deepgram STT network error: {type(exc).__name__}") from exc

    ms = (time.perf_counter() - t0) * 1000
    if resp.status_code != 200:
        raise SpeechError(
            f"Deepgram STT returned HTTP {resp.status_code}.",
            status_code=resp.status_code,
            retriable=resp.status_code not in (400, 413),
        )

    try:
        body = resp.json()
        if not isinstance(body, dict):
            raise TypeError("Deepgram JSON response is not an object")
        ch = body["results"]["channels"][0]
        if not isinstance(ch, dict):
            raise TypeError("Deepgram channel is not an object")
        transcript = str(ch["alternatives"][0].get("transcript") or "").strip()
        detected = str(ch.get("detected_language") or "").strip().lower()
    except (KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
        raise SpeechError("Deepgram STT returned an unexpected JSON format.") from exc

    detected_base = detected.split("-")[0] if detected else ""
    lang = _BCP47_FROM_DG.get(detected_base, norm_lang if norm_lang in SUPPORTED_LANGS else default_lang)
    return transcript, lang, round(ms, 1)


def transcribe_with_provider(
    audio_bytes: bytes,
    filename: str,
    language_code: str = "unknown",
) -> tuple[str, str, float, str, str]:
    """Dispatch STT (primary: Sarvam saaras:v4; optional Deepgram only if DEEPGRAM_API_KEY is set).

    Returns (transcript, language_code, latency_ms, provider_used, fallback_warning).
    Never logs transcripts.
    """
    if not audio_bytes:
        raise SpeechError("Empty audio clip received.", retriable=False)

    provider = os.getenv("STT_PROVIDER", "sarvam").strip().lower() or "sarvam"
    has_deepgram = bool(os.getenv("DEEPGRAM_API_KEY", "").strip())
    norm_lang = _normalize_lang(language_code)

    if provider == "deepgram" and not has_deepgram:
        print("[speech] STT_PROVIDER=deepgram requested but DEEPGRAM_API_KEY is not set; using Sarvam STT.", file=sys.stderr)

    if provider == "deepgram" and has_deepgram:
        try:
            transcript, lang, ms = transcribe_deepgram(audio_bytes, filename, norm_lang)
            return transcript, lang, ms, "deepgram (VERIFY)", ""
        except SpeechError as dg_exc:
            if not dg_exc.retriable:
                raise
            dg_err = f"Deepgram STT failed ({dg_exc}); switched to Sarvam STT."
            try:
                transcript, lang, ms = transcribe_audio(audio_bytes, filename, norm_lang)
                return transcript, lang, ms, "sarvam (fallback)", dg_err
            except SpeechError as sarvam_exc:
                raise SpeechError(f"Primary failed ({dg_exc}); fallback failed ({sarvam_exc})") from sarvam_exc

    try:
        transcript, lang, ms = transcribe_audio(audio_bytes, filename, norm_lang)
        return transcript, lang, ms, "sarvam", ""
    except SpeechError as sarvam_exc:
        if not sarvam_exc.retriable:
            raise
        if has_deepgram:
            try:
                transcript, lang, ms = transcribe_deepgram(audio_bytes, filename, norm_lang)
                warn = f"Sarvam STT unavailable ({sarvam_exc}); fell back to Deepgram STT (VERIFY)."
                return transcript, lang, ms, "deepgram (fallback, VERIFY)", warn
            except SpeechError as dg_exc:
                raise SpeechError(f"Primary failed ({sarvam_exc}); fallback failed ({dg_exc})") from dg_exc
        raise sarvam_exc


def synthesize_tts(text: str, language_code: str, cacheable: bool = False) -> tuple[str | None, float, str]:
    """Call Sarvam Bulbul TTS. Returns (audio_base64_or_None, latency_ms, error_msg).

    Set cacheable=True ONLY for deterministic static prompts (never citizen readbacks or IDs).
    Never raises on TTS failure so callers return audio_base64: null and UI falls back cleanly.
    """
    clean_text = (text or "").strip()
    if not clean_text:
        return None, 0.0, "empty text"
    key = _api_key()
    if not key:
        return None, 0.0, "SARVAM_API_KEY not set"

    default_lang = _normalize_lang(os.getenv("SARVAM_DEFAULT_LANG", "te-IN"))
    if default_lang not in SUPPORTED_LANGS:
        default_lang = "te-IN"
    norm_lang = _normalize_lang(language_code)
    lang = norm_lang if norm_lang in SUPPORTED_LANGS else default_lang
    model = (os.getenv("SARVAM_TTS_MODEL", "bulbul:v3").strip() or "bulbul:v3").lower()
    speaker = resolve_tts_speaker(lang)
    if not speaker:
        return None, 0.0, f"TTS speaker not configured for {model}/{lang}"

    pace = 1.05
    cache_key = ""
    if cacheable:
        raw_k = f"{model}|{speaker}|{lang}|{pace}|{clean_text}".encode("utf-8")
        cache_key = hashlib.sha256(raw_k).hexdigest()
        t_cache = time.perf_counter()
        with _TTS_CACHE_LOCK:
            hit = _TTS_CACHE.get(cache_key)
            if isinstance(hit, str) and hit.strip():
                _TTS_CACHE.move_to_end(cache_key)
                lookup_ms = (time.perf_counter() - t_cache) * 1000
                return hit, round(lookup_ms, 2), ""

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
        "pace": pace,
    }

    t0 = time.perf_counter()
    try:
        resp = _post_speech(url, _timeout(), kind="tts", headers=headers, json=payload)
    except httpx.TimeoutException:
        return None, round((time.perf_counter() - t0) * 1000, 1), "TTS timeout"
    except httpx.HTTPError as exc:
        return None, round((time.perf_counter() - t0) * 1000, 1), f"TTS network error: {type(exc).__name__}"
    ms = (time.perf_counter() - t0) * 1000

    if resp.status_code != 200:
        return None, round(ms, 1), f"TTS HTTP {resp.status_code}"

    try:
        body = resp.json()
        if not isinstance(body, dict):
            raise TypeError("TTS JSON response is not an object")
        audios = body.get("audios") or []
        if not isinstance(audios, list):
            raise TypeError("audios field is not a list")
    except (ValueError, TypeError, AttributeError):
        return None, round(ms, 1), "TTS invalid JSON"

    if not audios:
        return None, round(ms, 1), "TTS returned empty audio"
    audio_b64 = audios[0]
    if not isinstance(audio_b64, str) or not audio_b64.strip():
        return None, round(ms, 1), "TTS returned empty audio"

    if cacheable and cache_key:
        entry_bytes = len(audio_b64.encode("utf-8"))
        if entry_bytes <= _TTS_CACHE_MAX_BYTES:
            with _TTS_CACHE_LOCK:
                _TTS_CACHE[cache_key] = audio_b64
                _TTS_CACHE.move_to_end(cache_key)
                total_bytes = sum(len(v.encode("utf-8")) for v in _TTS_CACHE.values())
                while _TTS_CACHE and (len(_TTS_CACHE) > _TTS_CACHE_MAX or total_bytes > _TTS_CACHE_MAX_BYTES):
                    _, evicted = _TTS_CACHE.popitem(last=False)
                    total_bytes -= len(evicted.encode("utf-8"))
    return audio_b64, round(ms, 1), ""
