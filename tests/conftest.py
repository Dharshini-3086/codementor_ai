"""Pytest fixtures providing isolated test DB & ChromaDB directory per test session."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend import database  # noqa: E402
from backend.ai import rag  # noqa: E402
from backend.seed import seed_all  # noqa: E402


@pytest.fixture(scope="module")
def test_client(tmp_path_factory):
    """Create a FastAPI TestClient wired to a fresh temp SQLite DB & temp ChromaDB dir."""
    tmp_dir = tmp_path_factory.mktemp("codementor_test")
    db_file = tmp_dir / "test_codementor.db"
    chroma_dir = tmp_dir / "chroma"

    database.reconfigure_database(f"sqlite:///{db_file}")
    rag.chroma_manager.reset_path(chroma_dir)

    database.init_db()
    db = database.SessionLocal()
    try:
        seed_all(db)
    finally:
        db.close()

    # Use deterministic offline hash embeddings in test env so pytest runs fast with no internet requirement
    from backend.ai import embeddings

    embeddings._cached_fn = embeddings.HashFallbackEmbedding(dim=384)
    embeddings._cached_label = "test-hash-384"

    rag.index_knowledge_base(force=True)

    # Disable external LLM/Judge0 keys inside test run unless explicitly mocked
    from backend.config import settings

    os.environ["OPENAI_API_KEY"] = ""
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["GROQ_API_KEY"] = ""
    settings.openai_api_key = ""
    settings.gemini_api_key = ""
    settings.groq_api_key = ""
    settings.llm_base_url = ""

    from backend.main import app

    with TestClient(app) as client:
        yield client
