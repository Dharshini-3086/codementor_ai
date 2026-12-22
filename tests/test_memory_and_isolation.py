"""End-to-end verification of ALL 7 Evaluation Scenarios from Section 9.

Test 1: Student learns Python loops and struggles with nested loops -> recorded.
Test 2: Student logs out and logs in again -> previous history retrieved.
Test 3: Student requests a new Python exercise -> considers weakness & recommends loops revision/exercise.
Test 4: Student improves and scores 90% -> updates weak-topic assessment to improving/strong.
Test 5: Student switches from Python to Java -> retrieves Java history without mixing Python.
Test 6: Different student logs in -> cannot view or delete previous student's memories.
Test 7: Student submits incorrect code -> evaluates error & returns understandable explanation.
Plus:   Single wrong answer must NOT permanently mark a topic as weak.
"""

from __future__ import annotations

from unittest.mock import patch


def _register_and_headers(client, username: str, email: str, name: str) -> tuple[dict, int]:
    resp = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "full_name": name,
            "password": "StrongPassword123!",
            "skill_level": "beginner",
            "explanation_style": "simple",
            "preferred_language": "python",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["student"]["id"]


def test_scenarios_1_to_7_end_to_end(test_client):
    # --- Register Student A ---
    hdrs_a, id_a = _register_and_headers(test_client, "student_a", "a@example.com", "Asha Learner")

    # -----------------------------------------------------------------------
    # TEST 1: Student learns Python loops and struggles with nested loops
    # -----------------------------------------------------------------------
    r1 = test_client.post(
        "/api/tutor/chat",
        headers=hdrs_a,
        json={
            "message": "I am learning Python loops and I struggle with nested loops.",
            "language_slug": "python",
            "topic_slug": "loops",
        },
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["language_slug"] == "python"
    assert d1["topic_slug"] == "loops"
    assert len(d1["saved_events"]) >= 1
    assert "save_learning_event" in d1["tools_used"]
    assert "update_semantic_memory" in d1["tools_used"]

    # Anti-overreaction check: a SINGLE low signal stays "emerging", NOT permanently "weak"
    ov_after_one = test_client.get("/api/memory/overview?language_slug=python", headers=hdrs_a).json()
    loop_sem_1 = next(m for m in ov_after_one["semantic_memories"] if m["topic_slug"] == "loops")
    assert loop_sem_1["status"] == "emerging", f"Single mistake should be tentative, got {loop_sem_1['status']}"

    # Second low-evidence signal (40% quiz score) -> NOW genuinely flagged as weak
    quiz_gen = test_client.post(
        "/api/quiz/generate",
        headers=hdrs_a,
        json={"language_slug": "python", "topic_slug": "loops", "num_questions": 2, "use_ai_generation": False},
    )
    assert quiz_gen.status_code == 200
    qs = quiz_gen.json()["questions"]
    assert len(qs) >= 2
    wrong_submit = test_client.post(
        "/api/quiz/submit",
        headers=hdrs_a,
        json={
            "language_slug": "python",
            "topic_slug": "loops",
            "difficulty": "beginner",
            "answers": [{"question_id": q["id"], "student_answer": "__intentionally_wrong__"} for q in qs],
        },
    )
    assert wrong_submit.status_code == 200
    assert wrong_submit.json()["score_percent"] == 0.0
    assert wrong_submit.json()["memory_update"]["status"] == "weak"

    # -----------------------------------------------------------------------
    # TEST 2: Student logs out and logs in again -> retrieves previous history
    # -----------------------------------------------------------------------
    login_a = test_client.post(
        "/api/auth/login",
        json={"username_or_email": "student_a", "password": "StrongPassword123!"},
    )
    assert login_a.status_code == 200
    hdrs_a2 = {"Authorization": f"Bearer {login_a.json()['access_token']}"}
    ov2 = test_client.get("/api/memory/overview?language_slug=python", headers=hdrs_a2).json()
    assert len(ov2["episodic_memories"]) >= 2
    assert any(m["topic_slug"] == "loops" and m["status"] == "weak" for m in ov2["semantic_memories"])

    # -----------------------------------------------------------------------
    # TEST 3: Student requests a new Python exercise -> uses previous weakness
    # -----------------------------------------------------------------------
    r3 = test_client.post(
        "/api/tutor/chat",
        headers=hdrs_a2,
        json={
            "message": "Please give me a new Python coding exercise.",
            "language_slug": "python",
        },
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["recommended_next"]["topic_slug"] == "loops"
    assert d3["recommended_next"]["rec_type"] == "revision"
    assert any(m.get("topic_slug") == "loops" for m in d3["retrieved_memories"])

    # -----------------------------------------------------------------------
    # TEST 4: Student improves and scores 90% -> updates weak-topic assessment
    # -----------------------------------------------------------------------
    r4 = test_client.post(
        "/api/tutor/chat",
        headers=hdrs_a2,
        json={
            "message": "I practiced Python loops and scored 90% on my latest test!",
            "language_slug": "python",
            "topic_slug": "loops",
        },
    )
    assert r4.status_code == 200
    ov4 = test_client.get("/api/memory/overview?language_slug=python", headers=hdrs_a2).json()
    loop_sem_4 = next(m for m in ov4["semantic_memories"] if m["topic_slug"] == "loops")
    assert loop_sem_4["status"] in ("improving", "strong"), f"Expected improvement, got {loop_sem_4}"
    assert len(loop_sem_4["history_json"]) >= 3

    # -----------------------------------------------------------------------
    # TEST 5: Student switches from Python to Java -> NO mixing of Python memory
    # -----------------------------------------------------------------------
    r5 = test_client.post(
        "/api/tutor/chat",
        headers=hdrs_a2,
        json={
            "message": "Let's learn Java OOP concepts now.",
            "language_slug": "java",
            "topic_slug": "oop",
        },
    )
    assert r5.status_code == 200
    d5 = r5.json()
    assert d5["language_slug"] == "java"
    for rm in d5["retrieved_memories"]:
        assert rm.get("language_slug") in ("java", None, "general"), f"Python memory leaked into Java: {rm}"
    for doc in d5["retrieved_resources"]:
        assert doc["language_slug"] == "java", f"Non-Java RAG resource returned: {doc}"

    # -----------------------------------------------------------------------
    # TEST 6: Different student logs in -> STRICT memory isolation
    # -----------------------------------------------------------------------
    hdrs_b, id_b = _register_and_headers(test_client, "student_b", "b@example.com", "Ben Coder")
    assert id_b != id_a

    ov_b = test_client.get("/api/memory/overview", headers=hdrs_b).json()
    assert ov_b["episodic_memories"] == []
    assert ov_b["semantic_memories"] == []

    # Student B must NOT be able to delete Student A's memory
    a_ep_id = ov4["episodic_memories"][0]["id"]
    del_attempt = test_client.delete(f"/api/memory/episodic/{a_ep_id}", headers=hdrs_b)
    assert del_attempt.status_code == 404

    # Student B must NOT be able to read Student A's session messages
    a_session_id = d1["session_id"]
    sess_attempt = test_client.get(f"/api/tutor/sessions/{a_session_id}/messages", headers=hdrs_b)
    assert sess_attempt.status_code == 404

    # -----------------------------------------------------------------------
    # TEST 7: Student submits incorrect code -> evaluated & explained clearly
    # -----------------------------------------------------------------------
    exercises = test_client.get("/api/code/exercises?language_slug=python", headers=hdrs_a2).json()
    loop_ex = next(e for e in exercises if e["external_id"] == "mbpp_py_003")

    fake_judge0_result = {
        "configured": True,
        "provider": "judge0",
        "status": "error",
        "stdout": "",
        "stderr": "NameError: name 'totl' is not defined",
        "compile_output": "",
        "execution_time_ms": 18.4,
        "memory_kb": 4200,
        "error_type": "NameError",
        "message": "Runtime Error (NZEC)",
    }
    with patch("backend.services.submission_service.execute_code_sandboxed", return_value=fake_judge0_result):
        sub_resp = test_client.post(
            "/api/code/submit",
            headers=hdrs_a2,
            json={
                "language_slug": "python",
                "question_id": loop_ex["id"],
                "source_code": "n = int(input())\ntotal = 0\nprint(totl)\n",
            },
        )
    assert sub_resp.status_code == 200, sub_resp.text
    sub = sub_resp.json()
    assert sub["passed"] is False
    assert sub["error_type"] == "NameError"
    assert "NameError" in sub["ai_feedback"]
    assert len(sub["test_results_json"]) >= 1

    # Also verify Student A CAN delete their own memory
    del_ok = test_client.delete(f"/api/memory/episodic/{a_ep_id}", headers=hdrs_a2)
    assert del_ok.status_code == 200
    assert del_ok.json()["deleted"] is True


def test_unconfigured_sandbox_never_executes_locally(test_client):
    """Ensure untrusted student code is NEVER run directly on the server when Judge0 is unconfigured."""
    hdrs, _ = _register_and_headers(test_client, "sandbox_check", "sb@example.com", "Safe User")
    resp = test_client.post(
        "/api/code/run",
        headers=hdrs,
        json={"language_slug": "python", "source_code": "print(2 + 2)"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["configured"] is False
    assert data["status"] == "not_configured"
    assert data["stdout"] == ""
