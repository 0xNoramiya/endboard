"""Text embeddings.

Mock mode: deterministic dummy embedding from a hash of the text.
Live mode: Vertex AI text-embedding-004 (string from apps.api.config).
"""

from __future__ import annotations

import hashlib
import os
import struct


def embed_text(text: str, dims: int = 768) -> list[float]:
    mode = os.getenv("ENDBOARD_MODE", "mock")
    if mode == "mock":
        return _deterministic_dummy(text, dims)
    # TODO: wire google-cloud-aiplatform TextEmbeddingModel against
    # settings.embedding_model (apps.api.config). Returning the dummy for
    # now keeps the rest of the system functional offline.
    return _deterministic_dummy(text, dims)


def _deterministic_dummy(text: str, dims: int) -> list[float]:
    """Deterministic pseudo-embedding so vector-search behaviour is stable
    in tests and the demo. Not semantically meaningful."""
    h = hashlib.sha256(text.encode("utf-8")).digest()
    # Stretch the 32-byte hash to dims floats in [-1, 1].
    out: list[float] = []
    while len(out) < dims:
        h = hashlib.sha256(h).digest()
        for i in range(0, len(h), 4):
            chunk = h[i : i + 4]
            if len(chunk) < 4:
                break
            (val,) = struct.unpack("<i", chunk)
            out.append(val / 2**31)
            if len(out) == dims:
                break
    return out
