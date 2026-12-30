"""Server-owned session state machine for Vaayu.

Stores session state in sessions.json (separate from mock_data.json reports).
Enforces the strict readback and confirmation gate in Python code rather than
relying on the LLM prompt:
    language_chosen -> sector_open -> intake -> readback_pending -> readback_sent -> confirmed
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Callable
import copy
from datetime import datetime, timezone
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
from typing import Any
import unicodedata

BASE_DIR = Path(__file__).resolve().parent
_IS_SERVERLESS = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
SESSIONS_PATH = (
    Path(tempfile.gettempdir()) / "vaayu_sessions.json"
    if _IS_SERVERLESS
    else BASE_DIR / "sessions.json"
)
RULES_PATH = BASE_DIR / "relief_rules.json"

VALID_STATES = (
    "language_chosen",
    "sector_open",
    "intake",
    "readback_pending",
    "readback_sent",
    "confirmed",
)

SUPPORTED_LANGUAGES = ("te-IN", "en-IN", "hi-IN")

# Whole-utterance confirm tokens ONLY. "ok" / "okay" are intentionally excluded.
_CONFIRM_PHRASES = frozenset(
    unicodedata.normalize("NFC", p)
    for p in (
        "yes",
        "correct",
        "yes correct",
        "అవును",
        "సరే",
        "అవును సరే",
        "हाँ",
        "हां",
        "ठीक है",
        "हाँ ठीक है",
        "हां ठीक है",
    )
)

_DENY_WORDS = frozenset(
    unicodedata.normalize("NFC", w)
    for w in (
        "no",
        "nahi",
        "kaadu",
        "wrong",
        "కాదు",
        "తప్పు",
        "नहीं",
        "नही",
        "गलत",
    )
)

# Field words before English "no" ("door no 12-4", "plot no 5") prevent false deny.
_FIELD_NO_PREFIXES = frozenset({
    "house",
    "door",
    "plot",
    "ward",
    "flat",
    "room",
    "survey",
    "phone",
    "contact",
    "serial",
})

_STRONG_NEG_BEFORE = frozenset({"not"})
_SOFT_NEG_BEFORE = frozenset(unicodedata.normalize("NFC", w) for w in ("కాదు", "नहीं", "नही"))
_NEG_AFTER = frozenset(
    unicodedata.normalize("NFC", w)
    for w in ("కాదు", "नहीं", "नही", "wrong", "తప్పు", "गलत")
)

# Telugu agglutinated locative/dative/ablative suffixes (longest first).
_TELUGU_LOC_SUFFIXES = ("నుండి", "నుంచి", "లో", "కు", "కి", "ని")
_TELUGU_CHAR_RE = re.compile(r"[\u0c00-\u0c7f]")

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\ufeff]+")
_GENERAL_PUNCT_RE = re.compile(r"[,!?;:\"'`’‘“”()\[\]{}<>|\\~@#$%^&*+=_।॥…–—]+")
_SYMBOL_RE = re.compile(r"[\U00010000-\U0010ffff\u2600-\u27bf\u2300-\u23ff\ufe00-\ufe0f]+")
_BOUNDARY_SEP_RE = re.compile(r"(?<!\w)[.\-/]+|[.\-/]+(?!\w)")
_ALL_SEP_RE = re.compile(r"[.\-/]+")

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_ID_TOKEN_RE = re.compile(r"^[A-Za-z0-9\u0966-\u096f][A-Za-z0-9\u0966-\u096f/.\-]*$")
_HAS_DIGIT_RE = re.compile(r"[0-9\u0966-\u096f]")
_HOUSE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:house|door|ఇంటి|డోర్|मकान)"
    r"(?:\s*(?:no|number|num|నంబర్|नंबर)\.?)?"
    r"\s*[:#]?\s*(?:is\s+)?"
    r"((?=[A-Za-z0-9\u0966-\u096f/.\-]*[0-9\u0966-\u096f])[A-Za-z0-9\u0966-\u096f/.\-]+)",
    re.IGNORECASE,
)

# Lightweight urgent-keyword detector for apply_correction() (avoids importing tools.py).
_URGENT_EN_RE = re.compile(
    r"(?<![a-z])(?:"
    r"injur\w*|trapped|drown\w*|collaps\w*|hospital\w*|live\s+wires?|electric\s+shock|"
    r"electrocut\w*|dead|death|missing|bleed\w*|unconscious|snake\s*bite|heart\s+attack|"
    r"pregnant|emergenc\w*|urgent|medical|blood|ambulance"
    r")(?![a-z])",
    re.IGNORECASE,
)
_URGENT_EN_NEG_PREFIX_RE = re.compile(
    r"(?<![a-z])(?:no|not|non|without|never|near|opposite|beside|behind|next\s+to)\s+(?:\w+\s+)?$",
    re.IGNORECASE,
)
_URGENT_TE_TERMS = (
    "గాయ",
    "చిక్కు",
    "మునిగ",
    "కూలి",
    "ఆసుపత్రి",
    "ఆస్పత్రి",
    "కరెంట్ షాక్",
    "మృతి",
    "మరణ",
    "రక్త",
    "అత్యవసర",
    "ప్రమాద",
    "పాము",
    "అపస్మారక",
)
_URGENT_TE_NEG_PREFIX_RE = re.compile(r"(?:లేవు|లేదు|కాదు|దగ్గర|పక్కన|ముందు|వెనుక)\s*$")
_URGENT_TE_LANDMARK_SUFFIX_RE = re.compile(r"^\s*(?:దగ్గర|పక్కన|ముందు|వెనుక)")
_URGENT_HI_TERMS = (
    "घायल",
    "चोट",
    "फंसे",
    "डूब",
    "ढह",
    "अस्पताल",
    "हॉस्पिटल",
    "करंट",
    "मौत",
    "मृत",
    "लापता",
    "खून",
    "रक्त",
    "बेहोश",
    "सांप",
    "इमरजेंसी",
    "अत्यावश्यक",
)
_URGENT_HI_NEG_PREFIX_RE = re.compile(r"(?:नहीं|नही|बिना|के\s+पास|के\s+सामने|के\s+पीछे)\s*$")
_URGENT_HI_LANDMARK_SUFFIX_RE = re.compile(r"^\s*(?:के\s+पास|के\s+सामने|के\s+पीछे)")

_IO_MAX_RETRIES = 5
_IO_BASE_BACKOFF_S = 0.02
_HISTORY_MAX_SESSIONS = 500
_HISTORY_TTL_SECONDS = 3600.0

_READBACK_LABELS = {
    "en-IN": {
        "not_provided": "Not provided",
        "attached": "Attached",
        "skipped": "Skipped",
        "not_attached": "Not attached",
        "not_captured": "Not captured",
        "tenant_farmer": "Tenant farmer: Yes",
        "volunteer": "Filed by volunteer/helper: Yes",
        "urgent": "Priority: Urgent",
        "unlisted": "Locality status: Unlisted (needs verification)",
    },
    "te-IN": {
        "not_provided": "ఇవ్వలేదు",
        "attached": "జతచేయబడింది",
        "skipped": "దాటవేయబడింది",
        "not_attached": "జతచేయలేదు",
        "not_captured": "నమోదు కాలేదు",
        "tenant_farmer": "కౌలు రైతు: అవును",
        "volunteer": "వలంటీర్/సహాయకుడి ద్వారా నమోదు: అవును",
        "urgent": "ప్రాధాన్యత: అత్యవసరం",
        "unlisted": "ప్రాంతం స్థితి: జాబితాలో లేదు (ధృవీకరణ అవసరం)",
    },
    "hi-IN": {
        "not_provided": "नहीं दिया गया",
        "attached": "संलग्न",
        "skipped": "छोड़ा गया",
        "not_attached": "संलग्न नहीं",
        "not_captured": "दर्ज नहीं",
        "tenant_farmer": "किरायेदार/बटाईदार किसान: हाँ",
        "volunteer": "स्वयंसेवक/सहायक द्वारा दर्ज: हाँ",
        "urgent": "प्राथमिकता: अत्यावश्यक",
        "unlisted": "इलाके की स्थिति: सूची में नहीं (सत्यापन आवश्यक)",
    },
}

_THREAD_LOCK = threading.Lock()
# Ephemeral in-memory conversation history: sid -> (last_access_monotonic, messages)
# Never persisted to sessions.json. Bounded by LRU cap and idle TTL.
_MEMORY_HISTORY: OrderedDict[str, tuple[float, list[dict[str, Any]]]] = OrderedDict()
# In-memory relief_rules.json cache invalidated on (mtime_ns, size); swapped atomically.
_RULES_CACHE: dict[str, Any] = {"sig": None, "data": {}, "alias_lookup": {}, "known_lookup": {}}


class StaleSessionError(ValueError):
    """Raised when save_session() detects session_token or session_gen drift on disk."""


def _sanitize_text(text: str, *, preserve_intra_token: bool = False) -> str:
    """NFC-normalize, strip zero-width/BOM/emoji chars, and replace punctuation with spaces.

    When preserve_intra_token=True, keeps intra-token '.', '-', '/' (e.g. '12-4', '12.5', '12/4A').
    """
    s = unicodedata.normalize("NFC", str(text or ""))
    s = _ZERO_WIDTH_RE.sub("", s)
    s = _SYMBOL_RE.sub(" ", s)
    s = _GENERAL_PUNCT_RE.sub(" ", s)
    if preserve_intra_token:
        s = _BOUNDARY_SEP_RE.sub(" ", s)
    else:
        s = _ALL_SEP_RE.sub(" ", s)
    return " ".join(s.split())


def _build_locality_lookups(rules: dict[str, Any]) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    aliases: dict[str, str] = rules.get("locality_aliases") or {}
    known: list[dict[str, Any]] = rules.get("known_localities") or []
    alias_lookup: dict[str, str] = {}
    for k, v in aliases.items():
        key = _sanitize_text(k, preserve_intra_token=False).lower()
        if key:
            alias_lookup[key] = str(v).strip()
    known_lookup: dict[str, dict[str, Any]] = {}
    for item in known:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        key = _sanitize_text(name, preserve_intra_token=False).lower()
        if key:
            known_lookup[key] = item
    return alias_lookup, known_lookup


def _ensure_rules_cache() -> dict[str, Any]:
    global _RULES_CACHE
    if not RULES_PATH.is_file():
        return _RULES_CACHE if _RULES_CACHE["data"] else {"sig": None, "data": {}, "alias_lookup": {}, "known_lookup": {}}
    try:
        st = RULES_PATH.stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        return _RULES_CACHE if _RULES_CACHE["data"] else {"sig": None, "data": {}, "alias_lookup": {}, "known_lookup": {}}
    with _THREAD_LOCK:
        prev = _RULES_CACHE
        if prev["sig"] == sig and prev["data"]:
            return prev
        try:
            with open(RULES_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("relief_rules.json root must be a JSON object")
            alias_lookup, known_lookup = _build_locality_lookups(data)
            new_cache = {
                "sig": sig,
                "data": data,
                "alias_lookup": alias_lookup,
                "known_lookup": known_lookup,
            }
            _RULES_CACHE = new_cache
            return new_cache
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            return prev if prev["data"] else {"sig": None, "data": {}, "alias_lookup": {}, "known_lookup": {}}


def load_rules() -> dict[str, Any]:
    return _ensure_rules_cache()["data"]


def _load_all_sessions_unlocked() -> dict[str, dict[str, Any]]:
    for attempt in range(_IO_MAX_RETRIES):
        try:
            with open(SESSIONS_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("sessions.json root must be a JSON object")
            return data
        except FileNotFoundError:
            return {}
        except PermissionError:
            if attempt + 1 >= _IO_MAX_RETRIES:
                raise
            time.sleep(_IO_BASE_BACKOFF_S * (2 ** attempt))
    return {}


def _save_all_sessions_unlocked(data: dict[str, dict[str, Any]]) -> None:
    sanitized: dict[str, dict[str, Any]] = {}
    for sid, sess in data.items():
        if isinstance(sess, dict):
            clean = {k: v for k, v in sess.items() if k != "history"}
            sanitized[sid] = clean
    tmp = SESSIONS_PATH.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(sanitized, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(_IO_MAX_RETRIES):
            try:
                os.replace(tmp, SESSIONS_PATH)
                return
            except PermissionError:
                if attempt + 1 >= _IO_MAX_RETRIES:
                    raise
                time.sleep(_IO_BASE_BACKOFF_S * (2 ** attempt))
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _prune_history_unlocked(now: float) -> None:
    while _MEMORY_HISTORY:
        oldest_sid, (ts, _) = next(iter(_MEMORY_HISTORY.items()))
        if now - ts > _HISTORY_TTL_SECONDS:
            _MEMORY_HISTORY.pop(oldest_sid, None)
        else:
            break
    while len(_MEMORY_HISTORY) > _HISTORY_MAX_SESSIONS:
        _MEMORY_HISTORY.popitem(last=False)


def fresh_fields_dict(preserve_gps: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "village": "",
        "mandal": "",
        "house_no": "",
        "area_locality": "",
        "damage_summary": "",
        "is_tenant_farmer": False,
        "filed_by_volunteer": False,
        "urgent": False,
        "gps": copy.deepcopy(preserve_gps),
        "photo_attached": False,
        "photo_skipped": False,
        "photo_thumbnail_b64": "",
        "unlisted_locality": False,
    }


def new_session_dict(session_id: str, session_gen: int = 0) -> dict[str, Any]:
    return {
        "session_id": session_id,
        "session_token": secrets.token_urlsafe(24),
        "session_gen": int(session_gen),
        "state": "language_chosen",
        "language": "te-IN",
        "sector": "",
        "fields": fresh_fields_dict(),
        "readback_version": 0,
        "readback_text": "",
        "readback_fields": {},
        "ack_nonce": "",
        "voice_confirmed_version": None,
        "ui_confirmed_version": None,
        "last_report_id": "",
        "report_ids": [],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def get_history(session_id: str) -> list[dict[str, Any]]:
    sid = str(session_id or "default").strip() or "default"
    with _THREAD_LOCK:
        now = time.monotonic()
        _prune_history_unlocked(now)
        entry = _MEMORY_HISTORY.get(sid)
        if entry is None:
            return []
        _MEMORY_HISTORY.move_to_end(sid)
        _MEMORY_HISTORY[sid] = (now, entry[1])
        return list(entry[1])


def set_history(
    session_id: str,
    history: list[dict[str, Any]],
    session_token: str | None = None,
    session_gen: int | None = None,
) -> bool:
    """Store ephemeral history in memory; returns False if optional token/gen guard rejects a stale write."""
    sid = str(session_id or "default").strip() or "default"
    with _THREAD_LOCK:
        if session_token is not None or session_gen is not None:
            all_sessions = _load_all_sessions_unlocked()
            existing = all_sessions.get(sid)
            if not isinstance(existing, dict):
                return False
            if session_token is not None and not verify_session_token(existing, session_token):
                return False
            if session_gen is not None and int(existing.get("session_gen") or 0) != int(session_gen):
                return False
        now = time.monotonic()
        _prune_history_unlocked(now)
        _MEMORY_HISTORY[sid] = (now, list(history))
        _MEMORY_HISTORY.move_to_end(sid)
        _prune_history_unlocked(now)
        return True


def clear_history(session_id: str) -> None:
    sid = str(session_id or "default").strip() or "default"
    with _THREAD_LOCK:
        _MEMORY_HISTORY.pop(sid, None)


def verify_session_token(session: dict[str, Any], token: str | None) -> bool:
    expected = str(session.get("session_token") or "").strip()
    provided = str(token or "").strip()
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def peek_session(session_id: str) -> dict[str, Any] | None:
    """Read-only lookup returning a deepcopy of the session, or None without writing to disk."""
    sid = str(session_id or "").strip()
    if not sid:
        return None
    with _THREAD_LOCK:
        all_sessions = _load_all_sessions_unlocked()
        raw = all_sessions.get(sid)
        if not isinstance(raw, dict):
            return None
        snap = copy.deepcopy(raw)
        snap.setdefault("report_ids", [])
        snap.setdefault("session_gen", 0)
        return snap


def get_session(session_id: str) -> dict[str, Any]:
    sid = str(session_id or "default").strip() or "default"
    with _THREAD_LOCK:
        all_sessions = _load_all_sessions_unlocked()
        if sid not in all_sessions or not isinstance(all_sessions.get(sid), dict):
            all_sessions[sid] = new_session_dict(sid)
            _save_all_sessions_unlocked(all_sessions)
        else:
            changed = False
            if not all_sessions[sid].get("session_token"):
                all_sessions[sid]["session_token"] = secrets.token_urlsafe(24)
                changed = True
            if "session_gen" not in all_sessions[sid]:
                all_sessions[sid]["session_gen"] = 0
                changed = True
            if changed:
                _save_all_sessions_unlocked(all_sessions)
            all_sessions[sid].setdefault("report_ids", [])
        return copy.deepcopy(all_sessions[sid])


def save_session(session: dict[str, Any]) -> dict[str, Any]:
    """Persist session unless session_token or session_gen changed on disk (raises StaleSessionError)."""
    sid = str(session.get("session_id") or "default").strip() or "default"
    to_save = copy.deepcopy(session)
    to_save["session_id"] = sid
    to_save.pop("history", None)
    with _THREAD_LOCK:
        all_sessions = _load_all_sessions_unlocked()
        existing = all_sessions.get(sid)
        if isinstance(existing, dict):
            existing_token = str(existing.get("session_token") or "").strip()
            incoming_token = str(to_save.get("session_token") or "").strip()
            if existing_token and not hmac.compare_digest(
                incoming_token.encode("utf-8"), existing_token.encode("utf-8")
            ):
                raise StaleSessionError(f"Refusing stale overwrite for session '{sid}' (token mismatch).")
            existing_gen = int(existing.get("session_gen") or 0)
            incoming_gen = int(to_save.get("session_gen") or 0)
            if incoming_gen != existing_gen:
                raise StaleSessionError(
                    f"Refusing stale overwrite for session '{sid}' (gen {incoming_gen} != {existing_gen})."
                )
            to_save["session_gen"] = existing_gen
        else:
            to_save.setdefault("session_gen", 0)
            if not to_save.get("session_token"):
                to_save["session_token"] = secrets.token_urlsafe(24)
        to_save["updated_at"] = datetime.now(timezone.utc).isoformat()
        all_sessions[sid] = to_save
        _save_all_sessions_unlocked(all_sessions)
    session["session_id"] = sid
    session["session_gen"] = to_save["session_gen"]
    session["session_token"] = to_save["session_token"]
    session["updated_at"] = to_save["updated_at"]
    session.pop("history", None)
    return session


def mutate_session(session_id: str, fn: Callable[[dict[str, Any]], Any]) -> Any:
    """Execute read -> fn(sess) -> conditional atomic save under _THREAD_LOCK.

    fn receives a mutable deepcopy of the session and must not call session storage helpers recursively.
    """
    sid = str(session_id or "default").strip() or "default"
    with _THREAD_LOCK:
        all_sessions = _load_all_sessions_unlocked()
        needs_save = False
        if sid not in all_sessions or not isinstance(all_sessions.get(sid), dict):
            sess = new_session_dict(sid)
            needs_save = True
        else:
            sess = copy.deepcopy(all_sessions[sid])
            if not sess.get("session_token"):
                sess["session_token"] = secrets.token_urlsafe(24)
                needs_save = True
            if "session_gen" not in sess:
                sess["session_gen"] = 0
                needs_save = True
            sess.setdefault("report_ids", [])
        before = copy.deepcopy(sess)
        result = fn(sess)
        sess["session_id"] = sid
        sess.pop("history", None)
        if needs_save or sess != before:
            sess["updated_at"] = datetime.now(timezone.utc).isoformat()
            all_sessions[sid] = sess
            _save_all_sessions_unlocked(all_sessions)
        return result


def reset_session(session_id: str) -> dict[str, Any]:
    sid = str(session_id or "default").strip() or "default"
    with _THREAD_LOCK:
        _MEMORY_HISTORY.pop(sid, None)
        all_sessions = _load_all_sessions_unlocked()
        existing = all_sessions.get(sid)
        prev_gen = int(existing.get("session_gen") or 0) if isinstance(existing, dict) else 0
        fresh = new_session_dict(sid, session_gen=prev_gen + 1)
        all_sessions[sid] = fresh
        _save_all_sessions_unlocked(all_sessions)
        return copy.deepcopy(fresh)


async def apeek_session(session_id: str) -> dict[str, Any] | None:
    return await asyncio.to_thread(peek_session, session_id)


async def aget_session(session_id: str) -> dict[str, Any]:
    return await asyncio.to_thread(get_session, session_id)


async def asave_session(session: dict[str, Any]) -> dict[str, Any]:
    return await asyncio.to_thread(save_session, session)


async def amutate_session(session_id: str, fn: Callable[[dict[str, Any]], Any]) -> Any:
    return await asyncio.to_thread(mutate_session, session_id, fn)


async def areset_session(session_id: str) -> dict[str, Any]:
    return await asyncio.to_thread(reset_session, session_id)


def _lookup_with_telugu_suffix(
    low: str,
    alias_lookup: dict[str, str],
    known_lookup: dict[str, dict[str, Any]],
) -> str | None:
    canonical = alias_lookup.get(low)
    if canonical:
        return canonical
    if low in known_lookup:
        return str(known_lookup[low].get("name", "")).strip() or None
    if not _TELUGU_CHAR_RE.search(low):
        return None
    parts = low.split()
    last = parts[-1]
    for sfx in _TELUGU_LOC_SUFFIXES:
        if last.endswith(sfx):
            stem = last[: -len(sfx)]
            if len(stem) < 2:
                continue
            cand = " ".join(parts[:-1] + [stem])
            if cand in alias_lookup:
                return alias_lookup[cand]
            if cand in known_lookup:
                return str(known_lookup[cand].get("name", "")).strip() or None
    return None


def normalize_locality(raw_name: str, rules: dict[str, Any] | None = None) -> tuple[str, str, bool]:
    """Resolve raw village/locality string via relief_rules.json locality_aliases & known_localities.

    Returns (canonical_village, mandal, unlisted_locality).
    """
    cleaned = _sanitize_text(raw_name, preserve_intra_token=False)
    if not cleaned:
        return "", "", False
    if rules is None:
        cache = _ensure_rules_cache()
        alias_lookup = cache["alias_lookup"]
        known_lookup = cache["known_lookup"]
    else:
        alias_lookup, known_lookup = _build_locality_lookups(rules)

    low = cleaned.lower()
    canonical = _lookup_with_telugu_suffix(low, alias_lookup, known_lookup)

    if canonical:
        canon_key = _sanitize_text(canonical, preserve_intra_token=False).lower()
        info = known_lookup.get(canon_key)
        if info is None:
            return canonical, "", True
        mandal = str(info.get("mandal") or canonical)
        return canonical, mandal, False

    return cleaned, "", True


def _sector_label(sector_key: str, lang: str, rules: dict[str, Any]) -> str:
    sectors = rules.get("sectors") or {}
    sec = sectors.get(sector_key) or {}
    short_lang = lang.split("-")[0] if lang else "en"
    labels = sec.get("labels") or sec.get("label") or {}
    return str(labels.get(short_lang) or labels.get("en") or sector_key)


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def build_readback(session: dict[str, Any], rules: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build readback text in the chosen language, bump readback_version, and set readback_pending.

    NEVER sets readback_sent; only POST /api/readback/ack can move to readback_sent.
    Requires non-empty sector and village.
    """
    data = rules if rules is not None else load_rules()
    lang = session.get("language") or "en-IN"
    labels = _READBACK_LABELS.get(lang, _READBACK_LABELS["en-IN"])
    sector_key = str(session.get("sector") or "").strip()
    fields = session.get("fields") or {}
    raw_village = str(fields.get("village") or "").strip()

    if not sector_key:
        raise ValueError("Cannot build readback without a selected sector.")
    if not raw_village:
        raise ValueError("Cannot build readback without a village or locality.")

    sector_name = _sector_label(sector_key, lang, data)
    mandal = str(fields.get("mandal") or "").strip()
    house_no = str(fields.get("house_no") or "").strip() or labels["not_provided"]
    area = str(fields.get("area_locality") or "").strip() or labels["not_provided"]
    summary = str(fields.get("damage_summary") or "").strip() or labels["not_provided"]

    photo_attached = bool(fields.get("photo_attached", False))
    photo_skipped = bool(fields.get("photo_skipped", False)) and not photo_attached
    photo_str = (
        labels["attached"] if photo_attached
        else (labels["skipped"] if photo_skipped else labels["not_attached"])
    )

    gps_copy = copy.deepcopy(fields.get("gps"))
    if isinstance(gps_copy, dict) and _is_finite_number(gps_copy.get("lat")) and _is_finite_number(gps_copy.get("lng")):
        gps_str = f"{float(gps_copy['lat']):.4f}, {float(gps_copy['lng']):.4f}"
    else:
        gps_str = labels["not_captured"]

    is_tenant_farmer = bool(fields.get("is_tenant_farmer", False))
    filed_by_volunteer = bool(fields.get("filed_by_volunteer", False))
    urgent = bool(fields.get("urgent", False))
    unlisted_locality = bool(fields.get("unlisted_locality", False))

    flags: list[str] = []
    if is_tenant_farmer:
        flags.append(labels["tenant_farmer"])
    if filed_by_volunteer:
        flags.append(labels["volunteer"])
    if urgent:
        flags.append(labels["urgent"])
    if unlisted_locality:
        flags.append(labels["unlisted"])
    flags_clause = f" {', '.join(flags)}." if flags else ""

    loc_line = f"{raw_village} ({mandal})" if mandal and mandal != raw_village else raw_village
    if lang == "te-IN":
        text = (
            f"దయచేసి మీ వివరాలు సరిచూసుకోండి: విభాగం {sector_name}, గ్రామం/ప్రాంతం {loc_line}, "
            f"ఇంటి నంబర్ {house_no}, వీధి/ల్యాండ్‌మార్క్ {area}, నష్టం వివరాలు: {summary}. "
            f"ఫోటో: {photo_str}, GPS: {gps_str}.{flags_clause} "
            f"ఈ వివరాలు సరిగ్గా ఉన్నాయా? 'అవును' అని చెప్పండి లేదా Confirm బటన్ నొక్కండి, మార్పు ఉంటే చెప్పండి."
        )
    elif lang == "hi-IN":
        text = (
            f"कृपया अपने विवरण की जांच करें: श्रेणी {sector_name}, गांव/इलाका {loc_line}, "
            f"मकान नंबर {house_no}, क्षेत्र {area}, नुकसान का विवरण: {summary}. "
            f"फोटो: {photo_str}, GPS: {gps_str}.{flags_clause} "
            f"क्या यह जानकारी सही है? 'हाँ' बोलें या Confirm बटन दबाएं, या सुधार बताएं।"
        )
    else:
        text = (
            f"Please verify your report: Sector {sector_name}, Village/Locality {loc_line}, "
            f"House No. {house_no}, Area {area}, Damage: {summary}. "
            f"Photo: {photo_str}, GPS: {gps_str}.{flags_clause} "
            f"Are these details correct? Say 'Yes' or tap Confirm, or tell me what to correct."
        )

    new_version = int(session.get("readback_version") or 0) + 1
    ack_nonce = secrets.token_urlsafe(16)
    snapshot = {
        "sector": sector_key,
        "village": raw_village,
        "mandal": mandal,
        "house_no": str(fields.get("house_no") or "").strip(),
        "area_locality": str(fields.get("area_locality") or "").strip(),
        "damage_summary": str(fields.get("damage_summary") or "").strip(),
        "is_tenant_farmer": is_tenant_farmer,
        "filed_by_volunteer": filed_by_volunteer,
        "urgent": urgent,
        "gps": gps_copy,
        "photo_attached": photo_attached,
        "photo_skipped": photo_skipped,
        "photo_thumbnail_b64": str(fields.get("photo_thumbnail_b64") or "") if photo_attached else "",
        "unlisted_locality": unlisted_locality,
    }

    session["readback_version"] = new_version
    session["readback_text"] = text
    session["readback_fields"] = snapshot
    session["ack_nonce"] = ack_nonce
    session["state"] = "readback_pending"
    session["voice_confirmed_version"] = None
    session["ui_confirmed_version"] = None

    return {
        "readback_text": text,
        "readback_version": new_version,
        "ack_nonce": ack_nonce,
        "state": session["state"],
        "readback_fields": snapshot,
    }


