"""Compare Sarvam (saaras:v4) and Deepgram (nova-3) STT on every clip in test_audio/.

Usage:
    python compare_stt.py
    python compare_stt.py --lang te-IN
"""

import argparse
from pathlib import Path

from dotenv import load_dotenv

import speech

BASE_DIR = Path(__file__).resolve().parent
AUDIO_DIR = BASE_DIR / "test_audio"
AUDIO_EXTS = {".wav", ".webm", ".ogg", ".mp3", ".m4a", ".flac"}


def main() -> int:
    load_dotenv(BASE_DIR / ".env")
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", default="te-IN", help="Language code (e.g. te-IN, hi-IN, en-IN, unknown)")
    args = parser.parse_args()

    if not AUDIO_DIR.is_dir():
        print(f"No folder found at {AUDIO_DIR}. Create test_audio/ and add audio clips first.")
        return 1

    clips = sorted(p for p in AUDIO_DIR.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS)
    if not clips:
        print(f"No audio files ({', '.join(sorted(AUDIO_EXTS))}) found in {AUDIO_DIR}.")
        return 1

    print(f"Comparing Sarvam vs Deepgram on {len(clips)} clip(s) (lang={args.lang}):\n")
    for clip in clips:
        audio_bytes = clip.read_bytes()
        print(f"=== {clip.name} ({len(audio_bytes)} bytes) ===")

        try:
            t_s, lang_s, ms_s = speech.transcribe_audio(audio_bytes, clip.name, args.lang)
            print(f"  Sarvam   ({ms_s:6.0f} ms | {lang_s}): {t_s}")
        except speech.SpeechError as exc:
            print(f"  Sarvam   (ERROR): {exc}")

        try:
            t_d, lang_d, ms_d = speech.transcribe_deepgram(audio_bytes, clip.name, args.lang)
            print(f"  Deepgram ({ms_d:6.0f} ms | {lang_d}): {t_d}")
        except speech.SpeechError as exc:
            print(f"  Deepgram (ERROR): {exc}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
