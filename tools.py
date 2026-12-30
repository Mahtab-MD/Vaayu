"""Vaayu tool registry backed by relief_rules.json, sessions.json, and mock_data.json.

Security & Guardrails:
- create_damage_report takes NO citizen fields from the model; it reads the stored
  readback snapshot from session.py, rejects any field argument differing from the
  stored readback, and rejects unless session.can_submit() passes.
- There is NO mark_readback_done tool.
- update_report_status is NOT in TOOL_SCHEMAS and cannot be called by citizen voice/LLM.
  Official status updates happen only via update_report_status_official() from the
  authenticated PATCH /api/reports/{report_id}/status endpoint.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any, Callable
import unicodedata

import session as sess_mod

BASE_DIR = Path(__file__).resolve().parent
_SEED_DATA_PATH = BASE_DIR / "mock_data.json"
_IS_SERVERLESS = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
DATA_PATH = (
    Path(tempfile.gettempdir()) / "vaayu_mock_data.json"
    if _IS_SERVERLESS
    else _SEED_DATA_PATH
)
RULES_PATH = BASE_DIR / "relief_rules.json"
_LOCK = threading.Lock()
_IO_RETRIES = 5
_MAX_THUMB_BYTES = 60 * 1024
_IMAGE_DATA_URI_RE = re.compile(r"^data:image/(?:jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")
_ZW_RE = re.compile(r"[\u200b-\u200f\ufeff]")
_PUNCT_TO_SPACE_RE = re.compile(r"[.,!?;:\"'()\[\]{}।॥/\\\-–—…‘’“”]+")
_REPORT_ID_RE = re.compile(r"(?:VY|TM)-AP-(\d{4})-(\d+)")

VALID_STATUSES = ("Received", "Under review", "Verified", "Forwarded", "Closed")

TOOL_SCHEMAS: list[dict] = []
_TOOL_FUNCS: dict[str, Callable] = {}

_EMERGENCY_NUMBERS = frozenset({
    "112", "1070", "155251", "1912", "108", "104", "1902", "18004250101",
})

_DUP_PLACEHOLDERS = frozenset({
    "", "n/a", "na", "none", "nil", "null", "-", "--", "not provided", "unknown",
})

_FIELD_MAX_LEN = {
    "village": 120,
    "mandal": 120,
    "house_no": 120,
    "area_locality": 200,
    "damage_summary": 1000,
    "sector": 80,
    "language_code": 20,
}

# PII redaction regexes (applied in order: IFSC -> PAN -> Aadhaar -> IN mobile -> bank account).
_IFSC_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{4}0[A-Za-z0-9]{6}(?![A-Za-z0-9])")
_PAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])")
_AADHAAR_RE = re.compile(r"(?<![0-9])[0-9]{4}[\s\-]?[0-9]{4}[\s\-]?[0-9]{4}(?![0-9])")
_IN_MOBILE_RE = re.compile(
    r"(?<![0-9])(?:\+?91[\s\-]?|0)?[6-9](?:[0-9]{4}[\s\-]?[0-9]{5}|[0-9]{2}[\s\-][0-9]{3}[\s\-][0-9]{4})(?![0-9])"
)
_BANK_ACCT_RE = re.compile(r"(?<![0-9])[0-9]{9,18}(?![0-9])")

_URGENT_KEYWORDS = (
    # English
    "live wire", "electric shock", "snakebite", "ambulance",
    "injuries", "injured", "injury", "trapped", "bleeding", "medical", "emergency",
    "unconscious", "collapsing", "collapsed", "collapse", "drowning", "drowned",
    "urgent", "hospital", "rescue", "shock", "dead", "death", "missing",
    # Telugu
    "కరెంట్ షాక్", "గాయపడ్డాయి", "గాయాలు", "గాయం", "కూలిపోయింది",
    "అత్యవసరం", "ఆసుపత్రి", "ఆస్పత్రి", "చిక్కుకున్నారు", "రక్తస్రావం",
    "మృతి", "మునిగిపోయారు", "రక్షించండి",
    # Hindi
    "ढह गया", "घायल", "आपातकाल", "अस्पताल", "हॉस्पिटल", "खून",
    "फंसे", "बेहोश", "मौत", "करंट", "डूब", "इमरजेंसी",
)

_EN_NEGATION_RE = re.compile(r"(?:^|\s)(?:no|not|non|zero|without|never|deny)\s*$", re.IGNORECASE)
_EN_LANDMARK_RE = re.compile(
    r"(?:^|\s)(?:near|opposite|behind|beside|outside|next\s+to|towards|facing|past|at)\s+(?:the\s+)?$",
    re.IGNORECASE,
)
_LANDMARK_SENSITIVE_EN = frozenset({"hospital", "medical"})
_LANDMARK_SENSITIVE_NON_ASCII = frozenset({"ఆసుపత్రి", "ఆస్పత్రి", "अस्पताल", "हॉस्पिटल"})
_TE_NEGATIONS = ("లేవు", "లేదు", "కాదు")
_TE_LANDMARKS = ("దగ్గర", "పక్కన", "ఎదురుగా")
_HI_NEGATIONS = ("नहीं", "नही")
_HI_LANDMARKS = ("के पास", "के सामने", "के पीछे")

_SPECIFIC_AQUA_TOKENS = (
    "aquaculture", "pond", "ponds", "tank", "bund", "fish pond", "shrimp pond",
    "చెరువు", "చెరువులు", "तालाब",
)
_SPECIFIC_FISH_TOKENS = (
    "fisheries", "fisherman", "fishermen", "boat", "boats", "net", "nets",
    "harbour", "harbor", "పడవ", "వల", "వలలు", "మత్స్యకారులు", "మత్స్యకారుడు",
    "नाव", "जाल", "मछुआरे",
)

_VRO_VERIFY_SUFFIX = {
    "en": "(confirm locally with VRO)",
    "te": "(స్థానిక VRO తో నిర్ధారించుకోండి)",
    "hi": "(स्थानीय VRO से पुष्टि करें)",
}

_TENANT_NOTE_DEFAULT = {
    "en": "Tenant farmer guidance: carry CCRC or lease proof for VRO local verification (confirm exact requirement with Village Secretariat / VRO).",
    "te": "కౌలు రైతు సూచన: VRO స్థానిక పరిశీలన కోసం CCRC లేదా కౌలు ఆధారాన్ని తీసుకురండి (ఖచ్చితమైన అవసరాలను గ్రామ సచివాలయం / VRO తో నిర్ధారించుకోండి).",
    "hi": "किरायेदार किसान सूचना: VRO स्थानीय सत्यापन के लिए CCRC या पट्टा प्रमाण साथ रखें (सटीक आवश्यकता की पुष्टि ग्राम सचिवालय / VRO से करें)।",
}

_LANG_ALIASES = {
    "te": "te-IN",
    "te-in": "te-IN",
    "telugu": "te-IN",
    "తెలుగు": "te-IN",
    "en": "en-IN",
    "en-in": "en-IN",
    "english": "en-IN",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "hindi": "hi-IN",
    "हिंदी": "hi-IN",
    "हिन्दी": "hi-IN",
}


def register_tool(
    name: str,
    description: str,
    parameters: dict,
    required: list[str] | None = None,
):
    """Decorator to register a Python function as an LLM-callable tool."""
    req = list(required or [])
    params_copy = copy.deepcopy(parameters)
    assert name not in _TOOL_FUNCS, f"Duplicate tool registration: {name}"
    missing_req = set(req) - set(params_copy.keys())
    assert not missing_req, f"Tool '{name}' required keys missing from parameters: {missing_req}"

    schema = {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": params_copy,
            "required": req,
        },
    }

    def decorator(func: Callable) -> Callable:
        assert name not in _TOOL_FUNCS, f"Duplicate tool registration: {name}"
        TOOL_SCHEMAS.append(schema)
        _TOOL_FUNCS[name] = func
        return func

    return decorator


def load_rules() -> dict[str, Any]:
    return sess_mod.load_rules()


def _load_data_unlocked() -> list[dict]:
    for attempt in range(_IO_RETRIES):
        try:
            with open(DATA_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                raise ValueError(f"{DATA_PATH.name} must contain a JSON array.")
            return data
        except FileNotFoundError:
            if _IS_SERVERLESS and DATA_PATH != _SEED_DATA_PATH and _SEED_DATA_PATH.is_file():
                with open(_SEED_DATA_PATH, encoding="utf-8") as f:
                    data = json.load(f)
                return data if isinstance(data, list) else []
            return []
        except PermissionError:
            if attempt == _IO_RETRIES - 1:
                raise
            time.sleep(0.02 * (attempt + 1))
    return []


def load_data() -> list[dict]:
    with _LOCK:
        return _load_data_unlocked()


def _save_data_atomic(records: list[dict]) -> None:
    tmp = DATA_PATH.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(_IO_RETRIES):
            try:
                os.replace(tmp, DATA_PATH)
                return
            except PermissionError:
                if attempt == _IO_RETRIES - 1:
                    raise
                time.sleep(0.02 * (attempt + 1))
    except BaseException:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def _strip_large_fields(obj: Any) -> Any:
    """Recursively strip photo_thumbnail_b64 from dicts/lists for LLM/SSE payloads."""
    if isinstance(obj, dict):
        return {k: _strip_large_fields(v) for k, v in obj.items() if k != "photo_thumbnail_b64"}
    if isinstance(obj, list):
        return [_strip_large_fields(v) for v in obj]
    return copy.deepcopy(obj)


def _public_fields(fields: Any) -> dict[str, Any]:
    """Return session fields recursively stripped of large base64 photo thumbnails."""
    if not isinstance(fields, dict):
        return {}
    return _strip_large_fields(fields)


def _coerce_bool(val: Any) -> bool | None:
    """Strictly coerce bool / 0|1 / 'true'|'false'|'0'|'1'. Returns None on invalid input."""
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        if val == 1:
            return True
        if val == 0:
            return False
        return None
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1"):
            return True
        if low in ("false", "0"):
            return False
    return None


def _validate_gps(lat: Any, lng: Any) -> dict[str, float] | None:
    """Validate finite GPS coordinates within WGS84 bounds; reject booleans."""
    if isinstance(lat, bool) or isinstance(lng, bool):
        return None
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat_f) and math.isfinite(lng_f)):
        return None
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        return None
    return {"lat": lat_f, "lng": lng_f}


def _is_valid_image_data_uri(thumb: Any) -> bool:
    """Allow only jpeg/png/webp base64 data URIs <= 60 KB UTF-8 bytes."""
    if not isinstance(thumb, str):
        return False
    s = thumb.strip()
    if not s or len(s.encode("utf-8")) > _MAX_THUMB_BYTES:
        return False
    return bool(_IMAGE_DATA_URI_RE.fullmatch(s))


def _digits_only(text: str) -> str:
    return re.sub(r"[^0-9]", "", text)


def _redact_pii(text: str) -> str:
    """Mask Aadhaar, IFSC, PAN, Indian mobile, and bank account numbers while keeping house nos & helplines."""
    if not text:
        return ""
    out = _IFSC_RE.sub("[REDACTED-IFSC]", text)
    out = _PAN_RE.sub("[REDACTED-PAN]", out)

    def _mask_aadhaar(m: re.Match[str]) -> str:
        val = m.group(0)
        if _digits_only(val) in _EMERGENCY_NUMBERS:
            return val
        return "[REDACTED-AADHAAR]"

    def _mask_mobile(m: re.Match[str]) -> str:
        val = m.group(0)
        if _digits_only(val) in _EMERGENCY_NUMBERS:
            return val
        return "[REDACTED-PHONE]"

    def _mask_bank(m: re.Match[str]) -> str:
        val = m.group(0)
        if _digits_only(val) in _EMERGENCY_NUMBERS:
            return val
        return "[REDACTED-ACCOUNT]"

    out = _AADHAAR_RE.sub(_mask_aadhaar, out)
    out = _IN_MOBILE_RE.sub(_mask_mobile, out)
    out = _BANK_ACCT_RE.sub(_mask_bank, out)
    return out


def _clean_text_for_match(raw: Any) -> str:
    """NFC-normalize, strip zero-width chars, replace punctuation with spaces, lowercase & collapse."""
    s = unicodedata.normalize("NFC", str(raw or ""))
    s = _ZW_RE.sub("", s)
    s = _PUNCT_TO_SPACE_RE.sub(" ", s)
    return " ".join(s.lower().split())


def _match_token_boundary(token: str, cleaned_text: str) -> bool:
    norm_tok = _clean_text_for_match(token)
    if not norm_tok or not cleaned_text:
        return False
    if norm_tok.isascii():
        return bool(re.search(rf"\b{re.escape(norm_tok)}\b", cleaned_text))
    return bool(re.search(rf"(?:^|\s){re.escape(norm_tok)}(?=$|\s)", cleaned_text))


def _has_urgent_keyword(text: str) -> bool:
    """Detect urgent EN/TE/HI keywords with ASCII word boundaries and negation/landmark guards."""
    cleaned = _clean_text_for_match(text)
    if not cleaned:
        return False
    for kw in _URGENT_KEYWORDS:
        kw_clean = _clean_text_for_match(kw)
        if not kw_clean:
            continue
        if kw_clean.isascii():
            pat = re.compile(rf"\b{re.escape(kw_clean)}\b")
        else:
            pat = re.compile(re.escape(kw_clean))
        for m in pat.finditer(cleaned):
            before = cleaned[max(0, m.start() - 25):m.start()]
            after = cleaned[m.end():m.end() + 25]
            if kw_clean.isascii():
                if _EN_NEGATION_RE.search(before):
                    continue
                if kw_clean in _LANDMARK_SENSITIVE_EN and _EN_LANDMARK_RE.search(before):
                    continue
            else:
                after_strip = after.lstrip()
                if any(after_strip.startswith(neg) for neg in _TE_NEGATIONS + _HI_NEGATIONS):
                    continue
                if kw_clean in _LANDMARK_SENSITIVE_NON_ASCII and any(
                    after_strip.startswith(lm) for lm in _TE_LANDMARKS + _HI_LANDMARKS
                ):
                    continue
            return True
    return False


def _next_report_id(records: list[dict]) -> str:
    year = datetime.now(timezone.utc).year
    max_num = 0
    for rec in records:
        rid = str(rec.get("id", "")).strip()
        m = _REPORT_ID_RE.fullmatch(rid)
        if m and int(m.group(1)) == year:
            max_num = max(max_num, int(m.group(2)))
    return f"VY-AP-{year}-{max_num + 1:04d}"


def _flatten_aliases(raw_aliases: Any) -> list[str]:
    """Flatten aliases whether stored as a per-language dict or a flat list."""
    out: list[str] = []
    if isinstance(raw_aliases, dict):
        for vals in raw_aliases.values():
            if isinstance(vals, list):
                out.extend(str(a).strip().lower() for a in vals if str(a).strip())
            elif isinstance(vals, str) and vals.strip():
                out.append(vals.strip().lower())
    elif isinstance(raw_aliases, list):
        out.extend(str(a).strip().lower() for a in raw_aliases if str(a).strip())
    return out


def _sector_labels_dict(sec_info: dict[str, Any]) -> dict[str, str]:
    raw = sec_info.get("labels") or sec_info.get("label") or {}
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if isinstance(v, str) and v.strip()}


def _localize_scalar(val: Any, short_lang: str) -> tuple[str, bool]:
    """Extract localized string and hi_verify flag from either a string or {en, te, hi} dict."""
    if isinstance(val, dict):
        picked = val.get(short_lang)
        hi_verify = bool(short_lang == "hi" and picked and val.get("hi_verify"))
        if not picked:
            picked = val.get("en") or ""
        return str(picked).strip(), hi_verify
    if val is None:
        return "", False
    return str(val).strip(), False


def _localize_questions(raw_qs: Any, short_lang: str) -> list[str]:
    """Normalize address_questions (dict of field->lang->text) or damage_questions (list of dicts)."""
    if isinstance(raw_qs, dict):
        if short_lang in raw_qs and isinstance(raw_qs[short_lang], list):
            return [str(q) for q in raw_qs[short_lang]]
        if "en" in raw_qs and isinstance(raw_qs["en"], list):
            return [str(q) for q in raw_qs["en"]]
        out = []
        for val in raw_qs.values():
            if isinstance(val, dict):
                q = val.get(short_lang) or val.get("en")
                if isinstance(q, str) and q.strip():
                    out.append(q.strip())
        return out
    if isinstance(raw_qs, list):
        out = []
        for item in raw_qs:
            if isinstance(item, dict):
                q = item.get(short_lang) or item.get("en")
                if isinstance(q, str) and q.strip():
                    out.append(q.strip())
            elif isinstance(item, str) and item.strip():
                out.append(item.strip())
        return out
    return []


def _questions_have_hi_verify(raw_qs: Any) -> bool:
    if isinstance(raw_qs, dict):
        return any(isinstance(v, dict) and bool(v.get("hi_verify")) for v in raw_qs.values())
    if isinstance(raw_qs, list):
        return any(isinstance(v, dict) and bool(v.get("hi_verify")) for v in raw_qs)
    return False


def _norm_dup_field(val: Any) -> str:
    cleaned = _clean_text_for_match(val)
    if cleaned in _DUP_PLACEHOLDERS:
        return ""
    return cleaned


def _is_possible_duplicate(
    records: list[dict[str, Any]],
    sector_key: str,
    house_no: str,
    area_locality: str,
    village: str = "",
) -> bool:
    """Flag a possible duplicate when sector, house_no, area_locality (and village if given) match."""
    sec_l = _clean_text_for_match(sector_key)
    h_l = _norm_dup_field(house_no)
    a_l = _norm_dup_field(area_locality)
    v_l = _norm_dup_field(village)
    if not (sec_l and h_l and a_l):
        return False
    for r in records:
        if str(r.get("status", "")).strip().lower() == "closed":
            continue
        if (
            _clean_text_for_match(r.get("sector", "")) == sec_l
            and _norm_dup_field(r.get("house_no", "")) == h_l
            and _norm_dup_field(r.get("area_locality", "")) == a_l
        ):
            if v_l and _norm_dup_field(r.get("village", "")) != v_l:
                continue
            return True
    return False


def _resolve_sector(raw_sector: str, rules: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
    """Resolve raw sector input to one of the 9 fixed sectors or return a disambiguation payload."""
    cleaned = _clean_text_for_match(raw_sector)
    if not cleaned:
        return None, None

    sectors: dict[str, Any] = rules.get("sectors") or {}

    # Exact canonical key match first (e.g. "aquaculture" or "fisheries" directly skips disambiguation)
    if cleaned in sectors:
        return cleaned, None

    # Disambiguation check for ambiguous aquatic/fish phrasing
    disamb = (rules.get("disambiguation_rules") or {}).get("aquatic_fish") or {}
    triggers = [str(t) for t in (disamb.get("triggers") or [])]
    specific_aqua = any(_match_token_boundary(w, cleaned) for w in _SPECIFIC_AQUA_TOKENS)
    specific_fish = any(_match_token_boundary(w, cleaned) for w in _SPECIFIC_FISH_TOKENS)
    has_trigger = any(_match_token_boundary(t, cleaned) for t in triggers)
    if (specific_aqua and specific_fish) or (has_trigger and not (specific_aqua ^ specific_fish)):
        return None, disamb

    # Global longest-alias match across all 9 sectors (not dict-order early return)
    exact_matches: list[tuple[int, int, str]] = []
    boundary_matches: list[tuple[int, int, str]] = []
    for idx, (key, info) in enumerate(sectors.items()):
        aliases = _flatten_aliases(info.get("aliases"))
        labels = [v for v in _sector_labels_dict(info).values()]
        candidates = {_clean_text_for_match(c) for c in aliases + labels}
        candidates.discard("")
        for cand in candidates:
            if cleaned == cand:
                exact_matches.append((len(cand), -idx, key))
            elif _match_token_boundary(cand, cleaned):
                boundary_matches.append((len(cand), -idx, key))

    if exact_matches:
        return max(exact_matches)[2], None
    if boundary_matches:
        return max(boundary_matches)[2], None

    return None, None


def _mutate_session(session_id: str, mutator: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
    """Run read-modify-save atomically via session.mutate_session when available."""
    if hasattr(sess_mod, "mutate_session"):
        return sess_mod.mutate_session(session_id, mutator)
    sess = sess_mod.get_session(session_id)
    mutator(sess)
    return sess_mod.save_session(sess)


# ---------- Registered Citizen-Facing Tools ----------

@register_tool(
    name="set_language",
    description="Set the citizen's preferred language (te-IN, en-IN, or hi-IN) and switch the screen language.",
    parameters={
        "language_code": {
            "type": "string",
            "description": "Language code: 'te-IN' (Telugu), 'en-IN' (English), or 'hi-IN' (Hindi).",
            "enum": ["te-IN", "en-IN", "hi-IN"],
        },
    },
    required=["language_code"],
)
def set_language(language_code: str, session_id: str = "default") -> dict[str, Any]:
    raw = str(language_code or "").strip().lower()
    lang = _LANG_ALIASES.get(raw)
    if not lang:
        return {
            "ok": False,
            "error": f"Unsupported language '{language_code}'. Choose te-IN, en-IN, or hi-IN.",
        }

    out: dict[str, Any] = {}

    def _apply(sess: dict[str, Any]) -> dict[str, Any]:
        sess["language"] = lang
        if sess.get("state") not in ("sector_open", "intake", "readback_pending", "readback_sent"):
            if sess.get("state") == "confirmed":
                sess["sector"] = ""
                sess["fields"] = sess_mod.fresh_fields_dict()
                sess["readback_version"] = 0
                sess["readback_text"] = ""
                sess["readback_fields"] = {}
                sess["voice_confirmed_version"] = None
                sess["ui_confirmed_version"] = None
            sess["state"] = "language_chosen"
        out["state"] = sess["state"]
        return sess

    _mutate_session(session_id, _apply)
    return {
        "ok": True,
        "language_code": lang,
        "state": out["state"],
        "ui_action": {"type": "set_language", "language_code": lang},
    }


@register_tool(
    name="open_sector",
    description="Open one of the 9 fixed cyclone damage sectors and return its guided intake questions.",
    parameters={
        "sector": {
            "type": "string",
            "description": "Sector name or citizen phrase (e.g. agriculture, housing, health_relief, aquaculture, fisheries, livestock, water_supply, roads_infra, electricity_comm).",
        },
    },
    required=["sector"],
)
def open_sector(sector: str, session_id: str = "default") -> dict[str, Any]:
    if not isinstance(sector, str):
        return {"ok": False, "error": "Invalid sector parameter; expected a string."}
    rules = load_rules()
    sess_view = sess_mod.get_session(session_id)
    lang = sess_view.get("language") or "en-IN"
    short_lang = lang.split("-")[0]

    sector_key, disamb = _resolve_sector(sector, rules)
    if disamb is not None:
        q_map = disamb.get("question") or {}
        question = str(q_map.get(short_lang) or q_map.get("en") or "Do you mean Aquaculture or Fisheries?")
        res: dict[str, Any] = {
            "ok": False,
            "needs_disambiguation": True,
            "options": disamb.get("options") or ["aquaculture", "fisheries"],
            "question": question,
            "ui_action": {
                "type": "disambiguate_sector",
                "options": disamb.get("options") or ["aquaculture", "fisheries"],
                "question": question,
            },
        }
        if short_lang == "hi" and q_map.get("hi_verify"):
            res["hi_verify"] = True
            res["ui_action"]["hi_verify"] = True
        return res

    if not sector_key:
        valid_keys = list((rules.get("sectors") or {}).keys())
        return {
            "ok": False,
            "error": f"Unknown sector '{sector}'. Valid sectors: {', '.join(valid_keys)}.",
        }

    sec_info = rules["sectors"][sector_key]
    out: dict[str, Any] = {}

    def _apply(sess: dict[str, Any]) -> dict[str, Any]:
        prev_gps = copy.deepcopy((sess.get("fields") or {}).get("gps"))
        sess["sector"] = sector_key
        sess["fields"] = sess_mod.fresh_fields_dict(preserve_gps=prev_gps)
        if sec_info.get("urgent_default"):
            sess["fields"]["urgent"] = True
        sess["state"] = "sector_open"
        sess["readback_version"] = 0
        sess["readback_text"] = ""
        sess["readback_fields"] = {}
        sess["voice_confirmed_version"] = None
        sess["ui_confirmed_version"] = None
        out["state"] = sess["state"]
        out["short_lang"] = (sess.get("language") or "en-IN").split("-")[0]
        return sess

    _mutate_session(session_id, _apply)
    short_lang = out["short_lang"]

    addr_qs = _localize_questions(sec_info.get("address_questions"), short_lang)
    dmg_qs = _localize_questions(sec_info.get("damage_questions"), short_lang)
    raw_labels = sec_info.get("labels") or sec_info.get("label") or {}
    labels_map = _sector_labels_dict(sec_info)
    label = labels_map.get(short_lang) or labels_map.get("en") or sector_key
    hi_verify = bool(
        short_lang == "hi"
        and (
            (isinstance(raw_labels, dict) and raw_labels.get("hi_verify"))
            or _questions_have_hi_verify(sec_info.get("address_questions"))
            or _questions_have_hi_verify(sec_info.get("damage_questions"))
        )
    )

    payload: dict[str, Any] = {
        "ok": True,
        "sector": sector_key,
        "sector_label": label,
        "state": out["state"],
        "address_questions": addr_qs,
        "damage_questions": dmg_qs,
        "ui_action": {
            "type": "open_sector",
            "sector": sector_key,
            "sector_label": label,
        },
    }
    if hi_verify:
        payload["hi_verify"] = True
        payload["ui_action"]["hi_verify"] = True
    return payload


@register_tool(
    name="fill_complaint_fields",
    description="Update citizen damage intake fields in the current session, normalize village/locality names, and optionally prepare the readback for verification.",
    parameters={
        "village": {"type": "string", "description": "Village or locality name spoken by the citizen."},
        "mandal": {"type": "string", "description": "Mandal name if explicitly provided."},
        "house_no": {"type": "string", "description": "House number or landmark number."},
        "area_locality": {"type": "string", "description": "Street, ward, colony, or landmark."},
        "damage_summary": {"type": "string", "description": "Concise summary of cyclone damage reported."},
        "is_tenant_farmer": {"type": "boolean", "description": "True if the citizen is a tenant farmer (Agriculture only)."},
        "filed_by_volunteer": {"type": "boolean", "description": "True if a volunteer/family member is filing on behalf of the citizen."},
        "urgent": {"type": "boolean", "description": "True if immediate medical or rescue danger is reported."},
        "gps_lat": {"type": "number", "description": "Optional GPS latitude (-90 to 90).", "minimum": -90, "maximum": 90},
        "gps_lng": {"type": "number", "description": "Optional GPS longitude (-180 to 180).", "minimum": -180, "maximum": 180},
        "photo_skipped": {"type": "boolean", "description": "True if citizen chose to skip photo."},
        "ready_for_readback": {"type": "boolean", "description": "Set true once address and damage details are collected to generate the readback for confirmation."},
    },
    required=[],
)
def fill_complaint_fields(
    village: str | None = None,
    mandal: str | None = None,
    house_no: str | None = None,
    area_locality: str | None = None,
    damage_summary: str | None = None,
    is_tenant_farmer: bool | None = None,
    filed_by_volunteer: bool | None = None,
    urgent: bool | None = None,
    gps_lat: float | None = None,
    gps_lng: float | None = None,
    photo_skipped: bool | None = None,
    ready_for_readback: bool = False,
    session_id: str = "default",
) -> dict[str, Any]:
    rules = load_rules()
    do_readback = bool(_coerce_bool(ready_for_readback))
    out: dict[str, Any] = {}

    def _cap(val: str, field_name: str) -> str:
        limit = _FIELD_MAX_LEN.get(field_name, 200)
        return val[:limit]

    def _apply(sess: dict[str, Any]) -> dict[str, Any]:
        sector_key = sess.get("sector") or ""
        if not sector_key:
            out["error"] = "No sector is open yet. Call open_sector first."
            return sess
        if sess.get("state") == "confirmed":
            out["error"] = "Report is already confirmed. Call open_sector to start a new report."
            return sess

        sec_info = (rules.get("sectors") or {}).get(sector_key) or {}
        urgent_default = bool(sec_info.get("urgent_default"))
        fields = sess.setdefault("fields", {})
        changed = False

        def _set_field(key: str, val: Any) -> None:
            nonlocal changed
            if fields.get(key) != val:
                fields[key] = val
                changed = True

        explicit_mandal = (
            _cap(_redact_pii(str(mandal).strip()), "mandal")
            if mandal is not None and str(mandal).strip()
            else ""
        )

        if village is not None and str(village).strip():
            raw_v = _cap(str(village).strip(), "village")
            canonical, norm_mandal, unlisted = sess_mod.normalize_locality(raw_v, rules)
            if unlisted:
                canonical = _redact_pii(canonical)
            _set_field("village", canonical)
            _set_field("unlisted_locality", bool(unlisted))
            if not explicit_mandal:
                _set_field("mandal", norm_mandal)

        if explicit_mandal:
            _set_field("mandal", explicit_mandal)

        if house_no is not None and str(house_no).strip():
            _set_field("house_no", _cap(_redact_pii(str(house_no).strip()), "house_no"))
        if area_locality is not None and str(area_locality).strip():
            _set_field("area_locality", _cap(_redact_pii(str(area_locality).strip()), "area_locality"))
        if damage_summary is not None and str(damage_summary).strip():
            _set_field("damage_summary", _cap(_redact_pii(str(damage_summary).strip()), "damage_summary"))

        if is_tenant_farmer is not None:
            b_val = _coerce_bool(is_tenant_farmer)
            if b_val is not None:
                _set_field("is_tenant_farmer", b_val)

        if filed_by_volunteer is not None:
            b_val = _coerce_bool(filed_by_volunteer)
            if b_val is not None:
                _set_field("filed_by_volunteer", b_val)

        if urgent is not None:
            b_val = _coerce_bool(urgent)
            if b_val is True:
                _set_field("urgent", True)
            elif b_val is False and not urgent_default:
                _set_field("urgent", False)

        if gps_lat is not None and gps_lng is not None:
            gps_val = _validate_gps(gps_lat, gps_lng)
            if gps_val is not None:
                _set_field("gps", gps_val)

        # NOTE: photo_attached is intentionally NOT accepted from LLM tool calls;
        # only POST /api/session/photo can set photo_attached.
        if photo_skipped is not None:
            b_skip = _coerce_bool(photo_skipped)
            if b_skip is True and not fields.get("photo_attached"):
                _set_field("photo_skipped", True)
            elif b_skip is False:
                _set_field("photo_skipped", False)

        # Auto-detect urgent emergency phrasing in damage summary (and preserve urgent_default)
        if urgent_default or _has_urgent_keyword(str(fields.get("damage_summary") or "")):
            if not fields.get("urgent"):
                _set_field("urgent", True)

        out["pub_fields"] = _public_fields(fields)

        if changed:
            sess["voice_confirmed_version"] = None
            sess["ui_confirmed_version"] = None

        if do_readback:
            rb = sess_mod.build_readback(sess, rules=rules)
            out["state"] = sess["state"]
            out["readback"] = rb
            return sess

        if changed:
            sess["state"] = "intake"
        out["state"] = sess.get("state") or "intake"
        out["changed"] = changed
        return sess

    _mutate_session(session_id, _apply)

    if "error" in out:
        return {"ok": False, "error": out["error"]}

    if do_readback and "readback" in out:
        rb = out["readback"]
        return {
            "ok": True,
            "state": out["state"],
            "fields": out["pub_fields"],
            "readback_text": rb["readback_text"],
            "readback_version": rb["readback_version"],
            "ui_action": {
                "type": "show_readback",
                "readback_text": rb["readback_text"],
                "readback_version": rb["readback_version"],
                "fields": _public_fields(rb["readback_fields"]),
            },
        }

    return {
        "ok": True,
        "state": out["state"],
        "fields": out["pub_fields"],
        "ui_action": {
            "type": "fill_fields",
            "fields": out["pub_fields"],
        },
    }


@register_tool(
    name="prompt_photo_upload",
    description="Prompt the citizen to take or upload a photo of the damage, or skip the photo.",
    parameters={},
    required=[],
)
def prompt_photo_upload(session_id: str = "default") -> dict[str, Any]:
    sess = sess_mod.get_session(session_id)
    lang = sess.get("language") or "en-IN"
    prompts = {
        "te-IN": "దయచేసి నష్టం ఫోటో తీసి అప్‌లోడ్ చేయండి, లేదా 'Skip photo' నొక్కండి.",
        "hi-IN": "कृपया नुकसान की फोटो लेकर अपलोड करें, या 'Skip photo' दबाएं।",
        "en-IN": "Please take or upload a photo of the damage, or tap Skip photo to continue.",
    }
    return {
        "ok": True,
        "message": prompts.get(lang, prompts["en-IN"]),
        "ui_action": {
            "type": "prompt_photo_upload",
            "message": prompts.get(lang, prompts["en-IN"]),
        },
    }


def _normalize_for_match(text: str) -> str:
    s = unicodedata.normalize("NFC", str(text or ""))
    s = _ZW_RE.sub("", s)
    s = _PUNCT_TO_SPACE_RE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _match_sub_case(
    sec: dict[str, Any],
    sector_key: str,
    sub_case: str | None = None,
    query: str | None = None,
    is_tenant: bool = False,
    damage_summary: str = "",
) -> dict[str, Any] | None:
    sub_cases = sec.get("sub_cases")
    if not isinstance(sub_cases, list) or not sub_cases:
        return None

    # 1. Exact ID match if caller passed sub_case
    if isinstance(sub_case, str) and sub_case.strip():
        want = sub_case.strip().lower()
        for sc in sub_cases:
            if isinstance(sc, dict) and str(sc.get("id") or "").strip().lower() == want:
                return sc

    # 2. Agriculture tenant-farmer auto-selects crop_loss_tenant
    if sector_key == "agriculture" and is_tenant:
        for sc in sub_cases:
            if isinstance(sc, dict) and sc.get("id") == "crop_loss_tenant":
                return sc

    # 3. Deterministic keyword overlap across query + sub_case + damage_summary
    hay_raw = " ".join(
        p.strip() for p in (str(query or ""), str(sub_case or ""), str(damage_summary or "")) if p and p.strip()
    )
    if hay_raw:
        hay_norm = _normalize_for_match(hay_raw)
        hay_lower = hay_raw.lower()
        best_sc: dict[str, Any] | None = None
        best_score = 0
        for sc in sub_cases:
            if not isinstance(sc, dict):
                continue
            score = 0
            for kw in sc.get("keywords") or []:
                kw_s = str(kw or "").strip()
                if not kw_s:
                    continue
                kw_norm = _normalize_for_match(kw_s)
                if not kw_norm:
                    continue
                if kw_norm.isascii():
                    if re.search(rf"(?<![a-z0-9]){re.escape(kw_norm)}(?![a-z0-9])", hay_norm):
                        score += 2 + len(kw_norm.split())
                else:
                    if kw_s.lower() in hay_lower or kw_norm in hay_norm:
                        score += 3 + len(kw_norm.split())
            if score > best_score:
                best_score = score
                best_sc = sc
        if best_sc is not None and best_score > 0:
            return best_sc

    # 4. Graceful fallback when caller supplied an unknown sub_case (do not guess misleadingly)
    return None


def _localized_list(raw: Any, short_lang: str) -> list[str]:
    if isinstance(raw, dict):
        items = raw.get(short_lang) or raw.get("en") or []
    elif isinstance(raw, list):
        items = raw
    else:
        return []
    out: list[str] = []
    for it in items:
        if isinstance(it, str) and it.strip():
            out.append(it.strip())
        elif isinstance(it, dict):
            txt, _ = _localize_scalar(it, short_lang)
            if txt:
                out.append(txt)
    return out


@register_tool(
    name="get_relief_guidance",
    description="Return checked post-cyclone relief guidance, sub-case details, documents checklist, citizen steps, official process timeline, office name, and helpline numbers strictly from static relief_rules.json.",
    parameters={
        "sector": {
            "type": "string",
            "description": "Optional sector key; defaults to the session's active sector.",
        },
        "sub_case": {
            "type": "string",
            "description": "Optional sub-case id (e.g., crop_loss_tenant, live_wire_pole, severe_collapse).",
        },
        "query": {
            "type": "string",
            "description": "Optional citizen question or damage keywords to match the best sub-case.",
        },
        "is_tenant_farmer": {
            "type": "boolean",
            "description": "Optional flag for tenant farmer CCRC note (Agriculture).",
        },
    },
    required=[],
)
def get_relief_guidance(
    sector: str | None = None,
    is_tenant_farmer: bool | None = None,
    sub_case: str | None = None,
    query: str | None = None,
    language: str | None = None,
    session_id: str = "default",
) -> dict[str, Any]:
    if sector is not None and not isinstance(sector, str):
        return {"ok": False, "error": "Invalid sector parameter; expected a string."}

    rules = load_rules()
    sess = sess_mod.get_session(session_id)
    lang = (language if isinstance(language, str) and language.strip() else (sess.get("language") or "en-IN"))
    short_lang = lang.split("-")[0].lower()
    if short_lang not in ("en", "te", "hi"):
        short_lang = "en"

    target_sector = (sector if isinstance(sector, str) and sector.strip() else str(sess.get("sector") or "")).strip().lower()
    sectors = rules.get("sectors") or {}
    if target_sector not in sectors:
        resolved, _ = _resolve_sector(target_sector, rules)
        target_sector = resolved or ""
    if target_sector not in sectors:
        return {"ok": False, "error": "Please specify a valid sector for relief guidance."}

    sec = sectors[target_sector]
    rg = sec.get("relief_guidance") or {}
    hi_verify_any = False

    eligibility, hv = _localize_scalar(rg.get("eligibility_note") or rg.get("eligibility") or "", short_lang)
    hi_verify_any = hi_verify_any or hv

    coerced_tenant = _coerce_bool(is_tenant_farmer) if is_tenant_farmer is not None else None
    sess_fields = sess.get("fields") or {}
    tenant = coerced_tenant if coerced_tenant is not None else bool(sess_fields.get("is_tenant_farmer", False))
    sess_damage = str(sess_fields.get("damage_summary") or "")

    verify_suffix = _VRO_VERIFY_SUFFIX.get(short_lang, _VRO_VERIFY_SUFFIX["en"])

    def _format_doc_list(raw_docs: Any) -> list[str]:
        nonlocal hi_verify_any
        if isinstance(raw_docs, dict):
            if short_lang == "hi" and raw_docs.get("hi") and raw_docs.get("hi_verify"):
                hi_verify_any = True
            items = raw_docs.get(short_lang) or raw_docs.get("en") or []
        elif isinstance(raw_docs, list):
            items = raw_docs
        else:
            items = []
        cleaned_docs: list[str] = []
        for item in items:
            if isinstance(item, dict):
                raw_txt = item.get("text")
                if raw_txt is None and any(k in item for k in ("en", "te", "hi")):
                    txt, item_hv = _localize_scalar(item, short_lang)
                else:
                    txt, item_hv = _localize_scalar(raw_txt, short_lang)
                    if short_lang == "hi" and item.get("hi_verify"):
                        item_hv = True
                hi_verify_any = hi_verify_any or item_hv
                if txt:
                    if item.get("verify"):
                        cleaned_docs.append(f"{txt} {verify_suffix}")
                    else:
                        cleaned_docs.append(txt)
            elif isinstance(item, str) and item.strip():
                cleaned_docs.append(item.strip())
        return cleaned_docs

    if tenant and rg.get("documents_tenant"):
        docs = _format_doc_list(rg.get("documents_tenant"))
    else:
        docs = _format_doc_list(rg.get("documents_owner") or rg.get("documents"))

    office_raw = rg.get("office") or (rules.get("_meta") or {}).get("generic_office") or "Village Secretariat / VRO"
    office, hv = _localize_scalar(office_raw, short_lang)
    hi_verify_any = hi_verify_any or hv

    helplines = rg.get("helplines") or []

    immediate_action, hv = _localize_scalar(rg.get("immediate_action") or "", short_lang)
    hi_verify_any = hi_verify_any or hv

    tenant_note = ""
    if tenant:
        raw_tn = rg.get("tenant_note")
        if raw_tn:
            tenant_note, hv = _localize_scalar(raw_tn, short_lang)
            hi_verify_any = hi_verify_any or hv
        elif rg.get("documents_tenant"):
            tenant_note = _TENANT_NOTE_DEFAULT.get(short_lang, _TENANT_NOTE_DEFAULT["en"])

    disclaimer, hv = _localize_scalar((rules.get("_meta") or {}).get("disclaimer") or "", short_lang)
    hi_verify_any = hi_verify_any or hv

    matched_sc = _match_sub_case(
        sec,
        target_sector,
        sub_case=sub_case,
        query=query,
        is_tenant=tenant,
        damage_summary=sess_damage if (query is None and sub_case is None) else "",
    )
    all_sub_cases = [
        {
            "id": sc.get("id"),
            "title": _localize_scalar(sc.get("title") or "", short_lang)[0],
        }
        for sc in (sec.get("sub_cases") or [])
        if isinstance(sc, dict) and sc.get("id")
    ]

    result: dict[str, Any] = {
        "ok": True,
        "sector": target_sector,
        "eligibility": eligibility,
        "documents": docs,
        "office": office,
        "helplines": helplines,
        "immediate_action": immediate_action,
        "tenant_note": tenant_note,
        "disclaimer": disclaimer,
        "sibling_sub_cases": all_sub_cases,
    }

    if matched_sc is not None:
        sc_id = str(matched_sc.get("id") or "")
        sc_title, _ = _localize_scalar(matched_sc.get("title") or "", short_lang)
        sc_relief, _ = _localize_scalar(matched_sc.get("govt_relief_type") or "", short_lang)
        sc_docs = _localized_list(matched_sc.get("required_documents"), short_lang)
        sc_steps = _localized_list(matched_sc.get("citizen_steps"), short_lang)
        sc_office, _ = _localize_scalar(matched_sc.get("office_and_dept") or "", short_lang)
        sc_timeline, _ = _localize_scalar(matched_sc.get("typical_process_timeline") or "", short_lang)
        sc_safety, _ = _localize_scalar(matched_sc.get("safety_note") or "", short_lang)
        sc_helplines = matched_sc.get("helplines") or helplines

        result.update({
            "sub_case_id": sc_id,
            "sub_case_title": sc_title,
            "govt_relief_type": sc_relief,
            "required_documents": sc_docs,
            "citizen_steps": sc_steps,
            "office_and_dept": sc_office,
            "typical_process_timeline": sc_timeline,
            "safety_note": sc_safety,
            "auto_urgent": bool(matched_sc.get("auto_urgent", False)),
            "source": str(matched_sc.get("source") or ""),
            "verify": bool(matched_sc.get("verify", False)),
            "sibling_sub_cases": [s for s in all_sub_cases if s["id"] != sc_id],
        })
        if sc_relief:
            result["eligibility"] = sc_relief
        if sc_docs and not (target_sector == "agriculture" and tenant):
            result["documents"] = sc_docs
        if sc_office:
            result["office"] = sc_office
        if sc_helplines:
            result["helplines"] = sc_helplines
        if sc_safety and not immediate_action:
            result["immediate_action"] = sc_safety

    if hi_verify_any:
        result["hi_verify"] = True
    return result


# ---------- Server-Only Submission Helper (NOT in TOOL_SCHEMAS) ----------

def create_damage_report(
    readback_version: int,
    session_id: str = "default",
    **extra_args: Any,
) -> dict[str, Any]:
    rules = load_rules()
    try:
        ver_int = int(readback_version)
    except (TypeError, ValueError):
        return {"saved": False, "error": "Invalid readback_version."}

    claim: dict[str, Any] = {}

    def _claim_fn(sess: dict[str, Any]) -> dict[str, Any]:
        rb_fields = sess.get("readback_fields") or {}

        # Idempotent retry when already confirmed for this readback_version
        if (
            not extra_args
            and sess.get("state") == "confirmed"
            and int(sess.get("readback_version") or 0) == ver_int
            and sess.get("last_report_id")
        ):
            claim["idempotent_id"] = str(sess["last_report_id"])
            return sess

        # Reject if the model passed ANY citizen field argument that differs from stored readback
        if extra_args:
            for k, v in extra_args.items():
                stored = rb_fields.get(k)
                if stored is None or str(v).strip().lower() != str(stored).strip().lower():
                    claim["error"] = f"Rejected: model may not alter citizen field '{k}' at submission time."
                    return sess

        # Prevent concurrent double-submit race on the same readback_version
        now_ts = time.time()
        in_flight_ver = sess.get("_submitting_version")
        in_flight_at = float(sess.get("_submitting_at") or 0.0)
        if in_flight_ver == ver_int and (now_ts - in_flight_at) < 30.0:
            claim["error"] = "Submission is already in progress for this readback."
            return sess

        # Server-enforced state machine gate
        if not sess_mod.can_submit(sess, ver_int):
            claim["error"] = (
                "Rejected: report can only be submitted after readback is displayed "
                "(readback_sent) and explicitly confirmed by the citizen for the current readback_version."
            )
            claim["state"] = sess.get("state")
            claim["readback_version"] = sess.get("readback_version")
            return sess

        sector_key = str(rb_fields.get("sector") or sess.get("sector") or "").strip()
        if sector_key not in (rules.get("sectors") or {}):
            claim["error"] = f"Invalid sector '{sector_key}'."
            return sess

        village = str(rb_fields.get("village") or "").strip()
        if not village:
            claim["error"] = "Village/locality is required before submission."
            return sess

        sess["_submitting_version"] = ver_int
        sess["_submitting_at"] = now_ts
        claim["snapshot"] = copy.deepcopy(rb_fields)
        claim["sector_key"] = sector_key
        claim["village"] = village
        claim["session_gen"] = sess.get("session_gen")
        claim["session_token"] = sess.get("session_token")
        return sess

    # Phase 1: atomic claim under session._THREAD_LOCK (never acquires tools._LOCK inside).
    _mutate_session(session_id, _claim_fn)

    if "idempotent_id" in claim:
        existing_id = claim["idempotent_id"]
        existing_rec = next(
            (r for r in load_data() if str(r.get("id", "")).strip() == existing_id),
            None,
        )
        if existing_rec:
            guidance = get_relief_guidance(
                sector=str(existing_rec.get("sector") or ""),
                is_tenant_farmer=bool(existing_rec.get("is_tenant_farmer", False)),
                session_id=session_id,
            )
            return {
                "saved": True,
                "idempotent": True,
                "report": existing_rec,
                "relief_guidance": guidance,
                "ui_action": {
                    "type": "show_damage_slip",
                    "report": existing_rec,
                    "relief_guidance": guidance,
                },
            }
        return {"saved": False, "error": "Report already confirmed."}

    if "error" in claim:
        resp: dict[str, Any] = {"saved": False, "error": claim["error"]}
        if "state" in claim:
            resp["state"] = claim["state"]
            resp["readback_version"] = claim["readback_version"]
        return resp

    rb_fields = claim["snapshot"]
    sector_key = claim["sector_key"]
    village = claim["village"]
    house_no = _redact_pii(str(rb_fields.get("house_no") or "").strip())
    area_locality = _redact_pii(str(rb_fields.get("area_locality") or "").strip())
    damage_summary = _redact_pii(str(rb_fields.get("damage_summary") or "").strip())
    photo_attached = bool(rb_fields.get("photo_attached", False))
    raw_thumb = str(rb_fields.get("photo_thumbnail_b64") or "").strip()
    thumb = raw_thumb if (photo_attached and _is_valid_image_data_uri(raw_thumb)) else ""
    raw_gps = rb_fields.get("gps")
    safe_gps = _validate_gps(raw_gps.get("lat"), raw_gps.get("lng")) if isinstance(raw_gps, dict) else None
    sec_info = (rules.get("sectors") or {}).get(sector_key) or {}
    is_tenant_flag = bool(rb_fields.get("is_tenant_farmer", False))
    matched_sc = _match_sub_case(
        sec_info,
        sector_key,
        is_tenant=is_tenant_flag,
        damage_summary=damage_summary,
    )
    sub_case_id = str(matched_sc.get("id") or "") if matched_sc else ""
    urgent_flag = (
        bool(rb_fields.get("urgent", False))
        or bool(sec_info.get("urgent_default"))
        or bool(matched_sc and matched_sc.get("auto_urgent"))
        or _has_urgent_keyword(damage_summary)
    )

    # Phase 2: write mock_data.json under tools._LOCK ONLY (preserves lock order).
    try:
        with _LOCK:
            records = _load_data_unlocked()
            possible_duplicate = _is_possible_duplicate(
                records, sector_key, house_no, area_locality, village=village,
            )
            report_id = _next_report_id(records)
            record = {
                "id": report_id,
                "sector": sector_key,
                "sub_case_id": sub_case_id,
                "village": village,
                "mandal": _redact_pii(str(rb_fields.get("mandal") or "").strip()),
                "house_no": house_no,
                "area_locality": area_locality,
                "damage_summary": damage_summary,
                "is_tenant_farmer": is_tenant_flag,
                "filed_by_volunteer": bool(rb_fields.get("filed_by_volunteer", False)),
                "urgent": urgent_flag,
                "possible_duplicate": possible_duplicate,
                "no_photo": not photo_attached,
                "photo_thumbnail_b64": thumb,
                "unlisted_locality": bool(rb_fields.get("unlisted_locality", False)),
                "status": "Received",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "gps": safe_gps,
            }
            records.append(record)
            _save_data_atomic(records)
    except BaseException:
        def _release_claim(sess: dict[str, Any]) -> dict[str, Any]:
            if (
                sess.get("session_gen") == claim.get("session_gen")
                and sess.get("session_token") == claim.get("session_token")
                and sess.get("_submitting_version") == ver_int
            ):
                sess.pop("_submitting_version", None)
                sess.pop("_submitting_at", None)
            return sess

        _mutate_session(session_id, _release_claim)
        raise

    # Phase 3: finalize session atomically and clear sensitive draft fields.
    finalized: dict[str, Any] = {"ok": False}

    def _finalize_fn(sess: dict[str, Any]) -> dict[str, Any]:
        if (
            sess.get("session_gen") != claim.get("session_gen")
            or sess.get("session_token") != claim.get("session_token")
        ):
            return sess
        sess["state"] = "confirmed"
        sess["last_report_id"] = report_id
        rids = sess.setdefault("report_ids", [])
        if report_id not in rids:
            rids.append(report_id)
        sess["fields"] = sess_mod.fresh_fields_dict()
        sess["readback_text"] = ""
        sess["readback_fields"] = {}
        sess["voice_confirmed_version"] = None
        sess["ui_confirmed_version"] = None
        sess.pop("_submitting_version", None)
        sess.pop("_submitting_at", None)
        finalized["ok"] = True
        return sess

    _mutate_session(session_id, _finalize_fn)
    if finalized["ok"]:
        sess_mod.clear_history(session_id)

    guidance = get_relief_guidance(
        sector=sector_key,
        is_tenant_farmer=record["is_tenant_farmer"],
        sub_case=sub_case_id or None,
        query=damage_summary or None,
        session_id=session_id,
    )

    return {
        "saved": True,
        "report": record,
        "relief_guidance": guidance,
        "ui_action": {
            "type": "show_damage_slip",
            "report": record,
            "relief_guidance": guidance,
        },
    }


# ---------- Official-Only Helper (NOT in TOOL_SCHEMAS) ----------

def update_report_status_official(report_id: str, status: str) -> dict[str, Any]:
    """Update a report's review status. Called ONLY by the authenticated official PATCH route."""
    clean_id = str(report_id or "").strip()
    clean_status = str(status or "").strip()
    if not clean_id:
        return {"updated": False, "error": "Report ID is required."}
    if clean_status not in VALID_STATUSES:
        return {
            "updated": False,
            "error": f"Invalid status '{clean_status}'. Valid: {', '.join(VALID_STATUSES)}.",
        }
    with _LOCK:
        records = _load_data_unlocked()
        for rec in records:
            if str(rec.get("id", "")).strip() == clean_id:
                prev_status = str(rec.get("status") or "")
                now = datetime.now(timezone.utc).isoformat()
                rec["status"] = clean_status
                rec["updated_at"] = now
                rec.setdefault("status_history", []).append({
                    "from": prev_status,
                    "to": clean_status,
                    "at": now,
                })
                _save_data_atomic(records)
                return {"updated": True, "report": rec}
    return {"updated": False, "error": f"Report '{clean_id}' not found."}