def ack_readback(
    session: dict[str, Any],
    readback_version: int,
    nonce: str | None = None,
) -> dict[str, Any]:
    """Acknowledge that readback_text is visible on screen; transitions to readback_sent.

    nonce is optional for backward compatibility with unit tests; when provided it must match session['ack_nonce'].
    """
    current_ver = int(session.get("readback_version") or 0)
    try:
        ver = int(readback_version)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Invalid readback_version."}

    if current_ver <= 0 or ver != current_ver:
        return {
            "ok": False,
            "error": f"readback_version mismatch (expected {current_ver}, got {ver}).",
        }
    if session.get("state") not in ("readback_pending", "readback_sent"):
        return {
            "ok": False,
            "error": f"Session state '{session.get('state')}' is not awaiting readback acknowledgement.",
        }
    if nonce is not None:
        expected_nonce = str(session.get("ack_nonce") or "").strip()
        provided_nonce = str(nonce).strip()
        if not expected_nonce or not hmac.compare_digest(
            provided_nonce.encode("utf-8"), expected_nonce.encode("utf-8")
        ):
            return {"ok": False, "error": "Invalid readback acknowledgement nonce."}

    session["state"] = "readback_sent"
    return {
        "ok": True,
        "state": session["state"],
        "readback_version": current_ver,
    }


