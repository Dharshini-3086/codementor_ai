"""Typed HTTP client connecting the Streamlit UI to the FastAPI backend."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Optional, Union

import httpx
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)

API_BASE = os.getenv("FRONTEND_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


class APIError(Exception):
    def __init__(self, message: str, status_code: int = 0, error_kind: str = "api_error"):
        super().__init__(message)
        self.status_code = status_code
        self.error_kind = error_kind


def _headers() -> dict[str, str]:
    token = st.session_state.get("auth_token")
    hdrs = {"Content-Type": "application/json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    return hdrs


def _request(
    method: str,
    path: str,
    json_body: Optional[dict] = None,
    params: Optional[dict] = None,
    timeout: Union[float, httpx.Timeout] = 30.0,
) -> Any:
    url = f"{API_BASE}{path}"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.request(method, url, json=json_body, params=params, headers=_headers())
    except httpx.ConnectError as exc:
        raise APIError(
            f"Cannot reach FastAPI backend at {API_BASE}. Make sure the backend is running on port 8000.",
            status_code=0,
            error_kind="connect_error",
        ) from exc
    except httpx.ConnectTimeout as exc:
        raise APIError(
            f"Timed out connecting to backend at {API_BASE}. Check that FastAPI is responsive.",
            status_code=0,
            error_kind="connect_timeout",
        ) from exc
    except httpx.ReadTimeout as exc:
        raise APIError(
            f"The backend took too long to respond on `{path}`. "
            "This usually happens when the AI model is temporarily overloaded. Please wait a moment and try again.",
            status_code=504,
            error_kind="read_timeout",
        ) from exc
    except httpx.RemoteProtocolError as exc:
        raise APIError(
            "Connection closed unexpectedly by the backend server. Check the FastAPI terminal logs.",
            status_code=0,
            error_kind="protocol_error",
        ) from exc
    except httpx.HTTPError as exc:
        raise APIError(f"HTTP communication error on `{path}`: {exc}", status_code=0, error_kind="http_error") from exc

    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:
            detail = resp.text
        raise APIError(str(detail), status_code=resp.status_code, error_kind="http_status")
    return resp.json()


def health() -> dict[str, Any]:
    return _request("GET", "/api/health", timeout=httpx.Timeout(connect=5.0, read=12.0, write=5.0, pool=5.0))


def cached_health(ttl_seconds: float = 15.0) -> dict[str, Any]:
    """Cache sidebar health checks briefly so reruns don't spam DB/ChromaDB."""
    now = time.monotonic()
    cached = st.session_state.get("_cached_health")
    cached_at = st.session_state.get("_cached_health_at", 0.0)
    if cached is not None and (now - cached_at) < ttl_seconds:
        return cached
    data = health()
    st.session_state["_cached_health"] = data
    st.session_state["_cached_health_at"] = now
    return data


def register(payload: dict[str, Any]) -> dict[str, Any]:
    return _request("POST", "/api/auth/register", json_body=payload)


def login(username_or_email: str, password: str) -> dict[str, Any]:
    return _request("POST", "/api/auth/login", json_body={"username_or_email": username_or_email, "password": password})


def get_me() -> dict[str, Any]:
    return _request("GET", "/api/auth/me")


def update_settings(payload: dict[str, Any]) -> dict[str, Any]:
    return _request("PATCH", "/api/auth/settings", json_body=payload)


def list_languages() -> list[dict[str, Any]]:
    return _request("GET", "/api/languages")


def list_topics(language_slug: str) -> list[dict[str, Any]]:
    return _request("GET", f"/api/languages/{language_slug}/topics")


def list_sessions() -> list[dict[str, Any]]:
    return _request("GET", "/api/tutor/sessions")


def get_session_messages(session_id: int) -> list[dict[str, Any]]:
    return _request("GET", f"/api/tutor/sessions/{session_id}/messages")


def tutor_chat(message: str, language_slug: str, topic_slug: Optional[str], session_id: Optional[int]) -> dict[str, Any]:
    # Backend enforces agent_max_wall_time_sec (default 85s); give frontend 120s read timeout
    # so the backend always finishes and returns a clean JSON response (or grounded fallback).
    return _request(
        "POST",
        "/api/tutor/chat",
        json_body={
            "message": message,
            "language_slug": language_slug,
            "topic_slug": topic_slug,
            "session_id": session_id,
        },
        timeout=httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0),
    )


def list_exercises(language_slug: Optional[str] = None) -> list[dict[str, Any]]:
    params = {"language_slug": language_slug} if language_slug else None
    return _request("GET", "/api/code/exercises", params=params)


def run_code(language_slug: str, source_code: str, stdin: str = "") -> dict[str, Any]:
    return _request(
        "POST",
        "/api/code/run",
        json_body={"language_slug": language_slug, "source_code": source_code, "stdin": stdin},
        timeout=30.0,
    )


def submit_code(language_slug: str, source_code: str, question_id: Optional[int] = None, topic_slug: Optional[str] = None, stdin: str = "") -> dict[str, Any]:
    return _request(
        "POST",
        "/api/code/submit",
        json_body={
            "language_slug": language_slug,
            "source_code": source_code,
            "question_id": question_id,
            "topic_slug": topic_slug,
            "stdin": stdin,
        },
        timeout=60.0,
    )


def list_submissions(limit: int = 20) -> list[dict[str, Any]]:
    return _request("GET", "/api/code/submissions", params={"limit": limit})


def generate_quiz(payload: dict[str, Any]) -> dict[str, Any]:
    return _request("POST", "/api/quiz/generate", json_body=payload, timeout=httpx.Timeout(connect=10.0, read=60.0, write=15.0, pool=10.0))


def submit_quiz(payload: dict[str, Any]) -> dict[str, Any]:
    return _request("POST", "/api/quiz/submit", json_body=payload)


def list_quiz_attempts(limit: int = 20) -> list[dict[str, Any]]:
    return _request("GET", "/api/quiz/attempts", params={"limit": limit})


def memory_overview(language_slug: Optional[str] = None) -> dict[str, Any]:
    params = {"language_slug": language_slug} if language_slug else None
    return _request("GET", "/api/memory/overview", params=params)


def delete_episodic(memory_id: int) -> dict[str, Any]:
    return _request("DELETE", f"/api/memory/episodic/{memory_id}")


def delete_semantic(memory_id: int) -> dict[str, Any]:
    return _request("DELETE", f"/api/memory/semantic/{memory_id}")


def dashboard_summary() -> dict[str, Any]:
    return _request("GET", "/api/dashboard/summary")


def dashboard_progress() -> dict[str, Any]:
    return _request("GET", "/api/dashboard/progress")


def refresh_recommendations(focus_language: Optional[str] = None) -> list[dict[str, Any]]:
    params = {"focus_language": focus_language} if focus_language else None
    return _request("POST", "/api/dashboard/recommendations/refresh", params=params)
