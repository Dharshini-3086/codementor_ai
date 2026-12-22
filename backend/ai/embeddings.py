"""Embedding provider abstraction for ChromaDB.

Prefers SentenceTransformers (all-MiniLM-L6-v2) when installed, otherwise falls back
cleanly to ChromaDB's built-in ONNXMiniLM_L6_V2 (exact same model weights via onnxruntime),
or a deterministic hashing fallback only if offline model download is unavailable.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import List

from backend.config import settings


class HashFallbackEmbedding:
    """Lightweight deterministic local vector fallback when model weights cannot be downloaded.

    Implements ChromaDB 1.5+ EmbeddingFunction protocol.
    """

    name_label = "local-hash-384 (offline fallback)"

    def __init__(self, dim: int = 384):
        self.dim = dim

    @staticmethod
    def name() -> str:
        return "local_hash_384"

    def is_legacy(self) -> bool:
        return False

    def get_config(self) -> dict:
        return {"dim": self.dim}

    @staticmethod
    def build_from_config(config: dict) -> "HashFallbackEmbedding":
        return HashFallbackEmbedding(dim=int(config.get("dim", 384)))

    def default_space(self) -> str:
        return "cosine"

    def supported_spaces(self) -> List[str]:
        return ["cosine", "l2", "ip"]

    def _embed_one(self, text: str) -> List[float]:
        vec = [0.0] * self.dim
        tokens = re.findall(r"[a-z0-9_+#]+", (text or "").lower())
        if not tokens:
            return vec
        for tok in tokens:
            h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if ((h >> 1) & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def __call__(self, input: List[str]) -> List[List[float]]:  # noqa: A002
        return [self._embed_one(t) for t in input]

    def embed_query(self, input: List[str]) -> List[List[float]]:  # noqa: A002
        return self.__call__(input)

    def embed_documents(self, input: List[str]) -> List[List[float]]:  # noqa: A002
        return self.__call__(input)


class SentenceTransformerEmbedding:
    """ChromaDB 1.5+ compatible wrapper around sentence-transformers."""

    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.model = SentenceTransformer(model_name)
        self.name_label = f"sentence-transformers/{model_name}"

    @staticmethod
    def name() -> str:
        return "sentence_transformers_wrapper"

    def is_legacy(self) -> bool:
        return False

    def get_config(self) -> dict:
        return {"model_name": self.model_name}

    @staticmethod
    def build_from_config(config: dict) -> "SentenceTransformerEmbedding":
        return SentenceTransformerEmbedding(model_name=config.get("model_name", "all-MiniLM-L6-v2"))

    def default_space(self) -> str:
        return "cosine"

    def supported_spaces(self) -> List[str]:
        return ["cosine", "l2", "ip"]

    def __call__(self, input: List[str]) -> List[List[float]]:  # noqa: A002
        vecs = self.model.encode(input, normalize_embeddings=True)
        return [v.tolist() for v in vecs]

    def embed_query(self, input: List[str]) -> List[List[float]]:  # noqa: A002
        return self.__call__(input)

    def embed_documents(self, input: List[str]) -> List[List[float]]:  # noqa: A002
        return self.__call__(input)


_cached_fn = None
_cached_label = "uninitialized"


def get_embedding_function():
    """Return a cached ChromaDB-compatible embedding function and cache its label."""
    global _cached_fn, _cached_label
    if _cached_fn is not None:
        return _cached_fn

    pref = settings.embedding_provider
    model_name = settings.embedding_model

    if pref in ("auto", "sentence-transformers"):
        try:
            fn = SentenceTransformerEmbedding(model_name)
            _cached_fn = fn
            _cached_label = fn.name_label
            return fn
        except Exception:
            if pref == "sentence-transformers":
                pass  # fall through to ONNX/hash

    if pref in ("auto", "onnx"):
        try:
            from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

            fn = ONNXMiniLM_L6_V2()
            # Probe once to verify weights are available/downloadable
            fn(["test"])
            _cached_fn = fn
            _cached_label = "chromadb-onnx/all-MiniLM-L6-v2"
            return fn
        except Exception:
            pass

    fn = HashFallbackEmbedding(dim=384)
    _cached_fn = fn
    _cached_label = fn.name_label
    return fn


def get_embedding_label() -> str:
    if _cached_fn is None:
        return f"pending ({settings.embedding_provider})"
    return _cached_label
