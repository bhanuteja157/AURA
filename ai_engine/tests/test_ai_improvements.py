"""Tests for AURA AI Engine improvements on feature/ai-improvements."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from ai_engine import main as ai_engine_main
from ai_engine.gemini_client import GeminiClient
from ai_engine.main import orchestrator
from ai_engine.memory import AnonymousSessionMemory
from ai_engine.openai_client import OpenAIClient
from ai_engine.personalization import classify_permission_utterance
from ai_engine.schemas import StructuredGeminiTurn
from desktop_agent.config import DesktopAgentSettings
from healthcare import main as healthcare_main
from main import create_unified_app


@pytest.fixture
def ai_unified_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Unified server fixture with isolated temp DB, workspace, and Gemini offline fallback."""
    base = Path(__file__).resolve().parent / "_test_tmp_ai_imp" / uuid.uuid4().hex
    approved_dir = base / "documents"
    approved_dir.mkdir(parents=True, exist_ok=True)
    handoff_dir = base / "handoffs"
    handoff_dir.mkdir(parents=True, exist_ok=True)
    db_path = base / "ai_imp_test.db"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setattr(healthcare_main, "HANDOFF_DIR", handoff_dir)

    settings = DesktopAgentSettings(
        host="127.0.0.1",
        port=8000,
        allowed_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
        token_ttl_seconds=120,
        approved_dirs=[approved_dir],
        workspace_dir=base / "workspace",
        screenshots_dir=base / "screenshots",
        ai_engine_url="/api/ai",
        healthcare_url="/api/healthcare",
        unified_mode=True,
    )

    orchestrator.memory = AnonymousSessionMemory()
    orchestrator.gemini = GeminiClient(api_key="")
    orchestrator.healthcare_referral_handler = None
    orchestrator.healthcare_bridge = None

    app = create_unified_app(
        settings=settings,
        enable_session_monitor=False,
        ai_engine_module=ai_engine_main,
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        shutil.rmtree(base, ignore_errors=True)
        tmp_parent = Path(__file__).resolve().parent / "_test_tmp_ai_imp"
        if tmp_parent.exists() and not any(tmp_parent.iterdir()):
            tmp_parent.rmdir()


def test_natural_conversation_followups_adaptation_and_no_duplicate_questions(ai_unified_env: TestClient) -> None:
    client = ai_unified_env
    sid = "conv_ctx_1"

    r1 = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "I can't sleep properly because my semester exams are next week."},
    ).json()
    assert r1["intent"] == "sleep_guidance"
    assert "sleep_distress" in r1["emotional_concerns"]
    assert "academic_exams" in r1["practical_stressors"]
    first_q = r1["next_question"]
    assert first_q is not None

    # Incomplete follow-up keeps active sleep topic without repeating the first intake prompt.
    r2 = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "what about tonight?"},
    ).json()
    assert r2["intent"] == "sleep_guidance"
    assert r2["next_question"] != first_q
    assert len(r2["voice_text"]) > 0

    # Patient feedback adapts tone/verbosity immediately without locking a static label.
    r3 = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "That's too long, keep it short and stop asking questions."},
    ).json()
    assert r3["disc_style"] == "D"
    assert r3["next_question"] is None

    # Further feedback can switch back to calm/structured style cleanly.
    r4 = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Actually please explain why step by step"},
    ).json()
    assert r4["disc_style"] == "C"


def test_multi_intent_sentence_and_ambiguous_clarification_flow(ai_unified_env: TestClient) -> None:
    client = ai_unified_env
    sid = "multi_1"

    # Single sentence combines emotion + exam stress + Calm Workspace minimize + Bengaluru affordable clinic lookup.
    combo = client.post(
        "/api/ai/respond",
        json={
            "session_id": sid,
            "user_text": "I feel anxious about my exams, please calm my workspace and find an affordable hospital in Bengaluru",
        },
    ).json()
    assert combo["intent"] == "multi_intent"
    assert set(["emotional_support", "academic_assistance", "desktop_request", "healthcare_request"]).issubset(
        set(combo["detected_intents"])
    )
    assert combo["desktop_task"]["state"] == "proposed"
    assert combo["desktop_task"]["actions"][0]["action_type"] == "calm_minimize"
    provider_ids = [p["provider_id"] for p in combo["healthcare_data"]["providers"]]
    assert "prov_govt_nimhans" in provider_ids

    # Decline pending calm minimize first so subsequent turn tests clarification cleanly.
    declined = client.post("/api/ai/respond", json={"session_id": sid, "user_text": "cancel"}).json()
    assert declined["desktop_task"]["state"] == "declined"

    # Underspecified command asks clarification instead of guessing an app.
    ambig = client.post("/api/ai/respond", json={"session_id": sid, "user_text": "open it"}).json()
    assert ambig["intent"] == "clarification_needed"
    assert ambig["clarification_needed"] is True
    assert ambig["desktop_task"] is None

    # Answering clarification resolves directly into consent-gated Notepad proposal.
    resolved = client.post("/api/ai/respond", json={"session_id": sid, "user_text": "notepad"}).json()
    assert resolved["desktop_task"]["state"] == "proposed"
    assert resolved["desktop_task"]["actions"][0]["target"] == "notepad"


