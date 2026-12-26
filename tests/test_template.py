"""Tests for the generic browser voice-agent starter template."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import llm  # noqa: E402
import server  # noqa: E402
import tools  # noqa: E402


def test_provider_fallback_on_429(monkeypatch):
    """When provider 1 raises HTTP 429, fallback moves cleanly to provider 2."""
    seen = []

    def fake_runner(cfg, system_prompt, history, timeout):
        seen.append(cfg["name"])
        if cfg["name"] == "primary":
            raise llm.ProviderError("HTTP 429")
        return "Backup reply.", [], 42.5

    chain = [
        {"slot": "p1", "name": "primary", "type": "gemini", "api_key": "k1", "model": "m1", "base_url": "", "thinking_level": ""},
        {"slot": "p2", "name": "backup", "type": "openai_compat", "api_key": "k2", "model": "m2", "base_url": "https://example.com/v1", "thinking_level": ""},
    ]
    out = llm.run_with_fallback("sys", [{"role": "user", "content": "hi"}], chain=chain, provider_runner=fake_runner)
    assert seen == ["primary", "backup"]
    assert out["provider_used"] == "backup (m2)"
    assert out["reply_text"] == "Backup reply."
    assert len(out["fallback_errors"]) == 1 and "429" in out["fallback_errors"][0]


def test_all_providers_failed_raises_clear_error():
    def always_fail(cfg, system_prompt, history, timeout):
        raise llm.ProviderError("timeout")

    chain = [
        {"slot": "p1", "name": "p1", "type": "gemini", "api_key": "k1", "model": "m1", "base_url": "", "thinking_level": ""},
    ]
    try:
        llm.run_with_fallback("sys", [{"role": "user", "content": "hi"}], chain=chain, provider_runner=always_fail)
        assert False, "Expected AllProvidersFailedError"
    except llm.AllProvidersFailedError as exc:
        assert "All LLM providers failed" in str(exc)


def test_tool_call_save_and_lookup(tmp_path, monkeypatch):
    """save_note and lookup_record read/write mock_data.json cleanly."""
    data_file = tmp_path / "mock_data.json"
    data_file.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(tools, "DATA_PATH", data_file)

    saved = tools.execute_tool("save_note", {"title": "Lab", "content": "Bring charger"})
    assert saved["saved"] is True
    assert saved["record"]["id"] == "REC-101"

    found = tools.execute_tool("lookup_record", {"query": "charger"})
    assert found["count"] == 1
    assert found["matches"][0]["title"] == "Lab"


def test_mock_mode_end_to_end(tmp_path, monkeypatch):
    """MOCK=1 runs voice SSE stream end-to-end with zero internet and executes a real tool."""
    data_file = tmp_path / "mock_data.json"
    data_file.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(tools, "DATA_PATH", data_file)
    monkeypatch.setenv("MOCK", "1")

    client = TestClient(server.app)
    resp = client.post(
        "/api/voice/stream",
        files={"audio": ("clip.webm", b"fake-audio-bytes-for-mock", "audio/webm")},
        data={"session_id": "t-mock", "language_code": "en-IN"},
    )
    assert resp.status_code == 200
    body = resp.text
    assert "event: transcript" in body
    assert "event: tool_calls" in body
    assert "save_note" in body
    assert "event: sentence" in body
    assert "event: done" in body
    assert len(json.loads(data_file.read_text(encoding="utf-8"))) == 1


def test_text_fallback_mock_mode(tmp_path, monkeypatch):
    """Text endpoint skips STT and returns reply, tool calls, audio, and latency."""
    data_file = tmp_path / "mock_data.json"
    data_file.write_text(json.dumps([{"id": "REC-101", "title": "T", "content": "C", "created_at": "2026-12-26"}]), encoding="utf-8")
    monkeypatch.setattr(tools, "DATA_PATH", data_file)
    monkeypatch.setenv("MOCK", "1")

    client = TestClient(server.app)
    resp = client.post(
        "/api/text",
        json={"session_id": "t-text", "text": "check REC-101", "language_code": "en-IN", "speak": True},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["tool_calls"][0]["tool_name"] == "lookup_record"
    assert data["audio_base64"] is not None
    assert data["latency"]["stt_ms"] == 0.0
    assert data["latency"]["provider_used"] == "mock-offline"


def test_deepgram_stt_request_and_fallback_to_sarvam(monkeypatch):
    """Deepgram success returns transcript; Deepgram failure falls back to Sarvam with plain error."""
    import speech

    monkeypatch.setenv("STT_PROVIDER", "deepgram")
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test-key")
    monkeypatch.setenv("DEEPGRAM_MODEL", "nova-3")

    monkeypatch.setattr(speech, "transcribe_deepgram", lambda b, f, l: ("నమస్కారం", "te-IN", 120.0))
    t, lang, ms, used, err = speech.transcribe_with_provider(b"wav", "a.wav", "te-IN")
    assert (t, lang, used, err) == ("నమస్కారం", "te-IN", "deepgram", "")

    def fail_dg(b, f, l):
        raise speech.SpeechError("Deepgram STT returned HTTP 429.")

    monkeypatch.setattr(speech, "transcribe_deepgram", fail_dg)
    monkeypatch.setattr(speech, "transcribe_audio", lambda b, f, l: ("నమస్కారం", "te-IN", 250.0))
    t, lang, ms, used, err = speech.transcribe_with_provider(b"wav", "a.wav", "te-IN")
    assert (t, lang, used) == ("నమస్కారం", "te-IN", "sarvam (fallback)")
    assert "Deepgram" in err and "Sarvam" in err
