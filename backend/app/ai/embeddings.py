"""Provider-independent text-embedding interface (F3).

Application code depends on ``EmbeddingProvider`` only. The local implementation runs the pinned
BAAI/bge-small-en-v1.5 revision on CPU through Sentence Transformers with
``local_files_only=True`` and ``trust_remote_code=False``; the Hugging Face hub is forced offline,
so no project text ever leaves the machine and no code is downloaded or executed from a model
repository.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings


class EmbeddingUnavailable(RuntimeError):
    """The embedding model cannot be used (missing files, checksum mismatch, load failure)."""


@dataclass(frozen=True)
class EmbeddingSpec:
    provider: str
    model_repo: str
    revision: str
    dimensions: int
    normalize: bool
    pooling: str
    max_seq_length: int
    query_instruction: str
    weights_sha256: str

    @property
    def config_key(self) -> str:
        qi = hashlib.sha256(self.query_instruction.encode()).hexdigest()[:8]
        return (
            f"{self.provider}:{self.model_repo}@{self.revision[:12]}:{self.pooling}:"
            f"{'norm' if self.normalize else 'raw'}:{self.max_seq_length}:qi-{qi}"
        )


class EmbeddingProvider(ABC):
    spec: EmbeddingSpec

    @abstractmethod
    def count_tokens(self, text: str) -> int:
        """Tokens the model will see (including special tokens)."""

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed passages. Raises ValueError if any input exceeds the model limit (never truncates)."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]: ...


def verify_model_dir(model_dir: Path) -> dict:
    """Check every model file against MANIFEST.json (SHA-256 recorded at download)."""
    manifest_path = model_dir / "MANIFEST.json"
    if not manifest_path.is_file():
        raise EmbeddingUnavailable("model manifest missing")
    manifest = json.loads(manifest_path.read_text())
    for rel, meta in manifest["files"].items():
        p = model_dir / rel
        if not p.is_file():
            raise EmbeddingUnavailable(f"model file missing: {rel}")
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != meta["sha256"]:
            raise EmbeddingUnavailable(f"model file checksum mismatch: {rel}")
    return manifest


class LocalSentenceTransformer(EmbeddingProvider):
    def __init__(self, s: Settings):
        self.s = s
        self._model = None
        self._tok = None
        self._lock = threading.Lock()
        model_dir = Path(s.embedding_model_dir)
        if not model_dir.is_dir():
            raise EmbeddingUnavailable("model directory not found")
        manifest = verify_model_dir(model_dir)
        if manifest.get("revision") != s.embedding_model_revision or manifest.get("repo") != s.embedding_model_repo:
            raise EmbeddingUnavailable("model revision does not match the pinned configuration")
        self.model_dir = model_dir
        self.spec = EmbeddingSpec(
            provider="sentence-transformers-local",
            model_repo=s.embedding_model_repo,
            revision=s.embedding_model_revision,
            dimensions=s.embedding_dimensions,
            normalize=True,
            pooling="cls",
            max_seq_length=s.embedding_max_tokens,
            query_instruction=s.embedding_query_instruction,
            weights_sha256=manifest["files"]["model.safetensors"]["sha256"],
        )

    def _tokenizer(self):
        if self._tok is None:
            from tokenizers import Tokenizer

            self._tok = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
            self._tok.no_truncation()
        return self._tok

    def count_tokens(self, text: str) -> int:
        return len(self._tokenizer().encode(text).ids)

    def _load(self):
        with self._lock:
            if self._model is None:
                os.environ["HF_HUB_OFFLINE"] = "1"
                os.environ["TRANSFORMERS_OFFLINE"] = "1"
                os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
                try:
                    import torch
                    from sentence_transformers import SentenceTransformer

                    torch.set_num_threads(max(1, self.s.embedding_threads))
                    m = SentenceTransformer(
                        str(self.model_dir), device="cpu", trust_remote_code=False, local_files_only=True
                    )
                except Exception as exc:  # noqa: BLE001
                    raise EmbeddingUnavailable(f"model load failed: {type(exc).__name__}") from exc
                dim = (
                    m.get_embedding_dimension()
                    if hasattr(m, "get_embedding_dimension")
                    else m.get_sentence_embedding_dimension()
                )
                if dim != self.spec.dimensions or m.max_seq_length != self.spec.max_seq_length:
                    raise EmbeddingUnavailable("model dimensions/sequence length differ from configuration")
                self._model = m
        return self._model

    def _check(self, texts: list[str]) -> None:
        for t in texts:
            if self.count_tokens(t) > self.spec.max_seq_length:
                raise ValueError("input exceeds the embedding model's token limit (refusing to truncate)")

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self._check(texts)
        m = self._load()
        vecs = m.encode(texts, batch_size=self.s.embedding_batch_size, normalize_embeddings=True, convert_to_numpy=True)
        return [v.tolist() for v in vecs]

    def embed_query(self, text: str) -> list[float]:
        q = self.spec.query_instruction + text
        self._check([q])
        m = self._load()
        return m.encode([q], normalize_embeddings=True, convert_to_numpy=True)[0].tolist()


class HashingEmbedder(EmbeddingProvider):
    """Deterministic stand-in for unit tests ONLY (bag of hashed tokens, L2-normalised)."""

    def __init__(self, dimensions: int = 384, max_tokens: int = 512):
        self.spec = EmbeddingSpec(
            "test-hashing", "test/hashing", "0" * 40, dimensions, True, "none", max_tokens, "", "0" * 64
        )

    def count_tokens(self, text: str) -> int:
        return len(text.split()) + 2

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.spec.dimensions
        for tok in text.lower().split():
            v[int(hashlib.sha256(tok.encode()).hexdigest(), 16) % self.spec.dimensions] += 1.0
        n = sum(x * x for x in v) ** 0.5 or 1.0
        return [x / n for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        for t in texts:
            if self.count_tokens(t) > self.spec.max_seq_length:
                raise ValueError("input exceeds the embedding model's token limit (refusing to truncate)")
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


_provider_lock = threading.Lock()
_provider: EmbeddingProvider | None = None


def get_embedding_provider(s: Settings) -> EmbeddingProvider:
    """Process-wide provider (lazy; the model itself loads on first embed)."""
    global _provider
    if not s.embedding_enabled:
        raise EmbeddingUnavailable("embeddings disabled by configuration")
    with _provider_lock:
        if _provider is None or getattr(_provider, "s", None) is not s:
            _provider = LocalSentenceTransformer(s)
        return _provider
