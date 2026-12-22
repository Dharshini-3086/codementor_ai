"""Multi-provider LLM factory with native Gemini support, error classification,
bounded exponential backoff, fallback models, and safe content extraction.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Optional

from backend.config import settings

logger = logging.getLogger("codementor.llm")

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class LLMInvocationError(RuntimeError):
    """Structured LLM error distinguishing temporary outages from config/auth issues."""

    def __init__(self, category: str, user_message: str, detail: str = "", model: str = ""):
        super().__init__(user_message)
        self.category = category
        self.user_message = user_message
        self.detail = detail
        self.model = model


def get_llm_status() -> dict[str, Any]:
    cfg = settings.resolve_llm_config()
    return {
        "configured": cfg["configured"],
        "provider": cfg["provider"],
        "model": cfg["model"],
        "base_url": cfg["base_url"],
        "fallback_models": cfg.get("fallback_models", []),
    }


def extract_text_content(content: Any) -> str:
    """Safely extract readable Markdown text from LangChain message content.

    Gemini 3.x models via ChatGoogleGenerativeAI return content as a list of dicts,
    e.g. [{'type': 'text', 'text': '...', 'extras': {'signature': '...'}}] or
    [{'type': 'thinking', 'thinking': '...'}, {'type': 'text', 'text': '...'}].
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                item_type = item.get("type")
                if item_type in ("thinking", "thought"):
                    continue
                if "text" in item and isinstance(item["text"], str):
                    parts.append(item["text"])
        return "\n".join(p for p in parts if p).strip()
    if isinstance(content, dict) and isinstance(content.get("text"), str):
        return content["text"].strip()
    return str(content).strip()


def _is_gemini_3_or_newer(model_name: str) -> bool:
    return bool(re.search(r"gemini-[3-9]", (model_name or "").lower()))


def classify_llm_error(exc: Exception) -> dict[str, Any]:
    """Classify an LLM exception so retry logic never retries unrecoverable failures."""
    text = f"{type(exc).__name__}: {exc}"
    low = text.lower()

    # Auth / API key errors (never retry)
    if any(k in low for k in ["api_key_invalid", "invalid api key", "permission_denied", "unauthenticated"]) or re.search(
        r"\b(401|403)\b", low
    ):
        return {
            "category": "auth_error",
            "retryable": False,
            "try_fallback": False,
            "user_message": "Gemini/LLM authentication failed. Please check that your API key in `.env` is valid and has access.",
        }

    # Missing/retired model (do not retry same model; allow fallback model)
    if any(k in low for k in ["model not found", "no longer available", "not_found"]) or re.search(r"\b404\b", low):
        return {
            "category": "model_not_found",
            "retryable": False,
            "try_fallback": True,
            "user_message": "The configured AI model is unavailable or retired. Update `LLM_MODEL` in `.env`.",
        }

    # Bad request / tool-signature mismatch (never blind-retry)
    if "thought_signature" in low:
        return {
            "category": "thought_signature_error",
            "retryable": False,
            "try_fallback": False,
            "user_message": (
                "Gemini rejected a tool call due to a missing thought_signature. "
                "Ensure `LLM_PROVIDER=gemini` uses native `ChatGoogleGenerativeAI`."
            ),
        }
    if "invalid_argument" in low or re.search(r"\b400\b", low):
        return {
            "category": "bad_request",
            "retryable": False,
            "try_fallback": False,
            "user_message": "The AI provider rejected the request format (HTTP 400). Check backend logs for details.",
        }

    # Temporary rate limit / high demand / timeout (retry with backoff + fallback model)
    code_match = re.search(r"\b(429|500|502|503|504)\b", low)
    if (
        code_match
        or any(
            k in low
            for k in [
                "unavailable",
                "high demand",
                "deadline_exceeded",
                "deadline expired",
                "overloaded",
                "resource_exhausted",
                "rate limit",
                "timed out",
                "read timeout",
                "timeout",
            ]
        )
    ):
        status = f" ({code_match.group(1)})" if code_match else ""
        return {
            "category": "temporary_unavailable",
            "retryable": True,
            "try_fallback": True,
            "user_message": f"The AI service is temporarily experiencing high demand or timed out{status}. Please try again shortly.",
        }

    # Network connectivity issues
    if any(k in low for k in ["connecterror", "connection reset", "connection refused", "dns", "name or service", "network"]):
        return {
            "category": "network_error",
            "retryable": True,
            "try_fallback": False,
            "user_message": "Could not reach the AI provider due to a network connectivity issue.",
        }

    return {
        "category": "unknown",
        "retryable": False,
        "try_fallback": False,
        "user_message": f"Unexpected AI provider error ({type(exc).__name__}).",
    }