def _clean_utterance(text: str) -> str:
    return _sanitize_text(text, preserve_intra_token=True)


def _has_deny_word(words: list[str]) -> bool:
    for i, w in enumerate(words):
        if w not in _DENY_WORDS:
            continue
        if w == "no" and i > 0 and i + 1 < len(words):
            prev_w = words[i - 1]
            next_w = words[i + 1]
            if prev_w in _FIELD_NO_PREFIXES and _ID_TOKEN_RE.match(next_w) and _HAS_DIGIT_RE.search(next_w):
                continue
        return True
    return False


def _match_locality_span(span: list[str], needle_map: dict[tuple[str, ...], str]) -> str | None:
    key = tuple(span)
    direct = needle_map.get(key)
    if direct is not None:
        return direct
    last = span[-1]
    if not _TELUGU_CHAR_RE.search(last):
        return None
    for sfx in _TELUGU_LOC_SUFFIXES:
        if last.endswith(sfx):
            stem = last[: -len(sfx)]
            if len(stem) >= 2:
                cand_key = tuple(span[:-1] + [stem])
                hit = needle_map.get(cand_key)
                if hit is not None:
                    return hit
    return None


def _find_known_locality_in_text(cleaned_text: str, rules: dict[str, Any]) -> str | None:
    """Search cleaned text for known localities/aliases, preferring the last non-negated match."""
    sanitized = _sanitize_text(cleaned_text, preserve_intra_token=False).lower()
    tokens = sanitized.split()
    if not tokens:
        return None

    alias_lookup, known_lookup = _build_locality_lookups(rules)
    needle_map: dict[tuple[str, ...], str] = {}
    for key, canonical in alias_lookup.items():
        nt = tuple(key.split())
        if nt:
            needle_map[nt] = canonical
    for key, item in known_lookup.items():
        name = str(item.get("name", "")).strip()
        nt = tuple(key.split())
        if nt and name:
            needle_map[nt] = name

    max_len = max((len(nt) for nt in needle_map), default=0)
    if max_len == 0:
        return None

    matches: list[tuple[int, int, str]] = []
    i = 0
    n = len(tokens)
    while i < n:
        best: tuple[int, str] | None = None
        upper = min(max_len, n - i)
        for length in range(upper, 0, -1):
            canonical = _match_locality_span(tokens[i : i + length], needle_map)
            if canonical is not None:
                best = (length, canonical)
                break
        if best is not None:
            length, canonical = best
            matches.append((i, i + length, canonical))
            i += length
        else:
            i += 1

    if not matches:
        return None

    consumed_neg_indices: set[int] = set()
    non_negated: list[tuple[int, int, str]] = []
    for start, end, canonical in matches:
        prev_idx = start - 1
        prev_tok = tokens[prev_idx] if prev_idx >= 0 else ""
        next_idx = end
        next_tok = tokens[next_idx] if next_idx < n else ""

        if next_tok in _NEG_AFTER:
            consumed_neg_indices.add(next_idx)
            continue
        if prev_tok in _STRONG_NEG_BEFORE:
            continue
        # Leading deny word at start == 1 (e.g. "కాదు, దువ్వాడ") should NOT negate the sole correction.
        if prev_tok in _SOFT_NEG_BEFORE and start > 1 and prev_idx not in consumed_neg_indices:
            continue
        non_negated.append((start, end, canonical))

    if not non_negated:
        return None
    return non_negated[-1][2]


