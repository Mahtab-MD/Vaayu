r"""Generate pre-recorded offline cyclone safety audio WAV files via Sarvam TTS.

RUN MANUALLY IN PROMPT 10 (Live Verification) ONLY — NEVER run during offline build or pytest.
Usage:
    .\.venv\Scripts\python.exe scripts/make_safety_audio.py
"""

from __future__ import annotations

import base64
import binascii
import io
import os
from pathlib import Path
import sys
import tempfile
import wave

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

import speech

OUT_DIR = ROOT / "static" / "audio"

SCRIPTS = {
    "safety_guide_te.wav": (
        "te-IN",
        "తుఫాను సమయంలో సురక్షితంగా ఉండండి. వరద నీటిలోకి వెళ్లకండి, పడిపోయిన విద్యుత్ తీగలకు కనీసం పది మీటర్ల దూరంగా ఉండండి. "
        "తక్షణ ప్రమాదం లేదా వైద్య సహాయం కోసం 108, 112, లేదా విపత్తు నియంత్రణ 1070 కి కాల్ చేయండి. "
        "కరెంట్ సమస్యల కోసం 1912 కి, పంట నష్టం కోసం 155251 కి కాల్ చేయండి.",
    ),
    "safety_guide_en.wav": (
        "en-IN",
        "Stay safe after the cyclone. Avoid floodwater and stay at least 10 meters away from fallen power lines. "
        "For immediate emergency or ambulance help call 108, 112, or State Disaster Control 1070. "
        "For fallen poles or power outages call 1912. For crop loss reporting call 155251.",
    ),
    "safety_guide_hi.wav": (
        "hi-IN",
        "चक्रवात के बाद सुरक्षित रहें। बाढ़ के पानी और गिरे हुए बिजली के तारों से कम से कम 10 मीटर दूर रहें। "
        "तुरंत आपातकालीन मदद या एम्बुलेंस के लिए 108, 112, या आपदा नियंत्रण 1070 पर कॉल करें। "
        "बिजली के खंभे या तार टूटने पर 1912 पर और फसल नुकसान के लिए 155251 पर कॉल करें।",
    ),
}


def _validate_wav_bytes(data: bytes, filename: str) -> None:
    try:
        with wave.open(io.BytesIO(data), "rb") as wf:
            if wf.getnframes() <= 0:
                raise ValueError("WAV contains zero audio frames.")
    except (wave.Error, EOFError, ValueError) as exc:
        raise ValueError(f"Invalid WAV data for {filename}: {exc}") from exc


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    if not os.environ.get("SARVAM_API_KEY", "").strip():
        print("[FAIL] SARVAM_API_KEY is not set. Configure it in .env or the environment before running.")
        return 1

    synthesized: list[tuple[str, bytes, float]] = []
    for filename, (lang, text) in SCRIPTS.items():
        audio_b64, ms, err = speech.synthesize_tts(text, lang)
        if not audio_b64:
            print(f"[FAIL] {filename} ({lang}): {err}")
            return 1
        try:
            raw_bytes = base64.b64decode(audio_b64, validate=True)
            _validate_wav_bytes(raw_bytes, filename)
        except (binascii.Error, ValueError) as exc:
            print(f"[FAIL] {filename} ({lang}): {exc}")
            return 1
        synthesized.append((filename, raw_bytes, ms))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for filename, raw_bytes, ms in synthesized:
        out_path = OUT_DIR / filename
        _atomic_write_bytes(out_path, raw_bytes)
        print(f"[OK] Wrote {out_path} ({len(raw_bytes)} bytes, {ms} ms)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
