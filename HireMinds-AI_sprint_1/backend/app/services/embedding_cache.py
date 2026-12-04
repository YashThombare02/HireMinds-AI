"""
Bounded in-memory cache of MiniLM sentence embeddings.

Why: the semantic matcher used to re-encode the same job description and resume
for every pair. Ranking 200 applicants for one job encoded that job 200 times.
Embeddings are keyed by a hash of the text, so identical text is encoded once
per process and an edited resume naturally gets a fresh entry.
"""
from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from typing import Callable, List, Optional, Sequence

import numpy as np

DEFAULT_MAX_ENTRIES = 4096


class EmbeddingCache:
    def __init__(self, max_entries: int = DEFAULT_MAX_ENTRIES):
        self.max_entries = max_entries
        self._data: "OrderedDict[str, np.ndarray]" = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()

    def __len__(self) -> int:
        return len(self._data)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self.hits = self.misses = 0

    def embed(self, texts: Sequence[str], encode: Callable[[List[str]], np.ndarray]) -> np.ndarray:
        """
        Unit-length vectors for ``texts`` in order. ``encode`` is called once, with
        only the texts that are not cached yet.
        """
        keys = [self._key(t) for t in texts]
        if not keys:
            return np.zeros((0, 0), dtype=np.float32)
        resolved: dict = {}
        missing: List[int] = []
        with self._lock:
            for i, key in enumerate(keys):
                if key in self._data:
                    self._data.move_to_end(key)
                    self.hits += 1
                    resolved[i] = self._data[key]
                else:
                    missing.append(i)
        if missing:
            fresh = np.asarray(encode([texts[i] for i in missing]), dtype=np.float32)
            with self._lock:
                for row, i in enumerate(missing):
                    self.misses += 1
                    resolved[i] = fresh[row]
                    self._data[keys[i]] = fresh[row]
                    self._data.move_to_end(keys[i])
                while len(self._data) > self.max_entries:
                    self._data.popitem(last=False)
        return np.vstack([resolved[i] for i in range(len(keys))])


# One cache per process, shared by the semantic matcher and the requirement matcher.
shared_cache = EmbeddingCache()


def loaded_encoder() -> Optional[Callable[[Sequence[str]], np.ndarray]]:
    """
    An encoder backed by the shared cache, but only when the MiniLM model is already
    loaded in this process. Callers that merely *prefer* embeddings use this so they
    never trigger a model download or a multi-second load on their own.
    """
    from app.services import semantic_matcher

    model = semantic_matcher._model
    if model is None:
        return None
    return lambda texts: shared_cache.embed(
        list(texts),
        lambda missing: model.encode(
            missing, convert_to_numpy=True, show_progress_bar=False, normalize_embeddings=True
        ),
    )