def _has_urgent_keyword(text: str) -> bool:
    s = unicodedata.normalize("NFC", str(text or ""))
    if not s.strip():
        return False
    for m in _URGENT_EN_RE.finditer(s):
        prefix = s[max(0, m.start() - 32) : m.start()]
        if not _URGENT_EN_NEG_PREFIX_RE.search(prefix):
            return True
    for term in _URGENT_TE_TERMS:
        start = 0
        while True:
            idx = s.find(term, start)
            if idx < 0:
                break
            prefix = s[max(0, idx - 24) : idx]
            suffix = s[idx + len(term) : idx + len(term) + 24]
            if not _URGENT_TE_NEG_PREFIX_RE.search(prefix) and not _URGENT_TE_LANDMARK_SUFFIX_RE.search(suffix):
                return True
            start = idx + len(term)
    for term in _URGENT_HI_TERMS:
        start = 0
        while True:
            idx = s.find(term, start)
            if idx < 0:
                break
            prefix = s[max(0, idx - 24) : idx]
            suffix = s[idx + len(term) : idx + len(term) + 24]
            if not _URGENT_HI_NEG_PREFIX_RE.search(prefix) and not _URGENT_HI_LANDMARK_SUFFIX_RE.search(suffix):
                return True
            start = idx + len(term)
    return False


