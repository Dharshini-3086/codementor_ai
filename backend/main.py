"""CodeMentor AI FastAPI Application Entrypoint."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("codementor.api")

from backend.ai.code_runner import get_code_exec_status
from backend.ai.llm import get_llm_status
from backend.ai.rag import chroma_manager, index_knowledge_base
from backend.config import settings
from backend.database import SessionLocal, check_db_connection, init_db
from backend.routers import (
    auth_router,
    code_router,
    curriculum_router,
    dashboard_router,
    memory_router,
    quiz_router,
    tutor_router,
)
from backend.seed import seed_all


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize DB schema, seed curriculum/datasets, and index ChromaDB knowledge base."""
    ok, dialect, _err = check_db_connection()
    if ok:
        init_db()
        db = SessionLocal()
        try:
            seed_all(db)
        finally:
            db.close()

    try:
        index_knowledge_base()
    except Exception:
        # Chroma health endpoint reports any indexing issue honestly
        pass
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Intelligent Programming Tutor with 3-Layer Long-Term Agent Memory, LangGraph, RAG, and Sandboxed Execution.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def timing_middleware(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if request.url.path != "/api/health" or elapsed_ms > 500:
        logger.info("%s %s -> %d (%.1fms)", request.method, request.url.path, response.status_code, elapsed_ms)
    return response

app.include_router(auth_router.router)
app.include_router(curriculum_router.router)
app.include_router(tutor_router.router)
app.include_router(code_router.router)
app.include_router(quiz_router.router)
app.include_router(memory_router.router)
app.include_router(dashboard_router.router)


@app.get("/api/health", tags=["System"])
def health_check():
    db_ok, dialect, db_err = check_db_connection()
    return {
        "app": settings.app_name,
        "status": "ok" if db_ok else "degraded",
        "database": {"connected": db_ok, "dialect": dialect, "error": db_err},
        "chromadb": chroma_manager.status(),
        "llm": get_llm_status(),
        "code_execution": get_code_exec_status(),
    }


@app.get("/", tags=["System"])
def root():
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "health": "/api/health",
    }