def get_chat_model(
    temperature: Optional[float] = None,
    model_override: Optional[str] = None,
    timeout: Optional[float] = None,
    max_retries: Optional[int] = None,
):
    """Create the configured chat model without hiding retries inside the SDK when controlled externally."""
    cfg = settings.resolve_llm_config()
    if not cfg["configured"]:
        return None

    model_name = model_override or cfg["model"]
    temp = settings.llm_temperature if temperature is None else temperature
    req_timeout = settings.llm_timeout_sec if timeout is None else timeout
    retries = 0 if max_retries is None else max_retries
    provider = cfg["provider"].lower()

    if provider in ("gemini", "google"):
        from langchain_google_genai import ChatGoogleGenerativeAI

        kwargs: dict[str, Any] = {
            "model": model_name,
            "api_key": cfg["api_key"],
            "timeout": req_timeout,
            "max_retries": retries,
        }
        # Gemini 3.x models use fixed sampling defaults; omit temperature to avoid warnings.
        if not _is_gemini_3_or_newer(model_name):
            kwargs["temperature"] = temp
        return ChatGoogleGenerativeAI(**kwargs)

    from langchain_openai import ChatOpenAI

    kwargs = {
        "model": model_name,
        "api_key": cfg["api_key"],
        "temperature": temp,
        "timeout": req_timeout,
        "max_retries": retries,
    }
    if cfg["base_url"]:
        kwargs["base_url"] = cfg["base_url"]
    return ChatOpenAI(**kwargs)


def invoke_with_retry_and_fallback(
    messages: Any,
    tools: Optional[list] = None,
    temperature: Optional[float] = None,
    deadline_ts: Optional[float] = None,
) -> tuple[Any, dict[str, Any]]:
    """Invoke the configured LLM with bounded exponential backoff and Gemini fallback models.

    Returns (ai_message, metadata_dict) on success.
    Raises LLMInvocationError with clear category on unrecoverable or exhausted errors.
    """
    cfg = settings.resolve_llm_config()
    if not cfg["configured"]:
        raise LLMInvocationError("not_configured", "LLM API is not configured in `.env`.")

    provider = cfg["provider"].lower()
    primary = cfg["model"]
    if provider in ("gemini", "google"):
        candidates = [primary] + list(cfg.get("fallback_models") or [])
    else:
        candidates = [primary]

    max_attempts_per_model = max(1, settings.llm_max_retries + 1) if len(candidates) == 1 else 2
    last_info: dict[str, Any] = {"category": "unknown", "user_message": "AI request failed."}
    last_detail = ""
    last_model = primary
    attempts_made = 0

    for model_name in candidates:
        last_model = model_name
        # Keep primary model responsive, give fallback models bounded attempts
        per_model_attempts = max_attempts_per_model if model_name == primary else 1

        for attempt in range(1, per_model_attempts + 1):
            remaining = (deadline_ts - time.monotonic()) if deadline_ts else settings.llm_timeout_sec
            if remaining <= 4.0:
                raise LLMInvocationError(
                    "temporary_unavailable",
                    "The AI request reached its safety time budget while waiting for Gemini. Showing a grounded fallback instead.",
                    detail=last_detail or "Wall-clock deadline reached",
                    model=last_model,
                )

            per_attempt_timeout = max(8.0, min(settings.llm_timeout_sec, remaining - 2.0))
            llm = get_chat_model(
                temperature=temperature,
                model_override=model_name,
                timeout=per_attempt_timeout,
                max_retries=0,  # Retry handled explicitly below for predictable wall-clock timing
            )
            runnable = llm.bind_tools(tools) if tools else llm
            attempts_made += 1

            t0 = time.perf_counter()
            try:
                ai_msg = runnable.invoke(messages)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                logger.info(
                    "LLM invoke OK provider=%s model=%s attempt=%d elapsed_ms=%.1f",
                    provider,
                    model_name,
                    attempt,
                    elapsed_ms,
                )
                return ai_msg, {
                    "provider": provider,
                    "model": model_name,
                    "attempts": attempts_made,
                    "elapsed_ms": round(elapsed_ms, 1),
                    "used_fallback_model": model_name != primary,
                }
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                info = classify_llm_error(exc)
                last_info = info
                last_detail = f"{type(exc).__name__}: {str(exc)[:300]}"
                logger.warning(
                    "LLM invoke FAIL provider=%s model=%s attempt=%d/%d category=%s elapsed_ms=%.1f err=%s",
                    provider,
                    model_name,
                    attempt,
                    per_model_attempts,
                    info["category"],
                    elapsed_ms,
                    last_detail[:180],
                )

                # Never retry auth/signature/bad-request failures
                if not info["retryable"] and not info["try_fallback"]:
                    raise LLMInvocationError(
                        info["category"], info["user_message"], detail=last_detail, model=model_name
                    ) from exc

                # Move straight to fallback model if this model doesn't exist
                if info["category"] == "model_not_found":
                    break

                # Exponential backoff before retrying the SAME model
                if info["retryable"] and attempt < per_model_attempts:
                    delay = min(2.0 ** (attempt - 1), 4.0)
                    rem_after = (deadline_ts - time.monotonic()) if deadline_ts else 30.0
                    if rem_after > delay + 8.0:
                        time.sleep(delay)
                    else:
                        break

        if not last_info.get("try_fallback", False):
            break

    raise LLMInvocationError(
        last_info["category"],
        last_info["user_message"],
        detail=last_detail,
        model=last_model,
    )