def classify_reply(text: str, lang: str = "en-IN", rules: dict[str, Any] | None = None) -> dict[str, Any]:
    """Classify a citizen's reply after readback using strict whole-word / whole-utterance matching.

    Returns dict with 'intent' in {'confirm', 'deny', 'correction', 'other'}.
    - 'confirm': whole utterance, max 3 words, matching exact confirm phrases (NO 'ok').
    - 'correction': whole deny word + known locality or explicit field correction.
    - 'deny': whole deny word without correction value.
    - 'other': everything else (cancels confirmation).
    """
    cleaned = _clean_utterance(text)
    if not cleaned:
        return {"intent": "other"}

    low = cleaned.lower()
    words = low.split()

    # 1. Whole-utterance confirm check (max 3 words, exact match only; never substring, never 'ok')
    if len(words) <= 3 and low in _CONFIRM_PHRASES:
        return {"intent": "confirm"}

    # 2. Check for whole deny word (splitting '-'/'/'/'.' so e.g. 'no-gajuwaka' is detected;
    #    ignoring '<field> no <identifier>' abbreviations like 'door no 12-4').
    split_words = _sanitize_text(text, preserve_intra_token=False).lower().split()
    if _has_deny_word(split_words):
        data = rules if rules is not None else load_rules()
        matched_locality = _find_known_locality_in_text(cleaned, data)
        if matched_locality:
            return {
                "intent": "correction",
                "field": "village",
                "value": matched_locality,
            }

        m_house = _HOUSE_RE.search(cleaned)
        if m_house:
            house_val = m_house.group(1).translate(_DEVANAGARI_DIGITS).strip("./-")
            if house_val:
                return {
                    "intent": "correction",
                    "field": "house_no",
                    "value": house_val,
                }

        return {"intent": "deny"}

    return {"intent": "other"}