def sync_offline_report(payload: dict[str, Any]) -> dict[str, Any]:
    """Save an offline-queued report synced from the browser. Requires confirmed=True and valid thumbnail <= 60 KB."""
    if not isinstance(payload, dict) or payload.get("confirmed") is not True:
        return {"saved": False, "error": "Offline report must include explicit citizen confirmation (confirmed=true)."}

    thumb = str(payload.get("photo_thumbnail_b64") or "").strip()
    if thumb:
        if len(thumb.encode("utf-8")) > _MAX_THUMB_BYTES:
            return {"saved": False, "error": "Photo thumbnail exceeds 60 KB limit."}
        if not _is_valid_image_data_uri(thumb):
            return {"saved": False, "error": "Photo thumbnail must be a valid jpeg, png, or webp base64 data URI."}

    rules = load_rules()
    raw_sector = payload.get("sector")
    sector_key = raw_sector.strip().lower() if isinstance(raw_sector, str) else ""
    sec_info = (rules.get("sectors") or {}).get(sector_key)
    if not sec_info:
        return {"saved": False, "error": f"Invalid sector '{raw_sector}'."}

    raw_village = str(payload.get("village") or "").strip()[:_FIELD_MAX_LEN["village"]]
    if not raw_village:
        return {"saved": False, "error": "Village/locality is required."}

    canonical, norm_mandal, unlisted = sess_mod.normalize_locality(raw_village, rules)
    if unlisted:
        canonical = _redact_pii(canonical)
    mandal = _redact_pii(str(payload.get("mandal") or norm_mandal).strip()[:_FIELD_MAX_LEN["mandal"]])
    house_no = _redact_pii(str(payload.get("house_no") or "").strip()[:_FIELD_MAX_LEN["house_no"]])
    area_locality = _redact_pii(str(payload.get("area_locality") or "").strip()[:_FIELD_MAX_LEN["area_locality"]])
    summary = _redact_pii(str(payload.get("damage_summary") or "").strip()[:_FIELD_MAX_LEN["damage_summary"]])
    is_tenant = bool(_coerce_bool(payload.get("is_tenant_farmer")))
    is_volunteer = bool(_coerce_bool(payload.get("filed_by_volunteer")))
    urgent = (
        bool(_coerce_bool(payload.get("urgent")))
        or bool(sec_info.get("urgent_default"))
        or _has_urgent_keyword(summary)
    )
    raw_gps = payload.get("gps")
    safe_gps = _validate_gps(raw_gps.get("lat"), raw_gps.get("lng")) if isinstance(raw_gps, dict) else None
    if safe_gps is not None and isinstance(raw_gps, dict):
        acc = raw_gps.get("accuracy")
        if acc is not None and not isinstance(acc, bool):
            try:
                acc_f = float(acc)
                if math.isfinite(acc_f) and acc_f >= 0.0:
                    safe_gps["accuracy"] = round(acc_f, 1)
            except (TypeError, ValueError):
                pass
        src = str(raw_gps.get("source") or "").strip()[:32]
        if src:
            safe_gps["source"] = src
    evidence_hash = re.sub(r"[^A-Za-z0-9]", "", str(payload.get("evidence_hash") or ""))[:16].upper()
    client_id = str(payload.get("client_id") or "").strip()[:120]

    with _LOCK:
        records = _load_data_unlocked()
        if client_id:
            for existing in records:
                if existing.get("client_id") == client_id:
                    return {"saved": True, "idempotent": True, "report": existing}
        possible_duplicate = _is_possible_duplicate(
            records, sector_key, house_no, area_locality, village=canonical,
        )
        report_id = _next_report_id(records)
        record: dict[str, Any] = {
            "id": report_id,
            "sector": sector_key,
            "village": canonical,
            "mandal": mandal,
            "house_no": house_no,
            "area_locality": area_locality,
            "damage_summary": summary,
            "is_tenant_farmer": is_tenant,
            "filed_by_volunteer": is_volunteer,
            "urgent": urgent,
            "possible_duplicate": possible_duplicate,
            "no_photo": not bool(thumb),
            "photo_thumbnail_b64": thumb,
            "unlisted_locality": unlisted,
            "status": "Received",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "gps": safe_gps,
            "synced_from_offline": True,
        }
        if evidence_hash:
            record["evidence_hash"] = evidence_hash
        if client_id:
            record["client_id"] = client_id
        records.append(record)
        _save_data_atomic(records)

    return {"saved": True, "report": record}