def test_multilingual_mixed_languages_and_corrections(ai_unified_env: TestClient) -> None:
    client = ai_unified_env
    sid = "lang_mix_1"

    r_te = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Naku koncham tension ga undi, nidra sarigga ledu"},
    ).json()
    assert r_te["language"] == "te"

    r_kn = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Nange thumba ottada aagtide, nidde barthilla"},
    ).json()
    assert r_kn["language"] == "kn"

    r_hi = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Mujhe bahut tanaav hai, neend nahi aa rahi"},
    ).json()
    assert r_hi["language"] == "hi"

    r_ta = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Enaku romba tired ah irukku, thookkam illai"},
    ).json()
    assert r_ta["language"] == "ta"

    # Explicit spoken correction switches target language accurately.
    r_corr = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "No, speak Telugu not Hindi please"},
    ).json()
    assert r_corr["language"] == "te"


def test_strict_voice_permissions_reject_ambiguity_and_support_multilingual_consent(ai_unified_env: TestClient) -> None:
    client = ai_unified_env
    sid = "perm_strict_1"

    assert classify_permission_utterance("yes maybe I'm not sure") == "ambiguous"
    assert classify_permission_utterance("yes wait no") == "ambiguous"
    assert classify_permission_utterance("should I approve?") == "ambiguous"
    assert classify_permission_utterance("haan karo") == "approve"
    assert classify_permission_utterance("avunu cheyyandi") == "approve"
    assert classify_permission_utterance("vaddu") == "reject"

    # Propose desktop task requiring explicit permission.
    prop = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "open calculator"},
    ).json()
    assert prop["desktop_task"]["state"] == "proposed"

    # Ambiguous / hesitant voice speech MUST NOT execute protected desktop actions.
    for uncertain_phrase in ("ok maybe", "yes I'm not sure yet", "yes wait no", "should I approve?"):
        res = client.post("/api/ai/respond", json={"session_id": sid, "user_text": uncertain_phrase}).json()
        assert res["intent"] == "permission_clarification_needed"
        assert res["clarification_needed"] is True
        assert res["desktop_task"]["state"] == "proposed"

    # Clear Hindi voice approval executes safely.
    approved = client.post("/api/ai/respond", json={"session_id": sid, "user_text": "haan karo"}).json()
    assert approved["desktop_task"]["state"] == "completed"

    # Same ambiguity guard applies before exporting clinical handoff PDF.
    client.post("/api/ai/respond", json={"session_id": sid, "user_text": "prepare handoff preview"})
    hesitant_handoff = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "maybe approve handoff?"},
    ).json()
    assert hesitant_handoff["intent"] == "permission_clarification_needed"
    assert hesitant_handoff["clarification_needed"] is True


