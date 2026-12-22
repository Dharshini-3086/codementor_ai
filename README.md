# CodeMentor AI — Intelligent Programming Tutor with Long-Term Memory

An Agentic AI programming tutor built with **FastAPI**, **Streamlit**, **LangGraph**, **PostgreSQL**, **ChromaDB**, and **Judge0 / Docker** sandboxed code execution.

Supports **Python, Java, C, C++, and JavaScript** with 60 structured curriculum topics (12 per language), RAG-grounded explanations, adaptive quizzes, and a **3-layer persistent long-term memory system** strictly isolated per student.

---

## Key Features

- **Student Authentication**: Registration/login with **bcrypt** password hashing and **JWT** bearer authentication. Every student's data and memories are strictly isolated.
- **3-Layer Long-Term Agent Memory** (PostgreSQL + ChromaDB):
  1. **Short-term memory**: Active conversation turns, current language/topic, and session context.
  2. **Episodic memory**: Timestamped learning events (`struggle`, `quiz_score`, `exercise_passed`, `exercise_failed`, `explanation_request`) with near-duplicate suppression.
  3. **Semantic memory**: Evidence-weighted generalized beliefs (`mastery_score`, `confidence`, `status`, belief update history). A single mistake is treated as *emerging* (tentative), **never** permanently flagged as weak without repeated evidence. Strong later performance upgrades the topic to *improving* / *strong*.
  - Students can view, filter, inspect belief evolution charts, and **delete** any stored memory from both PostgreSQL and ChromaDB.
- **LangGraph Tutor Agent with 10 Bound Tools**:
  `get_student_memory`, `get_learning_history`, `get_weak_topics`, `retrieve_learning_material`, `generate_quiz`, `execute_code`, `evaluate_submission`, `save_learning_event`, `update_semantic_memory`, `recommend_next_topic`.
- **ChromaDB RAG Knowledge Base**: 60 curated Markdown lessons organized by language & topic with section-aware chunking and strict language/topic metadata filtering.
- **Adaptive Quizzes**: MCQ, predict-the-output, find-the-error, and coding challenges drawn from curated local datasets + optional live AI question generation.
- **Secure Code Execution**: Integrates with **Judge0 CE** (RapidAPI or self-hosted) or an optional isolated **Docker** sandbox (`--network none`, CPU/memory/PID caps, read-only root). Untrusted student code is **never** executed directly on the FastAPI server.
- **Modern Streamlit SaaS UI**: 8 views — Login/Register, Dashboard, AI Tutor Chat, Code Editor, Practice & Quizzes, Learning Progress, My Memory, Settings & Live Health.

---

## Architecture Overview

```
codementor_ai/
├── backend/
│   ├── config.py              # Environment variable configuration
│   ├── database.py            # SQLAlchemy 2.0 engine & session management
│   ├── models.py              # All 10 required tables + chat_messages
│   ├── schemas.py             # Pydantic validation schemas
│   ├── auth.py                # bcrypt + JWT auth guard
│   ├── curriculum_data.py     # 5 languages x 12 topics (60 topics)
│   ├── seed.py                # Idempotent seeding of curriculum & question bank
│   ├── ai/
│   │   ├── llm.py             # OpenAI / Gemini / Groq / Ollama ChatOpenAI factory
│   │   ├── embeddings.py      # SentenceTransformers -> ONNX MiniLM-L6-v2 -> offline fallback
│   │   ├── rag.py             # ChromaDB indexing & filtered retrieval
│   │   ├── memory.py          # 3-layer memory manager (SQL + ChromaDB)
│   │   ├── code_runner.py     # Judge0 API & optional Docker sandbox
│   │   ├── tools.py           # 10 LangChain @tool functions
│   │   └── agent.py           # LangGraph StateGraph workflow
│   ├── services/              # Adaptive quiz, submission eval, analytics & recommendations
│   ├── routers/               # FastAPI route modules
│   └── main.py                # FastAPI entrypoint
├── frontend/
│   ├── app.py                 # Streamlit entrypoint & sidebar nav
│   ├── api_client.py          # HTTP client for FastAPI backend
│   ├── styles.py              # Custom SaaS CSS
│   └── views/                 # 8 modular page views
├── knowledge_base/            # 60 structured Markdown lessons (5 languages x 12 topics)
├── datasets/                  # MBPP-style, HumanEval-style & multi-language curated bank
├── scripts/build_knowledge_base.py
└── tests/                     # Pytest suite verifying Scenarios 1-7 & RAG isolation
```

