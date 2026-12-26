"""Standalone pre-flight key verifier for the Agentron Voice Assistant template.

Runs in under 10 seconds with zero external audio files:
1. Checks .env exists and keys are non-empty.
2. Synthesizes Telugu audio via Sarvam TTS (bulbul:v4-flash) to a temp .wav.
3. Transcribes that exact temp .wav via Sarvam STT (saaras:v4) and deletes it.
4. Sends a real tool-calling prompt to Groq and reports tool success + rate limits.
5. Prints ALL SYSTEMS READY or FIX BEFORE DEC 29.
"""

import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
TEST_PHRASE_TE = "నమస్కారం, నేను మీ వాయిస్ ఏజెంట్."


def main() -> int:
    results: list[tuple[str, bool, str]] = []

    print("=== Agentron Voice Template — Pre-Flight Key Check ===\n")

    # 1. Check .env and non-empty keys
    if not ENV_PATH.is_file():
        print(f"[FAIL] .env not found at {ENV_PATH}")
        print("       Copy .env.example to .env and fill in your API keys.")
        print("\nFIX BEFORE DEC 29")
        return 1

    load_dotenv(ENV_PATH)
    sarvam_key = os.getenv("SARVAM_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    groq_model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile"
    tts_model = os.getenv("SARVAM_TTS_MODEL", "bulbul:v4-flash").strip() or "bulbul:v4-flash"
    tts_speaker = os.getenv("SARVAM_TTS_SPEAKER", "simran_en_customer").strip() or "simran_en_customer"

    def _is_set(val: str) -> bool:
        return bool(val) and not val.startswith("your_")

    env_ok = _is_set(sarvam_key) and _is_set(groq_key)
    print(f"[{'OK' if _is_set(sarvam_key) else 'FAIL'}] SARVAM_API_KEY present")
    print(f"[{'OK' if _is_set(groq_key) else 'FAIL'}] GROQ_API_KEY present")
    results.append(("ENV keys", env_ok, "non-empty" if env_ok else "missing or placeholder value"))

    tmp_wav: str | None = None

    # 2. Test Sarvam TTS (bulbul:v4-flash)
    if _is_set(sarvam_key):
        try:
            from sarvamai import SarvamAI

            sarvam_client = SarvamAI(api_subscription_key=sarvam_key)
            t0 = time.perf_counter()
            tts_resp = sarvam_client.text_to_speech.convert(
                text=TEST_PHRASE_TE,
                language_code="te-IN",
                model=tts_model,
                speaker=tts_speaker,
                pace=1.05,
            )
            tts_ms = (time.perf_counter() - t0) * 1000
            audios = getattr(tts_resp, "audios", None) or []
            if not audios:
                raise RuntimeError("Sarvam TTS returned empty audios list")
            wav_bytes = base64.b64decode(audios[0])
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
                tmp.write(wav_bytes)
                tmp_wav = tmp.name
            print(f"[OK]   Sarvam TTS ({tts_model}, {tts_speaker}): {tts_ms:.0f} ms ({len(wav_bytes)} bytes)")
            results.append(("Sarvam TTS", True, f"{tts_ms:.0f} ms"))

            # 3. Feed that exact WAV into Sarvam STT (saaras:v4)
            t1 = time.perf_counter()
            with open(tmp_wav, "rb") as audio_file:
                stt_resp = sarvam_client.speech_to_text.transcribe(
                    file=audio_file,
                    model="saaras:v4",
                    mode="transcribe",
                )
            stt_ms = (time.perf_counter() - t1) * 1000
            transcript = (getattr(stt_resp, "transcript", "") or "").strip()
            lang_out = getattr(stt_resp, "language_code", "unknown")
            stt_ok = bool(transcript)
            print(f"[{'OK' if stt_ok else 'FAIL'}] Sarvam STT (saaras:v4): {stt_ms:.0f} ms | lang={lang_out} | transcript={transcript!r}")
            results.append(("Sarvam STT", stt_ok, f"{stt_ms:.0f} ms"))
        except Exception as exc:
            print(f"[FAIL] Sarvam TTS/STT check failed: {type(exc).__name__}: {exc}")
            if not any(name == "Sarvam TTS" for name, _, _ in results):
                results.append(("Sarvam TTS", False, str(exc)))
            if not any(name == "Sarvam STT" for name, _, _ in results):
                results.append(("Sarvam STT", False, "skipped after TTS failure"))
        finally:
            if tmp_wav and os.path.exists(tmp_wav):
                try:
                    os.remove(tmp_wav)
                except OSError:
                    pass
    else:
        results.append(("Sarvam TTS", False, "SARVAM_API_KEY missing"))
        results.append(("Sarvam STT", False, "SARVAM_API_KEY missing"))

    # 4. Test Groq tool-calling (without mutating data/records.json)
    if _is_set(groq_key):
        try:
            from groq import Groq
            from config.tools import TOOL_SCHEMAS

            groq_client = Groq(api_key=groq_key)
            t2 = time.perf_counter()
            raw = groq_client.chat.completions.with_raw_response.create(
                model=groq_model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an assistant. Always call the matching tool when asked to save a record.",
                    },
                    {
                        "role": "user",
                        "content": "Save a record for Mahtab about hackathon test",
                    },
                ],
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                temperature=0.0,
                max_tokens=150,
            )
            groq_ms = (time.perf_counter() - t2) * 1000
            completion = raw.parse()
            headers = raw.headers or {}
            msg = completion.choices[0].message
            tcs = getattr(msg, "tool_calls", None) or []
            called = [(tc.function.name, tc.function.arguments) for tc in tcs]
            tool_ok = any(name == "save_record" for name, _ in called)
            rem_req = headers.get("x-ratelimit-remaining-requests")
            rem_tok = headers.get("x-ratelimit-remaining-tokens")
            rl_note = f"remaining_req={rem_req}, remaining_tok={rem_tok}" if (rem_req or rem_tok) else "headers n/a"
            print(f"[{'OK' if tool_ok else 'FAIL'}] Groq ({groq_model}): {groq_ms:.0f} ms | tool_calls={called} | {rl_note}")
            results.append(("Groq tool-call", tool_ok, f"{groq_ms:.0f} ms ({rl_note})"))
        except Exception as exc:
            print(f"[FAIL] Groq check failed: {type(exc).__name__}: {exc}")
            results.append(("Groq tool-call", False, str(exc)))
    else:
        results.append(("Groq tool-call", False, "GROQ_API_KEY missing"))

    print("\n--- Summary ---")
    all_ok = all(ok for _, ok, _ in results)
    for name, ok, info in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name:16s} {info}")

    print("\n" + ("ALL SYSTEMS READY" if all_ok else "FIX BEFORE DEC 29"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
