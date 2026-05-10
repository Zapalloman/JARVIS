"""Pluggable embedder implementations for knowledge/ingest store.

`SentenceTransformerEmbedder` requires `sentence-transformers` + `torch` at
runtime (installed as optional dependencies). If torch is unavailable it raises
`ImportError` at instantiation so the caller can fall back to `StubEmbedder`.

Usage:
    try:
        emb = SentenceTransformerEmbedder()
    except ImportError:
        emb = StubEmbedder()
"""

from __future__ import annotations

from typing import Any

from jarvis_core.memory.vector import Embedder, StubEmbedder

__all__ = ["Embedder", "SentenceTransformerEmbedder", "StubEmbedder", "make_embedder"]

_DEFAULT_MODEL = "all-MiniLM-L6-v2"
_DEFAULT_DIM = 384  # all-MiniLM-L6-v2 output dimension


class SentenceTransformerEmbedder:
    """Semantic embedder backed by a sentence-transformers model.

    Lazy-loads model on first call so startup is not blocked by model
    download/load when the tool is merely registered but not yet used.
    """

    def __init__(self, model: str = _DEFAULT_MODEL) -> None:
        try:
            import sentence_transformers as _st  # noqa: F401
        except ImportError as exc:
            raise ImportError(
                "sentence-transformers is not installed or torch is missing. "
                "Run: pip install 'sentence-transformers>=3.0' (requires PyTorch). "
                "See docs/smoke-test-diary.md ST-13 for Hub PC setup."
            ) from exc
        self._model_name = model
        self._model: Any | None = None

    @property
    def dim(self) -> int:
        return _DEFAULT_DIM

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self._model_name)
        return self._model

    def embed(self, text: str) -> list[float]:
        model = self._load()
        vec = model.encode(text, normalize_embeddings=True)
        return vec.tolist()


def make_embedder(model: str | None = None) -> Embedder:
    """Return the best available embedder for the given model name.

    Falls back to StubEmbedder if sentence-transformers / torch is missing,
    logging a warning so the operator knows semantic search is degraded.
    """
    import logging

    log = logging.getLogger(__name__)
    try:
        emb: Embedder = SentenceTransformerEmbedder(model or _DEFAULT_MODEL)
        log.debug("SentenceTransformerEmbedder loaded (model=%s)", model or _DEFAULT_MODEL)
        return emb
    except ImportError as exc:
        log.warning(
            "Falling back to StubEmbedder — semantic search will NOT work: %s", exc
        )
        return StubEmbedder()  # dim=32 — real search requires sentence-transformers
