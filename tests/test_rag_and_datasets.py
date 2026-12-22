"""Tests for RAG filtering, curriculum completeness, and datasets."""

from __future__ import annotations

from backend.ai.rag import retrieve_learning_material


def test_all_five_languages_and_60_topics_seeded(test_client):
    langs = test_client.get("/api/languages").json()
    slugs = {l["slug"] for l in langs}
    assert slugs == {"python", "java", "c", "cpp", "javascript"}
    assert sum(l["topic_count"] for l in langs) == 60


def test_rag_language_and_topic_isolation(test_client):
    py_docs = retrieve_learning_material("nested loops range off by one", language_slug="python", topic_slug="loops", n_results=3)
    assert len(py_docs) >= 1
    assert all(d["language_slug"] == "python" for d in py_docs)

    c_docs = retrieve_learning_material("pointer dereference address", language_slug="c", topic_slug="pointers", n_results=3)
    assert len(c_docs) >= 1
    assert all(d["language_slug"] == "c" for d in c_docs)

    js_docs = retrieve_learning_material("async await promise", language_slug="javascript", topic_slug="async-js", n_results=3)
    assert len(js_docs) >= 1
    assert all(d["language_slug"] == "javascript" for d in js_docs)


def test_auth_rejects_invalid_and_missing_tokens(test_client):
    assert test_client.get("/api/auth/me").status_code == 401
    assert test_client.get("/api/memory/overview", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401


def test_health_endpoint_reports_honest_status(test_client):
    h = test_client.get("/api/health").json()
    assert "database" in h and "chromadb" in h and "llm" in h and "code_execution" in h
    assert h["chromadb"]["connected"] is True
    assert h["chromadb"]["kb_chunks"] >= 60