---

## Setup & Installation

### 1. Install Dependencies

```bash
cd codementor_ai
pip install -r requirements.txt
```

*(Optional: install `sentence-transformers` if you prefer PyTorch embeddings instead of ChromaDB's built-in lightweight ONNX `all-MiniLM-L6-v2`.)*

### 2. Configure PostgreSQL

Create a PostgreSQL database (for example in PostgreSQL 18):

```sql
CREATE DATABASE codementor_ai;
```

### 3. Configure `.env`

Copy `.env.example` to `.env` and fill in your credentials (never commit `.env`):

```bash
cp .env.example .env
```

Required / supported variables:
- `DATABASE_URL`: e.g. `postgresql+psycopg2://postgres:<password>@localhost:5432/codementor_ai`
- `JWT_SECRET_KEY`: long random string (`python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- **LLM API** (provide at least one):
  - `OPENAI_API_KEY` (default model `gpt-4o-mini`)
  - `GEMINI_API_KEY` (default model `gemini-3.8-flash`)
  - `GROQ_API_KEY` (default model `llama-3.3-70b-versatile`)
  - `LLM_BASE_URL` + `LLM_MODEL` for Ollama/vLLM/custom OpenAI-compatible servers
- **Code Execution Sandbox** (choose one):
  - Judge0 RapidAPI: `CODE_EXEC_PROVIDER=judge0`, `JUDGE0_URL=https://judge0-ce.p.rapidapi.com`, `JUDGE0_API_KEY=...`, `JUDGE0_HOST=judge0-ce.p.rapidapi.com`
  - Self-hosted Judge0 CE: `CODE_EXEC_PROVIDER=judge0`, `JUDGE0_URL=http://localhost:2358`
  - Docker Sandbox: `CODE_EXEC_PROVIDER=docker`

> **Transparency Note:** If an LLM API key or Judge0/Docker sandbox is not configured, CodeMentor AI explicitly reports the missing configuration in `/api/health` and the UI. It never pretends external services are connected or executes arbitrary student code on the host server.

### 4. Generate Knowledge Base (already pre-generated)

```bash
python scripts/build_knowledge_base.py
```

### 5. Run Backend (FastAPI)

```bash
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive API docs: `http://127.0.0.1:8000/docs`  
Health & integration check: `http://127.0.0.1:8000/api/health`

### 6. Run Frontend (Streamlit)

In a second terminal:

```bash
streamlit run frontend/app.py
```

---

## Datasets Note

The local JSON files under `datasets/` provide:
- `mbpp_python_exercises.json`: curated beginner Python exercises inspired by MBPP patterns with stdin/stdout test harnesses.
- `humaneval_python_examples.json`: curated function-level Python evaluation examples inspired by HumanEval patterns.
- `curated_question_bank.json`: multi-language MCQ, predict-output, find-error, and coding questions for Python, Java, C, C++, and JavaScript.

*(For the full official MBPP or HumanEval benchmarks, download `google-research-datasets/mbpp` or `openai/openai_humaneval` from Hugging Face.)*

---

## Running Automated Verification Tests

Runs all 7 evaluation scenarios from Section 9 (memory persistence, logout/login retrieval, adaptive recommendations, evidence-based recovery on 90% score, Python→Java separation, strict cross-student isolation, incorrect code evaluation) plus RAG & safety checks using an isolated temporary DB and ChromaDB directory:

```bash
pytest -v
```
