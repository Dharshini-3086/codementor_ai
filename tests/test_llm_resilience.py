"""Tests for Gemini 3.x content extraction, error classification, 503 fallback,
and atomic chat persistence (no duplicate/orphaned user messages).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage

from backend.ai.llm import LLMInvocationError, classify_llm_error, extract_text_content


def test_extract_text_content_handles_gemini_3_blocks():
    blocks = [
        {"type": "thinking", "thinking": "internal reasoning"},
        {"type": "text", "text": "Hello learner!", "extras": {"signature": "EqQBCqEB..."}},
        {"type": "text", "text": "Let's trace a loop."},
    ]
    assert extract_text_content(blocks) == "Hello learner!\nLet's trace a loop."
    assert extract_text_content("Plain string") == "Plain string"
    assert extract_text_content(None) == ""


def test_classify_llm_error_distinguishes_categories():
    e503 = classify_llm_error(RuntimeError("503 UNAVAILABLE: high demand"))
    assert e503["category"] == "temporary_unavailable" and e503["retryable"] is True

    e504 = classify_llm_error(RuntimeError("504 DEADLINE_EXCEEDED: Deadline expired"))
    assert e504["category"] == "temporary_unavailable" and e504["try_fallback"] is True

    e404 = classify_llm_error(RuntimeError("404 NOT_FOUND: models/gemini-2.0-flash is no longer available"))
    assert e404["category"] == "model_not_found" and e404["retryable"] is False and e404["try_fallback"] is True

    e401 = classify_llm_error(RuntimeError("401 API_KEY_INVALID"))
    assert e401["category"] == "auth_error" and e401["retryable"] is False and e401["try_fallback"] is False

    esig = classify_llm_error(RuntimeError("400 Function call is missing a thought_signature"))
    assert esig["category"] == "thought_signature_error" and esig["retryable"] is False


def test_tutor_returns_grounded_fallback_on_gemini_503(test_client):
    reg = test_client.post(
        "/api/auth/register",
        json={
            "username": "resilience_user",
            "email": "resilience@example.com",
            "full_name": "Resilience Tester",
            "password": "StrongPassword123!",
            "skill_level": "beginner",
            "explanation_style": "simple",
            "preferred_language": "python",
        },
    )
    assert reg.status_code == 201
    hdrs = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    fake_cfg = {
        "configured": True,
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "base_url": None,
        "api_key": "fake-test-key",
        "fallback_models": ["gemini-3.1-flash-lite"],
    }
    err = LLMInvocationError(
        "temporary_unavailable",
        "The AI service is temporarily experiencing high demand (503). Please try again shortly.",
        detail="503 UNAVAILABLE",
        model="gemini-3.5-flash-lite",
    )

    with (
        patch("backend.ai.agent.settings.resolve_llm_config", return_value=fake_cfg),
        patch("backend.ai.agent.invoke_with_retry_and_fallback", side_effect=err),
    ):
        resp = test_client.post(
            "/api/tutor/chat",
            headers=hdrs,
            json={
                "message": "Explain python loops simply.",
                "language_slug": "python",
                "topic_slug": "loops",
            },
        )

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["used_fallback"] is True
    assert data["llm_error_category"] == "temporary_unavailable"
    assert "503" in data["reply"]
    assert len(data["retrieved_resources"]) >= 1

    # Confirm both user & assistant messages saved once each (no duplicates!)
    msgs = test_client.get(f"/api/tutor/sessions/{data['session_id']}/messages", headers=hdrs).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_tutor_preserves_original_aimessage_on_tool_call(test_client):
    reg = test_client.post(
        "/api/auth/register",
        json={
            "username": "tool_sig_user",
            "email": "toolsig@example.com",
            "full_name": "Tool Sig User",
            "password": "StrongPassword123!",
            "skill_level": "beginner",
            "explanation_style": "simple",
            "preferred_language": "python",
        },
    )
    assert reg.status_code == 201
    hdrs = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    fake_cfg = {
        "configured": True,
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "base_url": None,
        "api_key": "fake-test-key",
        "fallback_models": [],
    }
    first_ai = AIMessage(
        content=[],
        tool_calls=[{"name": "recommend_next_topic", "args": {"language_slug": "python"}, "id": "call_sig_1"}],
        additional_kwargs={"__gemini_function_call_thought_signatures__": {"call_sig_1": "SIG_BYTES_TOKEN"}},
    )
    second_ai = AIMessage(
        content=[{"type": "text", "text": "Great question! Start with **Variables and Data Types**.", "extras": {"signature": "SIG2"}}],
    )

    seen_calls = []

    def fake_invoke(messages, tools=None, temperature=None, deadline_ts=None):
        seen_calls.append(list(messages))
        if len(seen_calls) == 1:
            return first_ai, {"provider": "gemini", "model": "gemini-3.5-flash-lite", "attempts": 1}
        return second_ai, {"provider": "gemini", "model": "gemini-3.5-flash-lite", "attempts": 1}

    with (
        patch("backend.ai.agent.settings.resolve_llm_config", return_value=fake_cfg),
        patch("backend.ai.agent.invoke_with_retry_and_fallback", side_effect=fake_invoke),
    ):
        resp = test_client.post(
            "/api/tutor/chat",
            headers=hdrs,
            json={"message": "What should I learn next in Python?", "language_slug": "python"},
        )

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["used_fallback"] is False
    assert data["reply"] == "Great question! Start with **Variables and Data Types**."
    assert "recommend_next_topic" in data["tools_used"]
    # Verify original AIMessage with thought_signature metadata was preserved in turn 2
    assert len(seen_calls) == 2
    turn2_ai = [m for m in seen_calls[1] if isinstance(m, AIMessage)][-1]
    assert turn2_ai.additional_kwargs.get("__gemini_function_call_thought_signatures__") == {"call_sig_1": "SIG_BYTES_TOKEN"}
    # Verify no duplicate HumanMessage for the current turn
    turn1_humans = [m for m in seen_calls[0] if m.type == "human"]
    assert len(turn1_humans) == 1