def apply_correction(session: dict[str, Any], field: str, value: str, rules: dict[str, Any] | None = None) -> dict[str, Any]:
    """Update only the named field, rebuild readback with a new version, and set readback_pending."""
    data = rules if rules is not None else load_rules()
    fields = session.setdefault("fields", {})

    if field == "village":
        canonical, mandal, unlisted = normalize_locality(value, data)
        fields["village"] = canonical
        fields["mandal"] = mandal
        fields["unlisted_locality"] = unlisted
    elif field in ("house_no", "area_locality", "damage_summary", "mandal"):
        cleaned_val = str(value or "").strip()
        fields[field] = cleaned_val
        if field == "damage_summary" and _has_urgent_keyword(cleaned_val):
            fields["urgent"] = True

    return build_readback(session, rules=data)


def handle_readback_reply(session: dict[str, Any], text: str, rules: dict[str, Any] | None = None) -> dict[str, Any]:
    """Process a citizen utterance when session is in readback_sent (or readback_pending)."""
    state = session.get("state")
    if state not in ("readback_pending", "readback_sent"):
        return {
            "intent": "ignored",
            "confirmed": False,
            "state": state,
            "reason": "not_awaiting_readback",
        }

    lang = session.get("language") or "en-IN"
    cleaned = _clean_utterance(text)
    res = classify_reply(text, lang=lang, rules=rules)
    intent = res["intent"]

    if intent == "confirm":
        if state == "readback_sent":
            ver = int(session.get("readback_version") or 0)
            if ver <= 0:
                return {
                    "intent": "confirm",
                    "confirmed": False,
                    "state": state,
                    "reason": "invalid_readback_version",
                }
            session["voice_confirmed_version"] = ver
            return {
                "intent": "confirm",
                "confirmed": True,
                "state": session["state"],
                "readback_version": ver,
            }
        return {
            "intent": "confirm",
            "confirmed": False,
            "state": state,
            "reason": "readback_not_acknowledged",
        }

    if intent == "correction":
        rb = apply_correction(session, res["field"], res["value"], rules=rules)
        return {
            "intent": "correction",
            "field": res["field"],
            "value": res["value"],
            "readback": rb,
            "state": session["state"],
        }

    if intent == "other":
        # Do NOT roll back readback_pending on empty/punctuation/noise/"other" replies.
        if state == "readback_pending":
            return {
                "intent": "other",
                "confirmed": False,
                "state": state,
                "reason": "readback_not_acknowledged",
            }
        if not cleaned:
            return {
                "intent": "other",
                "confirmed": False,
                "state": state,
                "reason": "empty_reply",
            }

    session["voice_confirmed_version"] = None
    session["ui_confirmed_version"] = None
    session["state"] = "intake"
    return {"intent": intent, "confirmed": False, "state": session["state"]}


def mark_ui_confirm(session: dict[str, Any], readback_version: int) -> dict[str, Any]:
    """Record an explicit UI Confirm button tap for the matching readback_version."""
    current_ver = int(session.get("readback_version") or 0)
    try:
        ver = int(readback_version)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Invalid readback_version."}

    if session.get("state") != "readback_sent":
        return {"ok": False, "error": f"Cannot confirm while state is '{session.get('state')}'."}
    if current_ver <= 0 or ver != current_ver:
        return {"ok": False, "error": f"readback_version mismatch (expected {current_ver}, got {ver})."}

    session["ui_confirmed_version"] = ver
    return {"ok": True, "readback_version": ver, "state": session["state"]}


def can_submit(session: dict[str, Any], readback_version: int) -> bool:
    """True ONLY when state is readback_sent, version matches, and voice or UI confirm matched that version."""
    try:
        ver = int(readback_version)
    except (TypeError, ValueError):
        return False
    current_ver = int(session.get("readback_version") or 0)
    if session.get("state") != "readback_sent":
        return False
    if current_ver <= 0 or ver != current_ver:
        return False
    return (
        session.get("voice_confirmed_version") == ver
        or session.get("ui_confirmed_version") == ver
    )