def test_personalized_non_repetitive_mentoring_and_gemini_failure_fallback(ai_unified_env: TestClient) -> None:
    client = ai_unified_env
    sid = "mentor_nonrep_1"

    activities: list[str] = []
    prompts = (
        "I feel stressed and tired from exams",
        "already tried breathing, another tip please",
        "something else for tonight sleep",
    )
    for text in prompts:
        res = client.post("/api/ai/respond", json={"session_id": sid, "user_text": text}).json()
        if res.get("personalized_activity"):
            activities.append(res["personalized_activity"])

    assert len(activities) >= 2
    assert len(set(activities)) == len(activities)

    # Waiting mentoring adapts without repeating prior activity IDs.
    wm1 = client.post(
        "/api/ai/mentoring/waiting",
        json={"session_id": sid, "minutes_waiting": 5, "user_text": "Waiting is long"},
    ).json()
    wm2 = client.post(
        "/api/ai/mentoring/waiting",
        json={"session_id": sid, "minutes_waiting": 15, "user_text": "Still waiting"},
    ).json()
    assert wm1["reply_text"] != wm2["reply_text"]

    # Verify /api/ai/gemini/verify cleanly reports unconfigured key.
    v_res = client.get("/api/ai/gemini/verify").json()
    assert v_res["configured"] is False
    assert v_res["live_connected"] is False

    # Simulated Gemini API timeout/failure falls back gracefully with latency & fallback_reason.
    class FailingInteractions:
        def create(self, **kwargs):
            raise RuntimeError("Simulated API network timeout")

    orchestrator.gemini = GeminiClient(
        api_key="fake-key-for-error-test",
        client_factory=lambda _k: type("FakeCli", (), {"interactions": FailingInteractions()})(),
    )
    fallback_res = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "I feel overwhelmed"},
    ).json()
    assert fallback_res["gemini_used"] is False
    assert fallback_res["fallback_reason"] == "api_error_fallback:RuntimeError"
    assert fallback_res["latency_ms"] is not None
    assert len(fallback_res["reply_text"]) > 10


def test_openai_fallback_when_gemini_fails_and_local_fallback_on_quota(ai_unified_env: TestClient) -> None:
    client = ai_unified_env

    class FailingGemini:
        def create(self, **kwargs):
            raise RuntimeError("503 service_unavailable")

    # Tier 1 Gemini fails -> Tier 2 OpenAI succeeds automatically
    ok_turn = StructuredGeminiTurn(
        reply_text="I am here with you. Take a calm 4-4-6 breath right now.",
        intent="stress_guidance",
        recommended_desktop_action=None,
        recommended_target=None,
        follow_up_question="Would a 5-minute break help?",
    )
    ok_transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"choices": [{"message": {"content": ok_turn.model_dump_json()}}]},
        )
    )
    orchestrator.gemini = GeminiClient(
        api_key="fake-g-key",
        client_factory=lambda _k: type("FakeCli", (), {"interactions": FailingGemini()})(),
        openai_client=OpenAIClient(api_key="fake-o-key", model="gpt-4o-mini", transport=ok_transport),
    )

    r_openai = client.post(
        "/api/ai/respond",
        json={"session_id": "fb_1", "user_text": "I feel overwhelmed today."},
    ).json()
    assert r_openai["gemini_used"] is False
    assert r_openai["openai_used"] is True
    assert r_openai["provider_used"] == "openai"
    assert r_openai["model"] == "gpt-4o-mini"
    assert "openai_fallback_after_" in (r_openai["fallback_reason"] or "")

    # Tier 1 Gemini fails AND Tier 2 OpenAI returns 429 quota -> Tier 3 Local offline preserves support
    quota_transport = httpx.MockTransport(
        lambda request: httpx.Response(
            429,
            json={"error": {"message": "credit_balance_exhausted", "code": "credit_balance_exhausted"}},
        )
    )
    orchestrator.gemini = GeminiClient(
        api_key="fake-g-key",
        client_factory=lambda _k: type("FakeCli", (), {"interactions": FailingGemini()})(),
        openai_client=OpenAIClient(api_key="fake-o-key", model="gpt-4o-mini", transport=quota_transport),
    )
    r_local = client.post(
        "/api/ai/respond",
        json={"session_id": "fb_1", "user_text": "What can help me unwind tonight?"},
    ).json()
    assert r_local["gemini_used"] is False
    assert r_local["openai_used"] is False
    assert r_local["provider_used"] == "local_offline"
    assert "http_429" in (r_local["fallback_reason"] or "")


