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

from typing import Any, cast

from jarvis_core.memory.vector import Embedder, StubEmbedder

__all__ = ["Embedder", "SentenceTransformerEmbedder", "StubEmbedder", "make_embedder"]

_DEFAULT_MODEL = "all-MiniLM-L6-v2"
_DEFAULT_DIM = 384  # all-MiniLM-L6-v2 output dimension


class SentenceTransformerEmbedder:
    """Semantic embedder backed by a sentence-transformers model.

    Fully lazy: neither sentence-transformers nor torch is imported at
    instantiation time — only on the first `embed()` call. This keeps CLI
    startup fast even when the knowledge-search tool is registered but not used.
    """

    def __init__(self, model: str = _DEFAULT_MODEL) -> None:
        self._model_name = model
        self._model: Any | None = None

    @property
    def dim(self) -> int:
        return _DEFAULT_DIM

    def _load(self) -> Any:
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise ImportError(
                    "sentence-transformers is not installed. "
                    "Run: uv add sentence-transformers (requires PyTorch)."
                ) from exc
            # Load from the local HF cache without touching the network. A cached
            # model otherwise fires ~30 HEAD/GET requests to huggingface.co to
            # revalidate every file (~5-8s of round-trips), which lands squarely
            # on the first user turn and is the bulk of KI-31's latency. Only fall
            # back to an online (downloading) load when the model isn't cached yet.
            try:
                self._model = SentenceTransformer(self._model_name, local_files_only=True)
            except Exception:
                import logging

                logging.getLogger(__name__).info(
                    "embedder %r not in local cache — downloading once", self._model_name
                )
                self._model = SentenceTransformer(self._model_name)
        return self._model

    def embed(self, text: str) -> list[float]:
        model = self._load()
        vec = model.encode(text, normalize_embeddings=True)
        return cast(list[float], vec.tolist())


def make_embedder(model: str | None = None) -> Embedder:
    """Return the best available embedder for the given model name.

    Uses importlib.util.find_spec to check availability without actually
    importing sentence_transformers (which pulls in torch and costs ~3s).
    Falls back to StubEmbedder if the package is not installed.
    """
    import importlib.util
    import logging

    log = logging.getLogger(__name__)
    if importlib.util.find_spec("sentence_transformers") is not None:
        log.debug("sentence_transformers found — using SentenceTransformerEmbedder")
        return SentenceTransformerEmbedder(model or _DEFAULT_MODEL)
    log.warning(
        "sentence_transformers not installed — falling back to StubEmbedder; "
        "semantic search will not work. Run: uv add sentence-transformers"
    )
    return StubEmbedder()
