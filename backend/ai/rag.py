"""ChromaDB-backed RAG pipeline for programming knowledge base documents.

Implements:
1. Document loading (Markdown files organized by language/topic)
2. Text extraction & section-aware chunking
3. Embedding generation
4. Vector storage in ChromaDB
5. Filtered retrieval by language_slug and optional topic_slug
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Optional

from backend.ai.embeddings import get_embedding_function, get_embedding_label
from backend.config import settings

KB_COLLECTION = "programming_knowledge_base"
MEMORY_COLLECTION = "student_long_term_memories"


def chunk_markdown(text: str, chunk_size: int = 750, overlap: int = 120) -> list[str]:
    """Split markdown into overlapping chunks while respecting heading boundaries."""
    sections = re.split(r"\n(?=#{1,3}\s)", text.strip())
    chunks: list[str] = []
    buffer = ""
    for sec in sections:
        sec = sec.strip()
        if not sec:
            continue
        if len(buffer) + len(sec) + 2 <= chunk_size:
            buffer = f"{buffer}\n\n{sec}".strip() if buffer else sec
        else:
            if buffer:
                chunks.append(buffer)
            if len(sec) <= chunk_size:
                buffer = sec
            else:
                # Sliding window over very long sections
                start = 0
                while start < len(sec):
                    end = min(start + chunk_size, len(sec))
                    chunks.append(sec[start:end].strip())
                    if end == len(sec):
                        break
                    start = max(0, end - overlap)
                buffer = ""
    if buffer:
        chunks.append(buffer)
    return chunks


class ChromaManager:
    """Singleton wrapper managing persistent ChromaDB client and collections."""

    def __init__(self, persist_dir: Optional[Path] = None):
        self.persist_dir = Path(persist_dir or settings.chroma_persist_dir)
        self.client = None
        self._kb = None
        self._memories = None
        self._error: Optional[str] = None

    def _ensure_client(self):
        if self.client is not None:
            return
        try:
            import chromadb

            self.persist_dir.mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(path=str(self.persist_dir))
            emb_fn = get_embedding_function()
            self._kb = self.client.get_or_create_collection(
                name=KB_COLLECTION,
                embedding_function=emb_fn,
                metadata={"hnsw:space": "cosine"},
            )
            self._memories = self.client.get_or_create_collection(
                name=MEMORY_COLLECTION,
                embedding_function=emb_fn,
                metadata={"hnsw:space": "cosine"},
            )
            self._error = None
        except Exception as exc:
            self._error = str(exc)
            raise

    def reset_path(self, new_dir: Path) -> None:
        """Reset client to a new directory (used by tests)."""
        self.persist_dir = Path(new_dir)
        self.client = None
        self._kb = None
        self._memories = None
        self._error = None

    @property
    def kb_collection(self):
        self._ensure_client()
        return self._kb

    @property
    def memory_collection(self):
        self._ensure_client()
        return self._memories

    def status(self) -> dict[str, Any]:
        try:
            self._ensure_client()
            return {
                "connected": True,
                "persist_dir": str(self.persist_dir),
                "kb_chunks": self._kb.count(),
                "memory_vectors": self._memories.count(),
                "embedding_model": get_embedding_label(),
                "error": None,
            }
        except Exception as exc:
            return {
                "connected": False,
                "persist_dir": str(self.persist_dir),
                "kb_chunks": 0,
                "memory_vectors": 0,
                "embedding_model": get_embedding_label(),
                "error": str(exc),
            }


chroma_manager = ChromaManager()


def index_knowledge_base(kb_dir: Optional[Path] = None, force: bool = False) -> dict[str, Any]:
    """Load, chunk, embed, and store all knowledge base Markdown documents into ChromaDB."""
    root = Path(kb_dir or settings.knowledge_base_dir)
    if not root.exists():
        return {"indexed_files": 0, "indexed_chunks": 0, "skipped": True}

    col = chroma_manager.kb_collection
    existing_count = col.count()
    if existing_count > 0 and not force:
        return {"indexed_files": 0, "indexed_chunks": existing_count, "skipped": True}

    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict[str, Any]] = []
    file_count = 0

    for md_path in sorted(root.rglob("*.md")):
        rel = md_path.relative_to(root)
        if len(rel.parts) < 2:
            continue
        lang_slug = rel.parts[0].lower()
        topic_slug = md_path.stem.lower()
        text = md_path.read_text(encoding="utf-8", errors="replace").strip()
        if not text:
            continue

        title_match = re.search(r"^#\s+(.+)$", text, flags=re.MULTILINE)
        doc_title = title_match.group(1).strip() if title_match else f"{lang_slug}: {topic_slug}"
        chunks = chunk_markdown(text)
        file_count += 1

        for idx, chunk in enumerate(chunks):
            cid = hashlib.md5(f"{lang_slug}:{topic_slug}:{idx}".encode("utf-8")).hexdigest()
            ids.append(cid)
            documents.append(chunk)
            metadatas.append(
                {
                    "language_slug": lang_slug,
                    "topic_slug": topic_slug,
                    "title": doc_title,
                    "chunk_index": idx,
                    "source_file": str(rel).replace("\\", "/"),
                }
            )

    if ids:
        # Upsert in batches to stay well within SQLite/Chroma batch limits
        batch_size = 64
        for start in range(0, len(ids), batch_size):
            end = start + batch_size
            col.upsert(ids=ids[start:end], documents=documents[start:end], metadatas=metadatas[start:end])

    return {"indexed_files": file_count, "indexed_chunks": len(ids), "skipped": False}


def retrieve_learning_material(
    query: str,
    language_slug: str,
    topic_slug: Optional[str] = None,
    n_results: int = 4,
) -> list[dict[str, Any]]:
    """Retrieve topic- and language-filtered chunks from ChromaDB."""
    try:
        col = chroma_manager.kb_collection
        if col.count() == 0:
            index_knowledge_base()
        if col.count() == 0:
            return []

        lang = language_slug.lower().strip()
        if topic_slug:
            where_filter: dict[str, Any] = {
                "$and": [
                    {"language_slug": {"$eq": lang}},
                    {"topic_slug": {"$eq": topic_slug.lower().strip()}},
                ]
            }
        else:
            where_filter = {"language_slug": {"$eq": lang}}

        res = col.query(query_texts=[query], n_results=n_results, where=where_filter)
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        results = []
        for doc, meta, dist in zip(docs, metas, dists):
            results.append(
                {
                    "title": meta.get("title", ""),
                    "language_slug": meta.get("language_slug", lang),
                    "topic_slug": meta.get("topic_slug", ""),
                    "source_file": meta.get("source_file", ""),
                    "score": round(max(0.0, 1.0 - float(dist)), 3),
                    "content": doc,
                }
            )

        # If exact topic returned fewer results than requested, widen within SAME language only
        if topic_slug and len(results) < 2:
            res2 = col.query(query_texts=[query], n_results=n_results, where={"language_slug": {"$eq": lang}})
            seen = {(r["source_file"], r["content"][:60]) for r in results}
            for doc, meta, dist in zip(
                (res2.get("documents") or [[]])[0],
                (res2.get("metadatas") or [[]])[0],
                (res2.get("distances") or [[]])[0],
            ):
                key = (meta.get("source_file", ""), doc[:60])
                if key not in seen:
                    seen.add(key)
                    results.append(
                        {
                            "title": meta.get("title", ""),
                            "language_slug": meta.get("language_slug", lang),
                            "topic_slug": meta.get("topic_slug", ""),
                            "source_file": meta.get("source_file", ""),
                            "score": round(max(0.0, 1.0 - float(dist)), 3),
                            "content": doc,
                        }
                    )
                    if len(results) >= n_results:
                        break
        return results
    except Exception:
        return []
