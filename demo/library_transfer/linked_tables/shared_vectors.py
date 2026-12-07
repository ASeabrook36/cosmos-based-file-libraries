"""Share identical vectors between passage and structural indexes without changing either lexical ranking."""

from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

import numpy as np

from .serving import Search


class VectorRows:
    def __init__(self, pool, indices):
        self.pool = pool
        self.indices = np.asarray(indices, dtype=np.int32)

    def __len__(self):
        return len(self.indices)

    @property
    def nbytes(self):
        # The underlying float array belongs to the pool. These are the bytes owned by this index.
        return self.indices.nbytes

    def __matmul__(self, query):
        return self.pool.cosines(query)[self.indices]


class VectorPool:
    def __init__(self, lib, encoder, scope=None):
        unique = {}
        for units in (lib.flat, lib.parts):
            for part in units:
                if scope is None or part[0].document in scope:
                    text = lib.index_text(part)
                    unique.setdefault(text, len(unique))
        self.positions = unique
        self.vectors = encoder.encode(list(unique))
        self.current = ContextVar("vector_scores", default=None)

    def encode(self, texts):
        return VectorRows(self, [self.positions[s] for s in texts])

    @contextmanager
    def request(self):
        token = self.current.set({})
        try:
            yield
        finally:
            self.current.reset(token)

    def cosines(self, query):
        cache = self.current.get()
        if cache is None:
            return self.vectors @ query
        if "query" not in cache or cache["query"] is not query:
            cache["query"] = query
            cache["scores"] = self.vectors @ query
        return cache["scores"]


class SharedSearch(Search):
    def __init__(self, lib, encoder, scope=None):
        started = perf_counter()
        pool = VectorPool(lib, encoder, scope)
        pool_seconds = perf_counter() - started
        super().__init__(lib, pool, scope=scope)
        self.pool = pool
        self.encoder = encoder
        self.build["sharedVectors"] = dict(
            seconds=pool_seconds, records=len(pool.vectors), vectorBytes=pool.vectors.nbytes
        )
        # The serving indexes only need integer mappings after ingestion.
        pool.positions.clear()

    def retrieve(self, query, method, cap=900, vector=None):
        with self.pool.request():
            return super().retrieve(query, method, cap, vector)