_PACKET_SECTOR_CODES: dict[str, str] = {
    "AGR": "agriculture",
    "AQU": "aquaculture",
    "FSH": "fisheries",
    "LIV": "livestock",
    "HOU": "housing",
    "WTR": "water_supply",
    "RDS": "roads_infra",
    "ELC": "electricity_comm",
    "HLT": "health_relief",
}


def parse_and_import_packet(packet_str: str) -> dict[str, Any]:
    """Parse and import a compact 2G SMS / QR packet string (official-only, NOT in TOOL_SCHEMAS).

    Format:
        VAAYU|<SECTOR_CODE>|<LOCALITY>|H:<HOUSE>|GPS:<LAT>,<LNG>|U:<1/0>|#<HASH>|<SHORT_SUMMARY>
    """
    raw = str(packet_str or "").strip()
    if not raw:
        return {"saved": False, "error": "Packet string cannot be empty."}
    if len(raw) > 500:
        return {"saved": False, "error": "Packet string exceeds maximum length (500 chars)."}

    parts = raw.split("|", 7)
    if len(parts) < 8 or parts[0].strip().upper() != "VAAYU":
        return {
            "saved": False,
            "error": (
                "Malformed packet. Expected: "
                "VAAYU|<SECTOR_CODE>|<LOCALITY>|H:<HOUSE>|GPS:<LAT>,<LNG>|U:<1/0>|#<HASH>|<SHORT_SUMMARY>"
            ),
        }

    _, raw_sec, raw_loc, raw_house, raw_gps, raw_urg, raw_hash, raw_summary = parts
    rules = load_rules()
    sectors = rules.get("sectors") or {}

    sec_token = raw_sec.strip().upper()
    if sec_token in _PACKET_SECTOR_CODES:
        sector_key = _PACKET_SECTOR_CODES[sec_token]
    elif raw_sec.strip().lower() in sectors:
        sector_key = raw_sec.strip().lower()
    else:
        resolved, _ = _resolve_sector(raw_sec.strip(), rules)
        sector_key = resolved or ""
    if sector_key not in sectors:
        return {"saved": False, "error": f"Invalid sector code '{raw_sec.strip()}' in packet."}
    sec_info = sectors[sector_key]

    clean_loc = raw_loc.strip()[:_FIELD_MAX_LEN["village"]]
    if not clean_loc:
        return {"saved": False, "error": "Locality is required in packet."}

    house_val = raw_house.strip()
    if not house_val.upper().startswith("H:"):
        return {"saved": False, "error": "Malformed house field (expected H:<value>)."}
    house_no = _redact_pii(house_val[2:].strip()[:_FIELD_MAX_LEN["house_no"]])

    gps_val = raw_gps.strip()
    if not gps_val.upper().startswith("GPS:"):
        return {"saved": False, "error": "Malformed GPS field (expected GPS:<lat>,<lng> or GPS:NO-GPS)."}
    gps_body = gps_val[4:].strip()
    safe_gps: dict[str, Any] | None = None
    if gps_body and gps_body.upper() not in ("NO-GPS", "NOGPS", "NA", "N/A", "-"):
        coords = gps_body.split(",")
        if len(coords) != 2:
            return {"saved": False, "error": "Malformed GPS coordinates in packet."}
        safe_gps = _validate_gps(coords[0].strip(), coords[1].strip())
        if safe_gps is None:
            return {"saved": False, "error": "Invalid GPS coordinate range in packet."}
        safe_gps["source"] = "offline_packet"

    urg_val = raw_urg.strip().upper()
    if urg_val not in ("U:0", "U:1"):
        return {"saved": False, "error": "Malformed urgency field (expected U:0 or U:1)."}
    u_flag = urg_val == "U:1"

    hash_val = raw_hash.strip()
    if not hash_val.startswith("#"):
        return {"saved": False, "error": "Malformed hash field (expected #<hex>)."}
    evidence_hash = re.sub(r"[^A-Za-z0-9]", "", hash_val[1:])[:16].upper()
    if not evidence_hash:
        return {"saved": False, "error": "Evidence hash cannot be empty in packet."}

    summary = _redact_pii(raw_summary.strip()[:_FIELD_MAX_LEN["damage_summary"]])

    canonical, norm_mandal, unlisted = sess_mod.normalize_locality(clean_loc, rules)
    if unlisted:
        canonical = _redact_pii(canonical)
    mandal = _redact_pii(str(norm_mandal or "").strip()[:_FIELD_MAX_LEN["mandal"]])

    urgent = (
        u_flag
        or sector_key == "health_relief"
        or bool(sec_info.get("urgent_default"))
        or _has_urgent_keyword(summary)
    )

    with _LOCK:
        records = _load_data_unlocked()
        for existing in records:
            if (
                existing.get("source") == "offline_packet"
                and str(existing.get("evidence_hash") or "").upper() == evidence_hash
                and existing.get("sector") == sector_key
                and existing.get("village") == canonical
                and str(existing.get("house_no") or "") == house_no
            ):
                return {"saved": True, "idempotent": True, "report": existing}

        possible_duplicate = _is_possible_duplicate(
            records, sector_key, house_no, "", village=canonical,
        )
        report_id = _next_report_id(records)
        record: dict[str, Any] = {
            "id": report_id,
            "sector": sector_key,
            "village": canonical,
            "mandal": mandal,
            "house_no": house_no,
            "area_locality": "",
            "damage_summary": summary,
            "is_tenant_farmer": False,
            "filed_by_volunteer": False,
            "urgent": urgent,
            "possible_duplicate": possible_duplicate,
            "no_photo": True,
            "photo_thumbnail_b64": "",
            "unlisted_locality": unlisted,
            "status": "Received",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "gps": safe_gps,
            "synced_from_offline": True,
            "source": "offline_packet",
            "evidence_hash": evidence_hash,
        }
        records.append(record)
        _save_data_atomic(records)

    return {"saved": True, "report": record}


