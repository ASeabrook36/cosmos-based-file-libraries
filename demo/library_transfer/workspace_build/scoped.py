"""Rebuild identical retrieval indices inside a given folder using original persona document ordinals."""

import copy
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np

from demo.library_transfer.reader.engine import Hybrid

from .index import WIDTHS


def restrict(library, folder, stack):
    """Crop every candidate, document frequency and explicit-link destination to the same given folder."""
    eligible = {i for i, doc in enumerate(library.docs) if Path(doc["title"]).parent.as_posix() == folder}
    if not eligible:
        raise ValueError("Unknown folder in this library")
    view = copy.copy(library)
    view.first = {i: span for i, span in library.first.items() if i in eligible}
    view.spans, view.flat = {}, {}
    for width in WIDTHS:
        selected = [i for i, s in enumerate(library.spans[width]) if s.doc in eligible]
        view.spans[width] = [library.spans[width][i] for i in selected]
        flat = object.__new__(Hybrid)
        flat.vectors = library.flat[width].vectors[selected]
        flat.db = stack.enter_context(closing(sqlite3.connect(":memory:")))
        flat.db.execute("CREATE VIRTUAL TABLE item USING fts5(body,tokenize='porter unicode61')")

        def originals(spans):
            for s in spans:
                doc = library.docs[s.doc]
                yield (doc["title"] + "\n" + doc["text"][s.start : s.end],)

        flat.db.executemany("INSERT INTO item VALUES (?)", originals(view.spans[width]))
        view.flat[width] = flat
    indices = [i for i, (d, _) in enumerate(library.regions) if int(d) in eligible]
    view.regions = np.asarray(library.regions[indices])
    view.fields = stack.enter_context(closing(sqlite3.connect(":memory:")))
    view.fields.execute("CREATE VIRTUAL TABLE item USING fts5(title,headers,body,tokenize='porter unicode61')")
    fields = (
        library.fields.execute("SELECT title,headers,body FROM item WHERE rowid=?", (i + 1,)).fetchone()
        for i in indices
    )
    view.fields.executemany("INSERT INTO item VALUES (?,?,?)", fields)
    return view
