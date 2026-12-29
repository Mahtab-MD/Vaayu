r"""Offline unit and integration tests for Vaayu (ZERO paid API calls).

Run:
    .\.venv\Scripts\python.exe -m pytest -v tests/test_template.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import llm
import server
import session as sess_mod
import speech
import tools


@pytest.fixture()
def isolated_storage(tmp_path, monkeypatch):
    """Redirect sessions.json and mock_data.json to tmp_path so tests never mutate repo data."""
    seed_reports = json.loads((ROOT / "mock_data.json").read_text(encoding="utf-8"))
    temp_reports = tmp_path / "mock_data.json"
    temp_reports.write_text(json.dumps(seed_reports, indent=2, ensure_ascii=False), encoding="utf-8")
    temp_sessions = tmp_path / "sessions.json"

    monkeypatch.setattr(tools, "DATA_PATH", temp_reports)
    monkeypatch.setattr(sess_mod, "SESSIONS_PATH", temp_sessions)
    monkeypatch.setenv("MOCK", "1")
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    monkeypatch.setenv("OFFICIAL_CODE", "TEST-OFFICIAL-123")
    with sess_mod._THREAD_LOCK:
        sess_mod._MEMORY_HISTORY.clear()
    with speech._TTS_CACHE_LOCK:
        speech._TTS_CACHE.clear()
    with server._CONFIRM_LOCKS_GUARD:
        server._CONFIRM_LOCKS.clear()
    yield temp_reports, temp_sessions
    with sess_mod._THREAD_LOCK:
        sess_mod._MEMORY_HISTORY.clear()
    with speech._TTS_CACHE_LOCK:
        speech._TTS_CACHE.clear()
    with server._CONFIRM_LOCKS_GUARD:
        server._CONFIRM_LOCKS.clear()


def _init_auth_session(client: TestClient) -> tuple[str, dict[str, str]]:
    resp = client.post("/api/session/init", json={})
    assert resp.status_code == 200
    data = resp.json()
    sid = data["session_id"]
    assert sid.startswith("sess_")
    return sid, {"X-Session-Token": data["session_token"]}


def _parse_sse_events(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        ev_name = ""
        data_lines: list[str] = []
        for ln in lines:
            if ln.startswith("event:"):
                ev_name = ln.split(":", 1)[1].strip()
            elif ln.startswith("data:"):
                data_lines.append(ln.split(":", 1)[1].strip())
        if ev_name and data_lines:
            events.append((ev_name, json.loads("\n".join(data_lines))))
    return events


# ---------- Part 1: Data & Rules Verification ----------

def test_relief_rules_structure():
    rules = tools.load_rules()
    sectors = rules["sectors"]
    assert len(sectors) == 9
    expected = {
        "agriculture", "housing", "health_relief", "aquaculture", "fisheries",
        "livestock", "water_supply", "roads_infra", "electricity_comm",
    }
    assert set(sectors.keys()) == expected
    for key, sec in sectors.items():
        labels = sec.get("labels") or {}
        assert labels.get("en")
        assert labels.get("te")
        assert labels.get("hi")
        assert sec.get("address_questions")
        assert sec.get("damage_questions")
        assert sec.get("relief_guidance")

    assert len(rules["stt_keyterms"]) <= 50
    assert len(rules["offline_faq"]["entries"]) == 6
    assert rules["offline_faq"]["unmatched_message"] == "No offline answer. Please try when you are online."


def test_mock_data_seed_counts():
    reports = json.loads((ROOT / "mock_data.json").read_text(encoding="utf-8"))
    assert len(reports) == 6
    assert sum(1 for r in reports if r.get("urgent")) == 1
    assert sum(1 for r in reports if r.get("possible_duplicate")) == 1
    assert sum(1 for r in reports if r.get("no_photo")) == 1
    assert sum(1 for r in reports if r.get("unlisted_locality")) == 0


# ---------- Part 2: Session State Machine (Prompt 3) ----------

def test_readback_pending_and_ack_gate(isolated_storage):
    s = sess_mod.get_session("s1")
    s["language"] = "en-IN"
    s["sector"] = "housing"
    s["fields"]["village"] = "Gajuwaka"
    s["fields"]["damage_summary"] = "Roof blown off"

    rb = sess_mod.build_readback(s)
    assert rb["state"] == "readback_pending"
    assert rb["readback_version"] == 1
    assert s["state"] == "readback_pending"
    assert not sess_mod.can_submit(s, 1)

    # Mismatched ack fails
    bad_ack = sess_mod.ack_readback(s, 99)
    assert not bad_ack["ok"]
    assert s["state"] == "readback_pending"

    # Matching ack transitions to readback_sent
    ok_ack = sess_mod.ack_readback(s, 1)
    assert ok_ack["ok"]
    assert s["state"] == "readback_sent"
    # Still cannot submit without explicit confirm
    assert not sess_mod.can_submit(s, 1)


@pytest.mark.parametrize("phrase", ["yes", "Yes.", "correct", "అవును", "సరే", "हाँ", "हां", "ठीक है"])
def test_classify_reply_confirms(phrase):
    assert sess_mod.classify_reply(phrase)["intent"] == "confirm"


@pytest.mark.parametrize("phrase", [
    "ok", "okay", "OK.", "know", "I know", "now", "not now", "yesterday",
    "yes I want to change my village", "tell me more",
])
def test_classify_reply_rejects_false_confirms_and_substrings(phrase):
    res = sess_mod.classify_reply(phrase)
    assert res["intent"] == "other"


def test_classify_reply_deny_and_correction(isolated_storage):
    assert sess_mod.classify_reply("No")["intent"] == "deny"
    assert sess_mod.classify_reply("కాదు")["intent"] == "deny"
    assert sess_mod.classify_reply("नहीं")["intent"] == "deny"

    corr = sess_mod.classify_reply("No, Duvvada")
    assert corr == {"intent": "correction", "field": "village", "value": "Duvvada"}

    corr_te = sess_mod.classify_reply("కాదు, దువ్వాడ")
    assert corr_te == {"intent": "correction", "field": "village", "value": "Duvvada"}

    # Apply correction updates only village, bumps readback_version, resets to readback_pending
    s = sess_mod.get_session("s_corr")
    s["sector"] = "housing"
    s["fields"]["village"] = "Gajuwaka"
    s["fields"]["house_no"] = "12-4"
    s["fields"]["damage_summary"] = "Wall crack"
    sess_mod.build_readback(s)
    sess_mod.ack_readback(s, 1)
    assert s["state"] == "readback_sent"

    res = sess_mod.handle_readback_reply(s, "No, Duvvada")
    assert res["intent"] == "correction"
    assert s["fields"]["village"] == "Duvvada"
    assert s["fields"]["house_no"] == "12-4"
    assert s["readback_version"] == 2
    assert s["state"] == "readback_pending"
    assert not sess_mod.can_submit(s, 1)
    assert not sess_mod.can_submit(s, 2)


# ---------- Part 2: Tools & Guardrails (Prompt 4) ----------

def test_tool_schema_guardrails():
    names = {s["name"] for s in tools.TOOL_SCHEMAS}
    assert "mark_readback_done" not in names
    assert "update_report_status" not in names
    assert "create_damage_report" not in names
    assert {
        "set_language", "open_sector", "fill_complaint_fields",
        "prompt_photo_upload", "get_relief_guidance",
    }.issubset(names)

    # photo_attached must not be exposed to LLM in fill_complaint_fields
    fill_schema = next(s for s in tools.TOOL_SCHEMAS if s["name"] == "fill_complaint_fields")
    assert "photo_attached" not in fill_schema["parameters"]["properties"]
    bad_photo = tools.execute_tool("fill_complaint_fields", {"photo_attached": True})
    assert "error" in bad_photo

    # Citizen cannot invoke update_report_status or create_damage_report via execute_tool
    res = tools.execute_tool("update_report_status", {"report_id": "VY-AP-2026-0001", "status": "Verified"})
    assert "error" in res
    res2 = tools.execute_tool("create_damage_report", {"readback_version": 1})
    assert "error" in res2


def test_aquatic_fish_disambiguation(isolated_storage):
    res = tools.execute_tool("open_sector", {"sector": "fish"}, session_id="s_disamb")
    assert res["needs_disambiguation"] is True
    assert set(res["options"]) == {"aquaculture", "fisheries"}
    assert sess_mod.get_session("s_disamb")["sector"] == ""


def test_locality_normalization_and_unlisted(isolated_storage):
    tools.execute_tool("open_sector", {"sector": "housing"}, session_id="s_loc")
    r1 = tools.execute_tool("fill_complaint_fields", {"village": "gaju vaka", "damage_summary": "Roof leak"}, session_id="s_loc")
    assert r1["fields"]["village"] == "Gajuwaka"
    assert r1["fields"]["unlisted_locality"] is False

    r2 = tools.execute_tool("fill_complaint_fields", {"village": "Unknown Hamlet XYZ"}, session_id="s_loc")
    assert r2["fields"]["unlisted_locality"] is True


def test_create_damage_report_rejects_unconfirmed_and_altered_fields(isolated_storage):
    sid = "s_guard"
    tools.execute_tool("open_sector", {"sector": "housing"}, session_id=sid)
    rb = tools.execute_tool(
        "fill_complaint_fields",
        {"village": "Gajuwaka", "house_no": "10-1", "damage_summary": "Roof damaged", "ready_for_readback": True},
        session_id=sid,
    )
    ver = rb["readback_version"]

    # Reject before ack
    r_before = tools.create_damage_report(readback_version=ver, session_id=sid)
    assert r_before["saved"] is False

    # Ack + confirm
    s = sess_mod.get_session(sid)
    sess_mod.ack_readback(s, ver)
    sess_mod.mark_ui_confirm(s, ver)
    sess_mod.save_session(s)

    # Reject if caller tries to pass altered field
    r_tamper = tools.create_damage_report(readback_version=ver, session_id=sid, village="Tampered")
    assert r_tamper["saved"] is False

    # Valid submission succeeds
    r_ok = tools.create_damage_report(readback_version=ver, session_id=sid)
    assert r_ok["saved"] is True
    assert r_ok["report"]["id"].startswith("VY-AP-2026-")
    assert r_ok["report"]["village"] == "Gajuwaka"
    assert r_ok["ui_action"]["type"] == "show_damage_slip"


# ---------- Part 2: LLM Fallback & Speech Temp File Cleanup (Prompt 5) ----------

def test_llm_fallback_on_429_and_timeout():
    chain = [
        {"slot": "p1", "name": "primary", "type": "gemini", "api_key": "x", "model": "m1", "base_url": "", "thinking_level": ""},
        {"slot": "p2", "name": "backup", "type": "openai_compat", "api_key": "y", "model": "m2", "base_url": "http://mock", "thinking_level": ""},
    ]
    calls = []

    def fake_runner(cfg, sys_prompt, history, timeout):
        calls.append(cfg["slot"])
        if cfg["slot"] == "p1":
            raise llm.ProviderError("HTTP 429")
        return "Backup reply.", [], 15.0

    out = llm.run_with_fallback("sys", [{"role": "user", "content": "hi"}], chain=chain, provider_runner=fake_runner)
    assert calls == ["p1", "p2"]
    assert out["reply_text"] == "Backup reply."
    assert len(out["fallback_errors"]) == 1
    assert "backup" in out["fallback_notice"].lower()


def test_speech_temp_file_deleted_in_finally(monkeypatch):
    created_paths = []
    real_write = speech._write_temp_audio

    def tracking_write(audio_bytes, filename):
        p = real_write(audio_bytes, filename)
        created_paths.append(p)
        return p

    class FailingClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def post(self, *args, **kwargs):
            raise httpx.TimeoutException("simulated timeout")

    monkeypatch.setenv("SARVAM_API_KEY", "dummy-key")
    monkeypatch.setattr(speech, "_write_temp_audio", tracking_write)
    monkeypatch.setattr(httpx, "Client", FailingClient)

    with pytest.raises(speech.SpeechError):
        speech.transcribe_audio(b"RIFF0000WAVE", "clip.wav", "te-IN")

    assert len(created_paths) == 1
    assert not os.path.exists(created_paths[0]), "Temp audio file must be deleted in finally:"


def test_speech_tts_failure_returns_none_without_raising(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    audio_b64, ms, err = speech.synthesize_tts("Hello", "en-IN")
    assert audio_b64 is None
    assert err


# ---------- Part 3 & 4: Full MOCK=1 Server Flow, SSE, Auth & Sync (Prompts 6-9) ----------

def test_full_mock_flow_end_to_end(isolated_storage):
    client = TestClient(server.app)
    sid, tok_hdr = _init_auth_session(client)

    # 1. Language (exact fast-path)
    r1 = client.post(
        "/api/text",
        json={"session_id": sid, "text": "English", "language_code": "te-IN", "speak": False},
        headers=tok_hdr,
    )
    assert r1.status_code == 200
    assert r1.json()["latency"]["provider_used"] == "fast-path"
    assert any(a["type"] == "set_language" and a["language_code"] == "en-IN" for a in r1.json()["ui_actions"])

    # 2. Sector (using natural-language alias 'home')
    r2 = client.post(
        "/api/text",
        json={"session_id": sid, "text": "home", "language_code": "en-IN", "speak": False},
        headers=tok_hdr,
    )
    assert r2.status_code == 200
    assert any(a["type"] == "open_sector" and a["sector"] == "housing" and a["sector_label"] == "Housing" for a in r2.json()["ui_actions"])

    # 3. Fields -> Readback pending
    r3 = client.post(
        "/api/text",
        json={"session_id": sid, "text": "Village Duvvada, house number 5-12, roof blown away", "language_code": "en-IN", "speak": False},
        headers=tok_hdr,
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["session_state"] == "readback_pending"
    rb_ver = d3["readback_version"]
    assert rb_ver == 1
    assert any(a["type"] == "show_readback" for a in d3["ui_actions"])

    # Confirm before ack MUST fail (400), and without token MUST fail (403)
    assert client.post("/api/reports/confirm", json={"session_id": sid, "readback_version": rb_ver}).status_code == 403
    r_early = client.post("/api/reports/confirm", json={"session_id": sid, "readback_version": rb_ver}, headers=tok_hdr)
    assert r_early.status_code == 400

    # 4. Frontend acknowledges readback on screen
    r_ack = client.post("/api/readback/ack", json={"session_id": sid, "readback_version": rb_ver}, headers=tok_hdr)
    assert r_ack.status_code == 200
    assert r_ack.json()["state"] == "readback_sent"

    # 5. Confirm via UI button -> report saved & visible in /api/my-reports
    r_conf = client.post("/api/reports/confirm", json={"session_id": sid, "readback_version": rb_ver}, headers=tok_hdr)
    assert r_conf.status_code == 200
    d_conf = r_conf.json()
    assert d_conf["saved"] is True
    assert d_conf["report"]["village"] == "Duvvada"
    assert d_conf["ui_action"]["type"] == "show_damage_slip"

    mine = client.get(f"/api/my-reports?session_id={sid}", headers=tok_hdr)
    assert mine.status_code == 200
    assert [r["id"] for r in mine.json()["reports"]] == [d_conf["report"]["id"]]


def test_mock_voice_sse_ui_action_sequence(isolated_storage):
    client = TestClient(server.app)
    sid, tok_hdr = _init_auth_session(client)
    resp = client.post(
        "/api/voice/stream",
        data={"session_id": sid, "language_code": "en-IN", "mock_transcript": "Agriculture"},
        files={"audio": ("clip.wav", b"RIFF0000WAVE", "audio/wav")},
        headers=tok_hdr,
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    names = [e[0] for e in events]
    assert names[0] == "transcript"
    assert names[-1] == "done"
    for required in ("ui_action", "tool_calls", "reply_text", "sentence"):
        assert required in names
    assert names.index("transcript") < names.index("ui_action") < names.index("tool_calls")
    assert names.index("tool_calls") < names.index("reply_text") < names.index("sentence") < names.index("done")
    ui_ev = dict(events)["ui_action"]
    assert ui_ev["type"] == "open_sector"
    assert ui_ev["sector"] == "agriculture"
    assert dict(events)["tool_calls"]["provider_used"] == "fast-path"


def test_access_code_and_official_auth_and_sync_limit(isolated_storage, monkeypatch):
    client = TestClient(server.app)
    sid, tok_hdr = _init_auth_session(client)

    # Sync requires X-Session-Token
    assert client.post("/api/reports/sync", json={
        "session_id": sid, "sector": "housing", "village": "Gajuwaka", "damage_summary": "Flood", "confirmed": True,
    }).status_code == 403

    # Sync rejects unconfirmed report and thumbnail > 60 KB
    r_unconf = client.post("/api/reports/sync", json={
        "session_id": sid, "sector": "housing", "village": "Gajuwaka", "damage_summary": "Flood", "confirmed": False,
    }, headers=tok_hdr)
    assert r_unconf.status_code == 400

    big_thumb = "A" * (61 * 1024)
    r_big = client.post("/api/reports/sync", json={
        "session_id": sid, "sector": "housing", "village": "Gajuwaka", "damage_summary": "Flood",
        "photo_thumbnail_b64": big_thumb, "confirmed": True,
    }, headers=tok_hdr)
    assert r_big.status_code in (400, 422)

    # Sync accepts confirmed report and preserves valid data URI thumbnail
    valid_thumb = "data:image/jpeg;base64,abc123"
    r_ok = client.post("/api/reports/sync", json={
        "session_id": sid, "sector": "housing", "village": "Gajuwaka", "damage_summary": "Flood",
        "photo_thumbnail_b64": valid_thumb, "confirmed": True,
    }, headers=tok_hdr)
    assert r_ok.status_code == 200
    assert r_ok.json()["saved"] is True
    assert r_ok.json()["report"]["photo_thumbnail_b64"] == valid_thumb

    # Official reports list & PATCH status auth (including Closed status)
    assert client.get("/api/reports").status_code == 403
    assert client.get("/api/reports", headers={"X-Official-Code": "TEST-OFFICIAL-123"}).status_code == 200
    assert client.post("/api/official/login", json={"code": "WRONG"}).status_code == 401
    assert client.post("/api/official/login", json={"code": "TEST-OFFICIAL-123"}).status_code == 200
    assert client.patch("/api/reports/VY-AP-2026-0001/status", json={"status": "Closed"}).status_code == 403
    r_patch = client.patch(
        "/api/reports/VY-AP-2026-0001/status",
        json={"status": "Closed"},
        headers={"X-Official-Code": "TEST-OFFICIAL-123"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["report"]["status"] == "Closed"

    # Missing OFFICIAL_CODE fails closed (503), no hardcoded fallback
    monkeypatch.delenv("OFFICIAL_CODE", raising=False)
    assert client.post("/api/official/login", json={"code": "TOOFAN-DEMO"}).status_code == 503

    # ACCESS_CODE middleware
    monkeypatch.setenv("ACCESS_CODE", "DEMO-SECRET-99")
    assert client.get("/api/rules").status_code == 401
    assert client.get("/api/rules", headers={"X-Access-Code": "DEMO-SECRET-99"}).status_code == 200


# ---------- Part 4: PWA Assets & Source Scan Tests ----------

def test_pwa_sw_and_placeholder_audio_files():
    sw_text = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
    for path in (
        "/",
        "/static/index.html",
        "/api/rules",
        "/static/audio/safety_guide_te.wav",
        "/static/audio/safety_guide_hi.wav",
        "/static/audio/safety_guide_en.wav",
    ):
        assert path in sw_text, f"sw.js missing cached URL: {path}"

    for wav_name in ("safety_guide_te.wav", "safety_guide_hi.wav", "safety_guide_en.wav"):
        wav_path = ROOT / "static" / "audio" / wav_name
        assert wav_path.is_file(), f"Missing placeholder WAV: {wav_name}"
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnframes() > 0


def test_source_scan_no_live_api_calls_outside_llm_and_speech():
    """Fail if any live external API host or httpx.Client call appears outside llm.py and speech.py."""
    allowed = {"llm.py", "speech.py"}
    forbidden_patterns = [
        r"api\.sarvam\.ai",
        r"generativelanguage\.googleapis\.com",
        r"api\.deepgram\.com",
        r"api\.groq\.com",
        r"openrouter\.ai",
        r"httpx\.Client",
        r"httpx\.AsyncClient",
    ]
    for py_file in ROOT.glob("*.py"):
        if py_file.name in allowed:
            continue
        content = py_file.read_text(encoding="utf-8")
        for pat in forbidden_patterns:
            assert not re.search(pat, content), f"Forbidden live API pattern '{pat}' found in {py_file.name}"


def test_frontend_no_secrets_and_no_eventsource():
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert "EventSource" not in html, "Frontend must use fetch + ReadableStream, not EventSource"
    assert "TOOFAN-DEMO" not in html, "Official code must never be embedded in static/index.html"
    assert "SARVAM_API_KEY" not in html
    assert "GEMINI_API_KEY" not in html
    for proc in ("Sarvam", "Google", "Groq"):
        assert proc in html, f"Consent screen must disclose third-party processor: {proc}"


# ---------- Audit Regression Tests ----------

def test_relief_guidance_all_sectors_and_tenant_ccrc(isolated_storage):
    rules = tools.load_rules()
    for sec_key in rules["sectors"]:
        g = tools.get_relief_guidance(sector=sec_key, is_tenant_farmer=False, session_id="s_rg")
        assert g["ok"] is True
        assert g["eligibility"], f"Missing eligibility for {sec_key}"
        assert g["documents"], f"Missing documents for {sec_key}"

    tools.set_language("en-IN", session_id="s_rg")
    g_tenant = tools.get_relief_guidance(sector="agriculture", is_tenant_farmer=True, session_id="s_rg")
    assert any("CCRC" in d and "confirm locally with VRO" in d for d in g_tenant["documents"])
    assert "CCRC" in g_tenant["tenant_note"]
    assert "155251" in g_tenant["helplines"]


def test_natural_language_sector_matching_and_field_reset(isolated_storage):
    sid = "s_nl"
    tools.set_language("te-IN", session_id=sid)
    r_paddy = tools.open_sector("paddy", session_id=sid)
    assert r_paddy["ok"] is True
    assert r_paddy["sector"] == "agriculture"
    assert r_paddy["sector_label"] != "agriculture"
    assert r_paddy["address_questions"]

    r_pond = tools.open_sector("shrimp pond", session_id=sid)
    assert r_pond["ok"] is True and r_pond["sector"] == "aquaculture"

    r_te = tools.open_sector("ఇల్లు", session_id=sid)
    assert r_te["ok"] is True and r_te["sector"] == "housing"

    # Fill fields + GPS, then open a new sector -> old fields reset, GPS preserved
    tools.fill_complaint_fields(
        village="Gajuwaka", house_no="9-1", damage_summary="Roof leak",
        gps_lat=17.69, gps_lng=83.21, session_id=sid,
    )
    r_next = tools.open_sector("agriculture", session_id=sid)
    assert r_next["ok"] is True
    s_after = sess_mod.get_session(sid)
    assert s_after["fields"]["village"] == ""
    assert s_after["fields"]["house_no"] == ""
    assert s_after["fields"]["damage_summary"] == ""
    assert s_after["fields"]["gps"] == {"lat": 17.69, "lng": 83.21}


def test_verbatim_readback_override_and_no_transcript_persistence(isolated_storage, monkeypatch):
    _, temp_sessions = isolated_storage
    sid = "s_live_rb"
    tools.open_sector("housing", session_id=sid)

    def fake_llm_run(sys_prompt, history, session_id="default"):
        res = tools.execute_tool(
            "fill_complaint_fields",
            {"village": "Gajuwaka", "house_no": "4-2", "damage_summary": "Wall cracked", "ready_for_readback": True},
            session_id=session_id,
        )
        return {
            "reply_text": "Paraphrased LLM text that drifted from readback!",
            "tool_calls": [{"tool_name": "fill_complaint_fields", "arguments": {}, "result": res}],
            "provider_used": "fake-live",
            "llm_first_token_ms": 12.0,
            "fallback_errors": [],
            "fallback_notice": "",
        }

    monkeypatch.setenv("MOCK", "0")
    monkeypatch.setattr(llm, "run_with_fallback", fake_llm_run)

    out, _, sess = server._execute_turn(sid, "Secret citizen utterance 123", "en-IN")
    assert out["reply_text"] == sess["readback_text"]
    assert "Paraphrased" not in out["reply_text"]

    # Raw citizen utterance must NOT be persisted in sessions.json
    disk_text = temp_sessions.read_text(encoding="utf-8")
    assert "Secret citizen utterance 123" not in disk_text
    assert '"history"' not in disk_text


def test_duplicate_detection_scoped_to_house_area_sector(isolated_storage):
    records = tools.load_data()
    # Different farmer in Bheemunipatnam -> NOT duplicate
    assert tools._is_possible_duplicate(records, "agriculture", "99-9", "New Street") is False
    # Same house_no + area_locality + sector as VY-AP-2026-0002 -> IS duplicate
    assert tools._is_possible_duplicate(records, "agriculture", "3-41", "Tagarapuvalasa Road") is True


# ---------- HIGH-Priority Fix Regression Tests ----------

def test_coerce_bool_strict():
    assert tools._coerce_bool(True) is True
    assert tools._coerce_bool(False) is False
    assert tools._coerce_bool(1) is True
    assert tools._coerce_bool(0) is False
    assert tools._coerce_bool("true") is True
    assert tools._coerce_bool("TRUE") is True
    assert tools._coerce_bool("1") is True
    assert tools._coerce_bool("false") is False
    assert tools._coerce_bool("False") is False
    assert tools._coerce_bool("0") is False
    assert tools._coerce_bool("maybe") is None
    assert tools._coerce_bool("yes") is None
    assert tools._coerce_bool(2) is None


def test_public_and_strip_large_fields_remove_thumbnails():
    nested = {
        "village": "Gajuwaka",
        "photo_thumbnail_b64": "data:image/jpeg;base64,SECRET",
        "nested": {
            "ok": True,
            "photo_thumbnail_b64": "data:image/png;base64,SECRET2",
        },
        "items": [{"photo_thumbnail_b64": "x", "id": 1}],
    }
    for fn in (tools._public_fields, llm._strip_large_fields):
        cleaned = fn(nested)
        dumped = json.dumps(cleaned)
        assert "photo_thumbnail_b64" not in dumped
        assert cleaned["village"] == "Gajuwaka"
        assert cleaned["nested"]["ok"] is True
        assert cleaned["items"][0]["id"] == 1


def test_short_circuit_reply_safety():
    rb_call = {
        "tool_name": "fill_complaint_fields",
        "arguments": {"ready_for_readback": True},
        "result": {"ok": True, "readback_text": "Exact readback."},
    }
    assert llm._short_circuit_reply([rb_call]) == "Exact readback."

    open_call = {
        "tool_name": "open_sector",
        "arguments": {"sector": "housing"},
        "result": {"ok": True, "sector_label": "Housing", "address_questions": ["Which village?"]},
    }
    assert llm._short_circuit_reply([open_call]) == "Housing. Which village?"

    disamb_call = {
        "tool_name": "open_sector",
        "arguments": {"sector": "fish"},
        "result": {"ok": False, "needs_disambiguation": True, "question": "Aquaculture or Fisheries?"},
    }
    # ok=False returns None per guard in _short_circuit_reply for single call
    assert llm._short_circuit_reply([disamb_call]) is None

    photo_call = {
        "tool_name": "prompt_photo_upload",
        "arguments": {},
        "result": {"ok": True, "message": "Please upload a photo."},
    }
    assert llm._short_circuit_reply([photo_call]) == "Please upload a photo."

    guidance_call = {
        "tool_name": "get_relief_guidance",
        "arguments": {},
        "result": {"ok": True, "eligibility": "May be eligible."},
    }
    lang_call = {
        "tool_name": "set_language",
        "arguments": {"language_code": "en-IN"},
        "result": {"ok": True},
    }
    err_call = {
        "tool_name": "fill_complaint_fields",
        "arguments": {},
        "result": {"ok": False, "error": "boom"},
    }
    assert llm._short_circuit_reply([rb_call, guidance_call]) is None
    assert llm._short_circuit_reply([rb_call, err_call]) is None
    assert llm._short_circuit_reply([rb_call, lang_call]) is None


def test_tts_cache_and_resolve_speaker(isolated_storage, monkeypatch):
    # resolve_tts_speaker: v3 default te-IN -> priya; v4-flash never defaults to priya
    monkeypatch.delenv("SARVAM_TTS_SPEAKER", raising=False)
    monkeypatch.delenv("SARVAM_TTS_SPEAKER_TE", raising=False)
    monkeypatch.delenv("SARVAM_TTS_SPEAKER_EN", raising=False)
    monkeypatch.setenv("SARVAM_TTS_MODEL", "bulbul:v3")
    monkeypatch.setenv("SARVAM_VOICE_GENDER", "female")
    assert speech.resolve_tts_speaker("te-IN") == "priya"

    monkeypatch.setenv("SARVAM_TTS_MODEL", "bulbul:v4-flash")
    assert speech.resolve_tts_speaker("te-IN") == ""

    # Cross-language *_te_* speaker must NOT leak into en-IN
    monkeypatch.setenv("SARVAM_TTS_SPEAKER", "kavya_te_v4")
    assert speech.resolve_tts_speaker("en-IN") == ""
    monkeypatch.setenv("SARVAM_TTS_SPEAKER_EN", "ananya_en")
    assert speech.resolve_tts_speaker("en-IN") == "ananya_en"

    # _TTS_CACHE never caches empty audio and caches valid audio cleanly
    monkeypatch.setenv("SARVAM_API_KEY", "dummy-key")
    monkeypatch.setenv("SARVAM_TTS_MODEL", "bulbul:v3")
    monkeypatch.delenv("SARVAM_TTS_SPEAKER", raising=False)
    calls = {"n": 0}
    responses = [{"audios": [""]}, {"audios": ["AAAA"]}, {"audios": ["BBBB"]}]

    class FakeResp:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload
        def json(self):
            return self._payload

    def fake_post(url, timeout, kind="tts", **kwargs):
        idx = min(calls["n"], len(responses) - 1)
        calls["n"] += 1
        return FakeResp(responses[idx])

    monkeypatch.setattr(speech, "_post_speech", fake_post)

    b64_empty, _, err_empty = speech.synthesize_tts("Hello te", "te-IN", cacheable=True)
    assert b64_empty is None and err_empty
    assert len(speech._TTS_CACHE) == 0

    b64_1, _, err_1 = speech.synthesize_tts("Namaskaram", "te-IN", cacheable=True)
    b64_2, _, err_2 = speech.synthesize_tts("Namaskaram", "te-IN", cacheable=True)
    assert b64_1 == "AAAA" and b64_2 == "AAAA" and not err_1 and not err_2
    assert calls["n"] == 2  # empty call + 1 cached call

    b64_bypass, _, _ = speech.synthesize_tts("Namaskaram", "te-IN", cacheable=False)
    assert b64_bypass == "BBBB"
    assert calls["n"] == 3

    # Cache key must include pace so changing speaker/lang/text/pace creates distinct entries
    assert len(speech._TTS_CACHE) == 1
    assert speech.synthesize_tts("Other text", "te-IN", cacheable=True)[0] == "BBBB"
    assert len(speech._TTS_CACHE) == 2


def test_sse_reply_text_before_done_and_empty_audio_ttfa_unset(isolated_storage, monkeypatch):
    client = TestClient(server.app)
    sid, tok_hdr = _init_auth_session(client)
    monkeypatch.setenv("MOCK", "0")
    monkeypatch.setattr(
        llm,
        "run_with_fallback",
        lambda *a, **kw: {
            "reply_text": "Hello citizen.",
            "tool_calls": [],
            "provider_used": "fake-llm",
            "llm_first_token_ms": 5.0,
            "fallback_errors": [],
            "fallback_notice": "",
        },
    )
    monkeypatch.setattr(speech, "synthesize_tts", lambda *a, **kw: (None, 4.0, "TTS HTTP 500"))

    resp = client.post(
        "/api/text/stream",
        json={"session_id": sid, "text": "hello there", "language_code": "en-IN", "speak": True},
        headers=tok_hdr,
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    names = [e[0] for e in events]
    assert "reply_text" in names and "done" in names
    assert names.index("reply_text") < names.index("sentence") < names.index("done")
    done_payload = dict(events)["done"]
    assert done_payload["latency"]["total_to_first_audio_ms"] == 0.0
    assert done_payload["latency"]["tts_error"] == "TTS HTTP 500"


def test_classify_reply_house_zero_width_and_negated_locality():
    assert sess_mod.classify_reply("y\u200bes")["intent"] == "confirm"
    assert sess_mod.classify_reply("కాదు, దువ్వాడ") == {
        "intent": "correction",
        "field": "village",
        "value": "Duvvada",
    }
    assert sess_mod.classify_reply("No, not Gajuwaka, Duvvada") == {
        "intent": "correction",
        "field": "village",
        "value": "Duvvada",
    }
    assert sess_mod.classify_reply("No, not Gajuwaka")["intent"] == "deny"
    assert sess_mod.classify_reply("No, door no 12-4") == {
        "intent": "correction",
        "field": "house_no",
        "value": "12-4",
    }
    assert sess_mod.classify_reply("No, मकान नंबर १२/५") == {
        "intent": "correction",
        "field": "house_no",
        "value": "12/5",
    }


def test_urgent_default_and_negation_landmark_guard(isolated_storage):
    tools.open_sector("health_relief", session_id="s_urg_hr")
    assert sess_mod.get_session("s_urg_hr")["fields"]["urgent"] is True
    tools.fill_complaint_fields(urgent=False, session_id="s_urg_hr")
    assert sess_mod.get_session("s_urg_hr")["fields"]["urgent"] is True

    tools.open_sector("electricity_comm", session_id="s_urg_el")
    assert sess_mod.get_session("s_urg_el")["fields"]["urgent"] is True

    tools.open_sector("housing", session_id="s_urg_ho")
    assert sess_mod.get_session("s_urg_ho")["fields"]["urgent"] is False

    assert tools._has_urgent_keyword("no injury reported") is False
    assert tools._has_urgent_keyword("roof damaged near hospital") is False
    assert tools._has_urgent_keyword("elderly person injured") is True
    assert tools._has_urgent_keyword("live wire fallen on road") is True


def test_possible_duplicate_village_and_closed_scoping(isolated_storage):
    records = tools.load_data()
    # Different village with same sector/house_no/area_locality -> NOT duplicate
    assert tools._is_possible_duplicate(
        records, "agriculture", "3-41", "Tagarapuvalasa Road", village="Gajuwaka",
    ) is False
    # Same village + sector + house_no + area_locality as VY-AP-2026-0002 -> IS duplicate
    assert tools._is_possible_duplicate(
        records, "agriculture", "3-41", "Tagarapuvalasa Road", village="Bheemunipatnam",
    ) is True
    # Closed record VY-AP-2026-0005 must NOT trigger duplicate warning
    assert tools._is_possible_duplicate(
        records, "fisheries", "1-09", "Old Jetty Hamlet", village="Kalingapatnam",
    ) is False


def test_sw_js_version_precache_and_api_bypass():
    sw_text = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
    assert '"vaayu-v16"' in sw_text
    m_precache = re.search(r"const\s+PRECACHE_URLS\s*=\s*\[(.*?)\];", sw_text, re.DOTALL)
    assert m_precache is not None
    assert "/api/rules" not in m_precache.group(1)
    assert '"/static/js/qr_minimal.js"' in m_precache.group(1)
    assert 'url.pathname.startsWith("/api/")' in sw_text


def test_session_security_and_stale_write_guard(isolated_storage):
    client = TestClient(server.app)
    r_init = client.post("/api/session/init", json={"session_id": "attacker_chosen_id"})
    assert r_init.status_code == 200
    d_init = r_init.json()
    sid = d_init["session_id"]
    assert sid != "attacker_chosen_id" and sid.startswith("sess_")
    tok_hdr = {"X-Session-Token": d_init["session_token"]}

    # Fixation / unauthorized resume MUST fail with 403
    assert client.post("/api/session/init", json={"session_id": sid}).status_code == 403
    assert client.post(
        "/api/session/init",
        json={"session_id": sid},
        headers={"X-Session-Token": "wrong-token"},
    ).status_code == 403
    assert client.post("/api/session/init", json={"session_id": sid}, headers=tok_hdr).status_code == 200

    # Turn and sync routes enforce X-Session-Token
    assert client.post("/api/text", json={"session_id": sid, "text": "English"}).status_code == 403
    assert client.post("/api/text/stream", json={"session_id": sid, "text": "English"}).status_code == 403
    assert client.post(
        "/api/voice/stream",
        data={"session_id": sid, "language_code": "en-IN", "mock_transcript": "Housing"},
        files={"audio": ("clip.wav", b"RIFF0000WAVE", "audio/wav")},
    ).status_code == 403
    assert client.post("/api/reports/sync", json={
        "session_id": sid, "sector": "housing", "village": "Gajuwaka", "damage_summary": "Flood", "confirmed": True,
    }).status_code == 403

    # StaleSessionError after reset_session()
    stale = sess_mod.get_session("s_stale_guard")
    sess_mod.reset_session("s_stale_guard")
    with pytest.raises(sess_mod.StaleSessionError):
        sess_mod.save_session(stale)


def test_health_relief_photo_rejected_and_skip_clears_thumbnail(isolated_storage):
    client = TestClient(server.app)

    sid_hr, hdr_hr = _init_auth_session(client)
    tools.open_sector("health_relief", session_id=sid_hr)
    r_hr = client.post(
        "/api/session/photo",
        json={
            "session_id": sid_hr,
            "photo_attached": True,
            "photo_thumbnail_b64": "data:image/jpeg;base64,abcd",
        },
        headers=hdr_hr,
    )
    assert r_hr.status_code == 400

    sid_ho, hdr_ho = _init_auth_session(client)
    tools.open_sector("housing", session_id=sid_ho)
    r_att = client.post(
        "/api/session/photo",
        json={
            "session_id": sid_ho,
            "photo_attached": True,
            "photo_thumbnail_b64": "data:image/png;base64,abcd",
        },
        headers=hdr_ho,
    )
    assert r_att.status_code == 200
    assert sess_mod.get_session(sid_ho)["fields"]["photo_thumbnail_b64"] == "data:image/png;base64,abcd"

    r_skip = client.post(
        "/api/session/photo",
        json={
            "session_id": sid_ho,
            "photo_skipped": True,
            "photo_thumbnail_b64": "data:image/png;base64,SHOULD_CLEAR",
        },
        headers=hdr_ho,
    )
    assert r_skip.status_code == 200
    assert sess_mod.get_session(sid_ho)["fields"]["photo_thumbnail_b64"] == ""


def test_get_relief_guidance_returns_localized_strings(isolated_storage):
    rules = tools.load_rules()
    for lang in ("te-IN", "en-IN", "hi-IN"):
        sid = f"s_rg_{lang}"
        tools.set_language(lang, session_id=sid)
        for sec_key in rules["sectors"]:
            g = tools.get_relief_guidance(sector=sec_key, session_id=sid)
            assert g["ok"] is True
            assert isinstance(g["eligibility"], str) and g["eligibility"]
            assert isinstance(g["immediate_action"], str) and g["immediate_action"]
            assert "hi_verify" not in g["eligibility"]
            assert "hi_verify" not in g["immediate_action"]
            if lang == "hi-IN":
                assert g.get("hi_verify") is True


def test_mock_does_not_overwrite_damage_summary_on_skip_or_control(isolated_storage):
    sid = "s_mock_skip"
    tools.open_sector("housing", session_id=sid)
    tools.fill_complaint_fields(village="Gajuwaka", damage_summary="Roof blown off", session_id=sid)

    server._run_mock_agent(sid, "skip photo", "en-IN")
    f1 = sess_mod.get_session(sid)["fields"]
    assert f1["damage_summary"] == "Roof blown off"
    assert f1["photo_skipped"] is True

    server._run_mock_agent(sid, "no photo", "en-IN")
    assert sess_mod.get_session(sid)["fields"]["damage_summary"] == "Roof blown off"


# ---------- Offline-First PWA Upgrade Tests (Features 1–4) ----------

def test_emergency_shelters_and_locality_coords():
    rules = tools.load_rules()
    loc_coords = rules.get("locality_coords") or {}
    expected_locs = {
        "Gajuwaka", "Duvvada", "Pendurthi", "Bheemunipatnam",
        "Anakapalli", "Kalingapatnam", "Visakhapatnam", "Kakinada",
    }
    assert expected_locs.issubset(set(loc_coords.keys()))
    for name, info in loc_coords.items():
        lat, lng = float(info["lat"]), float(info["lng"])
        assert 12.5 <= lat <= 19.5, f"Invalid AP latitude for {name}: {lat}"
        assert 76.5 <= lng <= 85.0, f"Invalid AP longitude for {name}: {lng}"

    shelters = rules.get("emergency_shelters") or []
    assert 18 <= len(shelters) <= 24
    seen_types = set()
    seen_ids = set()
    for s in shelters:
        assert s["id"] not in seen_ids
        seen_ids.add(s["id"])
        assert s["type"] in ("shelter", "phc", "secretariat")
        seen_types.add(s["type"])
        for field in ("name", "name_te", "name_hi", "locality", "phone"):
            assert s.get(field), f"Missing {field} in shelter {s.get('id')}"
        assert s.get("verify") is True
        lat, lng = float(s["lat"]), float(s["lng"])
        assert 12.5 <= lat <= 19.5, f"Invalid AP latitude for shelter {s['id']}: {lat}"
        assert 76.5 <= lng <= 85.0, f"Invalid AP longitude for shelter {s['id']}: {lng}"
    assert seen_types == {"shelter", "phc", "secretariat"}


def test_import_packet_auth_validation_and_persistence(isolated_storage):
    # Guardrail: packet importer must NEVER be exposed in LLM TOOL_SCHEMAS
    tool_names = {s["name"] for s in tools.TOOL_SCHEMAS}
    assert "parse_and_import_packet" not in tool_names
    assert "import_packet" not in tool_names

    client = TestClient(server.app)
    valid_pkt = "VAAYU|HOU|Gajuwaka|H:12-4|GPS:17.6905,83.2089|U:0|#A1B2C3D4|Roof sheets damaged"

    # Official auth enforced
    assert client.post("/api/reports/import-packet", json={"packet": valid_pkt}).status_code == 403
    assert client.post(
        "/api/reports/import-packet",
        json={"packet": valid_pkt},
        headers={"X-Official-Code": "WRONG"},
    ).status_code == 403

    hdr = {"X-Official-Code": "TEST-OFFICIAL-123"}

    # Malformed packets rejected with 400
    for bad in (
        "BAD|HOU|Gajuwaka|H:12-4|GPS:17.69,83.21|U:0|#ABCDEF12|Test",
        "VAAYU|ZZZ|Gajuwaka|H:12-4|GPS:17.69,83.21|U:0|#ABCDEF12|Test",
        "VAAYU|HOU|Gajuwaka|H:12-4|GPS:999,83.21|U:0|#ABCDEF12|Test",
        "VAAYU|HOU|Gajuwaka|H:12-4|GPS:17.69,83.21|U:9|#ABCDEF12|Test",
        "VAAYU|HOU|Gajuwaka|H:12-4|GPS:17.69,83.21|U:0|NOHASH|Test",
        "too short",
    ):
        r_bad = client.post("/api/reports/import-packet", json={"packet": bad}, headers=hdr)
        assert r_bad.status_code == 400, f"Expected 400 for {bad!r}, got {r_bad.status_code}"

    # Valid non-urgent packet saves cleanly
    r_ok = client.post("/api/reports/import-packet", json={"packet": valid_pkt}, headers=hdr)
    assert r_ok.status_code == 200
    d_ok = r_ok.json()
    assert d_ok["saved"] is True
    rep = d_ok["report"]
    assert rep["id"].startswith("VY-AP-")
    assert rep["sector"] == "housing"
    assert rep["village"] == "Gajuwaka"
    assert rep["house_no"] == "12-4"
    assert rep["source"] == "offline_packet"
    assert rep["evidence_hash"] == "A1B2C3D4"
    assert rep["urgent"] is False
    assert rep["no_photo"] is True
    assert rep["gps"]["lat"] == pytest.approx(17.6905)

    # Re-importing exact same packet is idempotent
    r_dup = client.post("/api/reports/import-packet", json={"packet": valid_pkt}, headers=hdr)
    assert r_dup.status_code == 200
    assert r_dup.json().get("idempotent") is True
    assert r_dup.json()["report"]["id"] == rep["id"]

    # U:1 sets urgent: True
    pkt_u1 = "VAAYU|AGR|Duvvada|H:7-2|GPS:NO-GPS|U:1|#DEAD0001|Paddy submerged"
    r_u1 = client.post("/api/reports/import-packet", json={"packet": pkt_u1}, headers=hdr)
    assert r_u1.status_code == 200
    assert r_u1.json()["report"]["urgent"] is True
    assert r_u1.json()["report"]["gps"] is None

    # health_relief (HLT) always sets urgent: True even when U:0
    pkt_hlt = "VAAYU|HLT|Anakapalli|H:1-1|GPS:17.6913,83.0039|U:0|#BEEF0002|Need medicine"
    r_hlt = client.post("/api/reports/import-packet", json={"packet": pkt_hlt}, headers=hdr)
    assert r_hlt.status_code == 200
    assert r_hlt.json()["report"]["sector"] == "health_relief"
    assert r_hlt.json()["report"]["urgent"] is True


def test_qr_minimal_asset_and_sw_precache():
    qr_path = ROOT / "static" / "js" / "qr_minimal.js"
    assert qr_path.is_file(), "static/js/qr_minimal.js must exist"
    qr_js = qr_path.read_text(encoding="utf-8")
    assert "VaayuQR" in qr_js
    assert "renderToCanvas" in qr_js
    qr_js_no_xmlns = qr_js.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in qr_js_no_xmlns and "https://" not in qr_js_no_xmlns, "qr_minimal.js must have zero CDN dependencies"

    sw_js = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
    assert '"vaayu-v16"' in sw_js
    assert '"/static/js/qr_minimal.js"' in sw_js

    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert 'src="/static/js/qr_minimal.js"' in html
    assert "vaayu_offline_vault" in html
    assert "VAAYU OFFLINE" in html
    assert "fnv1a8Hex" in html
    assert "BarcodeDetector" in html
    assert "sms:?body=" in html
    assert "/api/reports/import-packet" in html
    assert "screen-relief_guide" in html
    assert "reliefSectorPills" in html
    assert "slipCitizenSteps" in html
    assert "slipProcessTimeline" in html


def test_pwa_manifest_icons_and_install_support(isolated_storage):
    client = TestClient(server.app)

    r_man = client.get("/manifest.json")
    assert r_man.status_code == 200
    assert "manifest+json" in r_man.headers.get("content-type", "")
    manifest = r_man.json()
    assert manifest["display"] == "standalone"
    assert manifest["short_name"] == "Vaayu"
    assert manifest["start_url"] == "/"
    assert len(manifest.get("icons") or []) >= 4
    assert len(manifest.get("shortcuts") or []) >= 3

    for icon in manifest["icons"]:
        r_ic = client.get(icon["src"])
        assert r_ic.status_code == 200, f"Icon failed: {icon['src']}"
        assert len(r_ic.content) > 100
        if icon["type"] == "image/png":
            assert r_ic.content[:8] == b"\x89PNG\r\n\x1a\n"

    r_apple = client.get("/static/icons/apple-touch-icon.png")
    assert r_apple.status_code == 200 and r_apple.content[:8] == b"\x89PNG\r\n\x1a\n"

    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert 'rel="manifest"' in html
    assert "installAppBtn" not in html
    assert "beforeinstallprompt" not in html
    assert "vaayu-logo.png" in html
    assert "Hindi (VERIFY)" not in html
    assert "Mapped to Dept #16 Revenue" not in html
    assert (ROOT / "static" / "icons" / "vaayu-logo.png").is_file()


def test_relief_guide_auto_redirect_all_9_sectors_and_lang_prompt(isolated_storage):
    client = TestClient(server.app)

    # 1. Trilingual language prompt returns EN, HI, TE
    r_lp = client.get("/api/lang-prompt")
    assert r_lp.status_code == 200
    prompts = r_lp.json()["prompts"]
    assert [p["language_code"] for p in prompts] == ["en-IN", "hi-IN", "te-IN"]
    assert all(p["text"].strip() for p in prompts)

    # 2. Document / doubt utterances for ALL 9 sectors immediately redirect to Relief Guide with zero extra questions
    sid, tok_hdr = _init_auth_session(client)
    cases = [
        ("I have a doubt regarding the documents I need to submit for the crop loss I have", "agriculture"),
        ("What documents are needed for housing roof damage?", "housing"),
        ("I have a doubt about health care relief requirements", "health_relief"),
        ("What documents are needed for aquaculture pond flooding?", "aquaculture"),
        ("What papers do I need for fisheries boat damage?", "fisheries"),
        ("What documents for livestock cattle loss?", "livestock"),
        ("I have a doubt about water supply borewell repair process", "water_supply"),
        ("What is the process for roads and blocked bridge?", "roads_infra"),
        ("What documents for electricity fallen pole outage?", "electricity_comm"),
    ]
    for utterance, expected_sector in cases:
        resp = client.post(
            "/api/text",
            json={"session_id": sid, "text": utterance, "language_code": "en-IN", "speak": False},
            headers=tok_hdr,
        )
        assert resp.status_code == 200, f"Failed for {utterance}"
        data = resp.json()
        guide_actions = [a for a in data["ui_actions"] if a["type"] == "open_relief_guide"]
        assert guide_actions, f"Expected open_relief_guide for {expected_sector}: {data['ui_actions']}"
        assert guide_actions[0]["sector"] == expected_sector
        assert "?" not in data["reply_text"], f"Should not ask extra question: {data['reply_text']}"


# ---------- Hybrid 9-Sector Relief, Documents & Process Guide Tests ----------

def test_all_9_sectors_have_complete_subcases():
    rules = tools.load_rules()
    sectors = rules["sectors"]
    assert len(sectors) == 9
    valid_helplines = set((rules.get("emergency_helplines") or {}).values())

    total_subcases = 0
    for sec_key, sec in sectors.items():
        sub_cases = sec.get("sub_cases")
        assert isinstance(sub_cases, list) and len(sub_cases) >= 2, f"{sec_key} must have >= 2 sub_cases"
        seen_ids = set()
        for sc in sub_cases:
            total_subcases += 1
            sc_id = sc.get("id")
            assert sc_id and sc_id not in seen_ids, f"Duplicate/missing sub_case id in {sec_key}: {sc_id}"
            seen_ids.add(sc_id)
            for str_field in ("title", "govt_relief_type", "office_and_dept", "typical_process_timeline", "safety_note"):
                obj = sc.get(str_field)
                assert isinstance(obj, dict), f"{sec_key}.{sc_id}.{str_field} must be localized dict"
                for lang in ("en", "te", "hi"):
                    assert isinstance(obj.get(lang), str) and obj[lang].strip(), (
                        f"Missing {lang} in {sec_key}.{sc_id}.{str_field}"
                    )
            for list_field in ("required_documents", "citizen_steps"):
                obj = sc.get(list_field)
                assert isinstance(obj, dict), f"{sec_key}.{sc_id}.{list_field} must be localized dict"
                for lang in ("en", "te", "hi"):
                    items = obj.get(lang)
                    assert isinstance(items, list) and len(items) >= 1 and all(
                        isinstance(x, str) and x.strip() for x in items
                    ), f"Missing/empty {lang} list in {sec_key}.{sc_id}.{list_field}"
            hls = sc.get("helplines")
            assert isinstance(hls, list) and len(hls) >= 1
            for h in hls:
                assert h in valid_helplines, f"Unverified helpline {h} in {sec_key}.{sc_id}"
            assert isinstance(sc.get("keywords"), list) and len(sc["keywords"]) >= 3
            assert isinstance(sc.get("auto_urgent"), bool)
            assert isinstance(sc.get("source"), str) and sc["source"].strip()
            assert isinstance(sc.get("verify"), bool)
    assert total_subcases == 28


def test_zero_payout_promises_and_may_be_eligible_guardrail():
    rules = tools.load_rules()
    forbidden_re = re.compile(
        r"(₹\s*\d|Rs\.?\s*\d|\bINR\s*\d|\bguaranteed\b|within\s+\d+\s+days?\s+guaranteed)",
        re.IGNORECASE,
    )
    allowed_phrases = ("may be eligible", "eligible subject to", "emergency", "restoration")

    for sec_key, sec in rules["sectors"].items():
        for sc in sec.get("sub_cases") or []:
            sc_id = sc["id"]
            for field in ("govt_relief_type", "typical_process_timeline"):
                for lang in ("en", "te", "hi"):
                    text = sc[field][lang]
                    # Strip explicit negative disclaimers before scanning for forbidden "guaranteed" promises
                    cleaned = re.sub(
                        r"\bno\s+amount\s+or\s+date\s+is\s+guaranteed\b|\bnot\s+guaranteed\b",
                        "",
                        text,
                        flags=re.IGNORECASE,
                    )
                    assert not forbidden_re.search(cleaned), (
                        f"Forbidden payout/guarantee phrase in {sec_key}.{sc_id}.{field}.{lang}: {text}"
                    )
            en_relief = sc["govt_relief_type"]["en"].lower()
            assert any(p in en_relief for p in allowed_phrases), (
                f"Unsafe eligibility phrasing in {sec_key}.{sc_id}.govt_relief_type.en: {en_relief}"
            )
            if sec_key == "health_relief" and sc_id == "medical_emergency":
                en_docs = " ".join(sc["required_documents"]["en"]).lower()
                assert "none required" in en_docs or "zero" in en_docs


def test_get_relief_guidance_subcase_matching(isolated_storage):
    # 1. Tenant farmer auto-selects crop_loss_tenant with CCRC/VRO docs
    tools.set_language("en-IN", session_id="s_sc_tenant")
    g_tenant = tools.get_relief_guidance(
        sector="agriculture",
        is_tenant_farmer=True,
        session_id="s_sc_tenant",
    )
    assert g_tenant["ok"] is True
    assert g_tenant["sub_case_id"] == "crop_loss_tenant"
    assert any("CCRC" in d for d in g_tenant["required_documents"])
    assert any("CCRC" in d and "confirm locally with VRO" in d for d in g_tenant["documents"])
    assert g_tenant["citizen_steps"]
    assert g_tenant["typical_process_timeline"]
    assert g_tenant["sibling_sub_cases"]

    # 2. Snapped wire matches live_wire_pole (auto_urgent=True, helpline 1912)
    tools.set_language("en-IN", session_id="s_sc_wire")
    g_wire = tools.get_relief_guidance(
        sector="electricity_comm",
        query="snapped wire near our street",
        session_id="s_sc_wire",
    )
    assert g_wire["ok"] is True
    assert g_wire["sub_case_id"] == "live_wire_pole"
    assert g_wire["auto_urgent"] is True
    assert "1912" in g_wire["helplines"]

    # 3. Unknown sub_case falls back gracefully without raising
    g_unknown = tools.get_relief_guidance(
        sector="housing",
        sub_case="nonexistent_subcase_xyz",
        session_id="s_sc_wire",
    )
    assert g_unknown["ok"] is True
    assert "sub_case_id" not in g_unknown
    assert g_unknown["eligibility"]
    assert g_unknown["documents"]
    assert len(g_unknown["sibling_sub_cases"]) == 4

    # 4. Telugu localization returns Telugu sub_case fields
    g_te = tools.get_relief_guidance(
        sector="health_relief",
        sub_case="medical_emergency",
        language="te-IN",
        session_id="s_sc_wire",
    )
    assert g_te["ok"] is True
    assert g_te["sub_case_id"] == "medical_emergency"
    assert g_te["auto_urgent"] is True
    assert "108" in g_te["helplines"]
    assert any("పత్రాలు అవసరం లేదు" in d for d in g_te["required_documents"])