def execute_tool(name: str, args: dict | None, session_id: str = "default") -> dict[str, Any]:
    """Safely execute a registered citizen tool and return a JSON-serializable dict."""
    if not isinstance(name, str):
        return {"error": "Invalid tool name."}
    func = _TOOL_FUNCS.get(name)
    if func is None:
        return {"error": f"Unknown tool: {name}"}
    if not isinstance(args, dict):
        args = {}
    safe_args = dict(args)
    safe_args.pop("session_id", None)

    schema = next((s for s in TOOL_SCHEMAS if s.get("name") == name), None)
    props = (schema or {}).get("parameters", {}).get("properties", {}) if schema else {}
    sanitized: dict[str, Any] = {}
    for k, v in safe_args.items():
        if not isinstance(k, str):
            return {"error": f"Invalid argument key for {name}."}
        spec = props.get(k)
        if spec is None:
            sanitized[k] = v
            continue
        expected_type = spec.get("type")
        if expected_type == "string":
            if v is not None and not isinstance(v, str):
                return {"error": f"Invalid argument '{k}' for {name}: expected string."}
            if isinstance(v, str):
                sanitized[k] = v[:_FIELD_MAX_LEN.get(k, 200)]
            else:
                sanitized[k] = None
        elif expected_type == "boolean":
            if v is None:
                sanitized[k] = None
            else:
                b_val = _coerce_bool(v)
                if b_val is None:
                    return {"error": f"Invalid argument '{k}' for {name}: expected boolean."}
                sanitized[k] = b_val
        elif expected_type == "number":
            if v is not None and (isinstance(v, bool) or isinstance(v, (dict, list))):
                return {"error": f"Invalid argument '{k}' for {name}: expected number."}
            sanitized[k] = v
        else:
            sanitized[k] = v

    try:
        return func(session_id=session_id, **sanitized)
    except TypeError as exc:
        return {"error": f"Invalid arguments for {name}: {exc}"}
    except Exception as exc:
        return {"error": f"Tool {name} failed: {exc}"}
