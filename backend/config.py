"""Application settings loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _clean(val: Optional[str]) -> str:
    return (val or "").strip()


@dataclass
class Settings:
    """Centralized runtime settings with zero hardcoded secrets."""

    app_name: str = field(default_factory=lambda: _clean(os.getenv("APP_NAME")) or "CodeMentor AI")
    app_env: str = field(default_factory=lambda: _clean(os.getenv("APP_ENV")) or "development")
    api_host: str = field(default_factory=lambda: _clean(os.getenv("API_HOST")) or "127.0.0.1")
    api_port: int = field(default_factory=lambda: int(os.getenv("API_PORT", "8000")))

    # JWT
    jwt_secret_key: str = field(
        default_factory=lambda: _clean(os.getenv("JWT_SECRET_KEY"))
        or "dev-only-insecure-secret-set-JWT_SECRET_KEY-in-env"
    )
    jwt_algorithm: str = field(default_factory=lambda: _clean(os.getenv("JWT_ALGORITHM")) or "HS256")
    jwt_expire_minutes: int = field(
        default_factory=lambda: int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))
    )

    # PostgreSQL
    database_url: str = field(
        default_factory=lambda: _clean(os.getenv("DATABASE_URL"))
        or "postgresql+psycopg2://postgres:postgres@localhost:5432/codementor_ai"
    )

    # ChromaDB & Embeddings
    chroma_persist_dir: Path = field(
        default_factory=lambda: Path(_clean(os.getenv("CHROMA_PERSIST_DIR")) or (BASE_DIR / "data" / "chroma"))
    )
    embedding_provider: str = field(default_factory=lambda: (_clean(os.getenv("EMBEDDING_PROVIDER")) or "auto").lower())
    embedding_model: str = field(default_factory=lambda: _clean(os.getenv("EMBEDDING_MODEL")) or "all-MiniLM-L6-v2")

    # Knowledge Base & Datasets
    knowledge_base_dir: Path = field(default_factory=lambda: BASE_DIR / "knowledge_base")
    datasets_dir: Path = field(default_factory=lambda: BASE_DIR / "datasets")

    # LLM
    llm_provider: str = field(default_factory=lambda: (_clean(os.getenv("LLM_PROVIDER")) or "auto").lower())
    openai_api_key: str = field(default_factory=lambda: _clean(os.getenv("OPENAI_API_KEY")))
    gemini_api_key: str = field(
        default_factory=lambda: _clean(os.getenv("GEMINI_API_KEY")) or _clean(os.getenv("GOOGLE_API_KEY"))
    )
    groq_api_key: str = field(default_factory=lambda: _clean(os.getenv("GROQ_API_KEY")))
    llm_base_url: str = field(default_factory=lambda: _clean(os.getenv("LLM_BASE_URL")))
    llm_model: str = field(default_factory=lambda: _clean(os.getenv("LLM_MODEL")))
    llm_temperature: float = field(default_factory=lambda: float(os.getenv("LLM_TEMPERATURE", "0.3")))
    llm_timeout_sec: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SEC", "30.0")))
    llm_max_retries: int = field(default_factory=lambda: int(os.getenv("LLM_MAX_RETRIES", "2")))
    agent_max_wall_time_sec: float = field(
        default_factory=lambda: float(os.getenv("AGENT_MAX_WALL_TIME_SEC", "85.0"))
    )
    gemini_fallback_models_raw: str = field(
        default_factory=lambda: _clean(os.getenv("GEMINI_FALLBACK_MODELS"))
        or "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.7-flash,gemini-3.6-flash,gemini-3.5-flash"
    )

    # Code Execution (Judge0 / Docker)
    code_exec_provider: str = field(default_factory=lambda: (_clean(os.getenv("CODE_EXEC_PROVIDER")) or "judge0").lower())
    judge0_url: str = field(default_factory=lambda: _clean(os.getenv("JUDGE0_URL")).rstrip("/"))
    judge0_api_key: str = field(default_factory=lambda: _clean(os.getenv("JUDGE0_API_KEY")))
    judge0_host: str = field(default_factory=lambda: _clean(os.getenv("JUDGE0_HOST")))
    code_cpu_time_limit_sec: float = field(default_factory=lambda: float(os.getenv("CODE_CPU_TIME_LIMIT_SEC", "3.0")))
    code_wall_time_limit_sec: float = field(default_factory=lambda: float(os.getenv("CODE_WALL_TIME_LIMIT_SEC", "8.0")))
    code_memory_limit_kb: int = field(default_factory=lambda: int(os.getenv("CODE_MEMORY_LIMIT_KB", "131072")))

    def get_gemini_fallback_models(self, primary_model: str) -> list[str]:
        """Return deduplicated Gemini fallback models excluding the primary model."""
        raw = [m.strip() for m in self.gemini_fallback_models_raw.split(",") if m.strip()]
        return [m for m in dict.fromkeys(raw) if m != primary_model]

    def resolve_llm_config(self) -> dict:
        """Resolve active LLM provider config without exposing API keys."""
        provider = self.llm_provider
        if provider == "auto":
            if self.openai_api_key:
                provider = "openai"
            elif self.gemini_api_key:
                provider = "gemini"
            elif self.groq_api_key:
                provider = "groq"
            elif self.llm_base_url:
                provider = "custom"
            else:
                return {"configured": False, "provider": None, "model": None, "base_url": None, "api_key": ""}

        if provider == "openai" and self.openai_api_key:
            return {
                "configured": True,
                "provider": "openai",
                "model": self.llm_model or "gpt-4o-mini",
                "base_url": self.llm_base_url or None,
                "api_key": self.openai_api_key,
            }
        if provider in ("gemini", "google") and self.gemini_api_key:
            primary_model = self.llm_model or "gemini-3.5-flash-lite"
            return {
                "configured": True,
                "provider": "gemini",
                "model": primary_model,
                "base_url": None,  # Native ChatGoogleGenerativeAI endpoint (preserves thought signatures)
                "api_key": self.gemini_api_key,
                "fallback_models": self.get_gemini_fallback_models(primary_model),
            }
        if provider == "groq" and self.groq_api_key:
            return {
                "configured": True,
                "provider": "groq",
                "model": self.llm_model or "llama-3.3-70b-versatile",
                "base_url": self.llm_base_url or "https://api.groq.com/openai/v1",
                "api_key": self.groq_api_key,
            }
        if provider in ("ollama", "custom") and self.llm_base_url:
            return {
                "configured": True,
                "provider": provider,
                "model": self.llm_model or "llama3.1",
                "base_url": self.llm_base_url,
                "api_key": self.openai_api_key or "ollama",
            }
        return {"configured": False, "provider": None, "model": None, "base_url": None, "api_key": ""}


settings = Settings()