def test_informed_consent_blocks_unconsented_sensitive_patient_data(ai_unified_env: TestClient) -> None:
    client = ai_unified_env
    sid = "consent_phi_1"
    cloud_calls: list[dict] = []

    class RecordingInteractions:
        def create(self, **kwargs):
            cloud_calls.append(kwargs)
            turn = StructuredGeminiTurn(
                reply_text="Thank you for sharing openly with consent. Let's take this step cleanly.",
                intent="mentoring_support",
            )
            return SimpleNamespace(id="int_consented_1", output_text=turn.model_dump_json())

    orchestrator.gemini = GeminiClient(
        api_key="fake-g-key",
        client_factory=lambda _k: SimpleNamespace(interactions=RecordingInteractions()),
    )

    # 1. Sensitive health context BEFORE consent -> MUST NOT call Gemini or OpenAI!
    unconsented = client.post(
        "/api/ai/respond",
        json={
            "session_id": sid,
            "user_text": "My therapist notes and symptom log show severe panic attacks after exams.",
            "context": {"symptom_notes": "Panic attacks every night", "mood_score": 3},
        },
    ).json()
    assert len(cloud_calls) == 0
    assert unconsented["cloud_consent_required"] is True
    assert unconsented["cloud_consent_granted"] is False
    assert unconsented["provider_used"] == "local_offline_consent_required"
    assert unconsented["gemini_used"] is False

    # 2. Ambiguous cloud consent phrase MUST keep consent False!
    amb_c = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Maybe allow cloud AI?"},
    ).json()
    assert amb_c["intent"] == "consent_clarification_needed"
    assert amb_c["cloud_consent_granted"] is False
    assert len(cloud_calls) == 0

    # 3. Explicit consent via /api/ai/consent grants cloud AI cleanly while blocking secrets/paths.
    granted = client.post(
        "/api/ai/consent",
        json={"session_id": sid, "cloud_ai_consent": True},
    ).json()
    assert granted["cloud_ai_consent"] is True

    consented = client.post(
        "/api/ai/respond",
        json={
            "session_id": sid,
            "user_text": "I had panic attacks after exams; help me pace tonight.",
            "context": {"mood_score": 3, "credentials": "NEVER_SEND_THIS"},
        },
    ).json()
    assert len(cloud_calls) == 1
    assert consented["cloud_consent_granted"] is True
    assert consented["provider_used"] == "gemini"
    assert consented["gemini_used"] is True
    assert "NEVER_SEND_THIS" not in cloud_calls[0]["input"]
    # Hindi prose containing "कहाँ" / "नहीं आ रहा" must never falsely match "हाँ"/"नहीं" approval/rejection.
    assert classify_permission_utterance("मुझे बहुत तनाव हो रहा है और समझ नहीं आ रहा कहाँ से शुरू करूँ") == "unrelated"
    assert classify_permission_utterance("हाँ, करो") == "approve"
    assert classify_permission_utterance("नहीं") == "reject"


def test_gemini_tts_requires_consent_and_falls_back_across_tts_models(ai_unified_env: TestClient) -> None:
    import base64

    tts_calls: list[dict[str, Any]] = []
    sample_wav_b64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")

    class FakeTtsInteractions:
        def create(self, **kwargs: Any) -> Any:
            tts_calls.append(kwargs)
            if kwargs["model"] == "gemini-3.8-flash-lite-tts":
                raise RuntimeError("503 temporary load")
            return SimpleNamespace(
                output_audio=SimpleNamespace(data=sample_wav_b64, mime_type="audio/wav")
            )

    orchestrator.gemini = GeminiClient(
        api_key="test-tts-key",
        client_factory=lambda _k: SimpleNamespace(interactions=FakeTtsInteractions()),
    )
    sid = "tts_consent_sess"
    # 1. Unconsented TTS MUST NOT invoke Gemini cloud TTS.
    blocked = ai_unified_env.post(
        "/api/ai/tts",
        json={"session_id": sid, "text": "ನಮಸ್ಕಾರ, ನಿಧಾನವಾಗಿ ಉಸಿರು ತೆಗೆದುಕೊಳ್ಳಿ.", "language": "kn"},
    ).json()
    assert blocked["available"] is False
    assert blocked["consent_required"] is True
    assert blocked["provider"] == "local_only"
    assert len(tts_calls) == 0

    # 2. Once consented, Gemini TTS synthesizes regional audio cleanly and fails over to backup TTS model.
    ok = ai_unified_env.post(
        "/api/ai/tts",
        json={
            "session_id": sid,
            "text": "ನಮಸ್ಕಾರ, ನಿಧಾನವಾಗಿ ಉಸಿರು ತೆಗೆದುಕೊಳ್ಳಿ.",
            "language": "kn",
            "cloud_consent": True,
        },
    ).json()
    assert ok["available"] is True
    assert ok["consent_granted"] is True
    assert ok["consent_required"] is False
    assert ok["provider"] == "gemini_tts"
    assert ok["model"] == "gemini-3.8-flash-tts"
    assert ok["mime_type"] == "audio/wav"
    assert ok["audio_base64"] == sample_wav_b64
    assert len(tts_calls) == 2


