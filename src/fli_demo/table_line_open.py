"""Bind an ordinary original-line reference to its printed table headers after the model answers."""

from __future__ import annotations

import re

from .citation_context import CitationContext
from .source_context import table_cells


class TableLineOpener:
    """An answer-client adapter. Binding requires the exact source packets delivered to this answer."""

    def __init__(self, corpus, library_id):
        if not isinstance(library_id, str) or not library_id.strip():
            raise ValueError("Opening a citation requires its library namespace")
        self.library_id = library_id
        self.context = CitationContext(corpus)
        names = {d for d, _ in self.context.owners}
        if not names:
            raise ValueError("No source documents")
        docs = "|".join(re.escape(n) for n in sorted(names, key=lambda n: (-len(n), n)))
        self.references = re.compile(
            r"(?<![\w./-])(?P<doc>" + docs + r")`?"
            r"(?:\s*:\s*(?:[Ll](?:ines?\s+)?)?|[ ,]+(?:[Ll](?:ines?\s+)?))"
            r"(?P<first>[1-9][0-9]{0,8})(?:\s*[-–—]\s*[Ll]?(?P<last>[1-9][0-9]{0,8}))?"
            r"(?![\w\-–—])"
        )
        provenance = corpus.parent / "provenance"
        self.markdown = {
            doc
            for doc in names
            if not any((provenance / (doc + suffix)).exists() for suffix in (".grid.json", ".json.gz"))
        }

    def _header(self, doc, first, last):
        if doc not in self.markdown or not 1 <= last - first + 1 <= 40:
            return None
        table = self.context.context.tables
        header = table.get((doc, first))
        if header is None or any(table.get((doc, n)) != header for n in range(first, last + 1)):
            return None
        labels = [v.casefold() for v in table_cells(header.text)]
        if not labels or not all(labels) or len(set(labels)) != len(labels):
            return None
        return header

    def bind(self, answer, delivered):
        seen = self.context.visible(delivered)
        links = []
        for ref in self.references.finditer(answer):
            doc = ref["doc"]
            first, last = int(ref["first"]), int(ref["last"] or ref["first"])
            header = self._header(doc, first, last)
            if header is None or header.key not in seen or any((doc, n) not in seen for n in range(first, last + 1)):
                continue
            links.append(
                {
                    "start": ref.start(),
                    "end": ref.end(),
                    "reference": ref[0],
                    "target": {
                        "library": self.library_id,
                        "document": doc,
                        "revision": header.section.document.sha256,
                        "first": first,
                        "last": last,
                        "header": header.number,
                    },
                }
            )
        return {"answer": answer, "links": links}

    def open(self, target):
        if not isinstance(target, dict) or set(target) != {
            "library",
            "document",
            "revision",
            "first",
            "last",
            "header",
        }:
            raise ValueError("Invalid saved table reference")
        doc, first, last = target["document"], target["first"], target["last"]
        if (
            target["library"] != self.library_id
            or not isinstance(doc, str)
            or any(type(target[k]) is not int for k in ("first", "last", "header"))
        ):
            raise ValueError("Invalid saved table reference")
        header = self._header(doc, first, last)
        if header is None or header.number != target["header"] or header.section.document.sha256 != target["revision"]:
            raise ValueError("Table reference does not match this source revision")
        return {
            "row": self.context.owners[doc, first].evidence(first, last),
            "header": header.section.evidence(header.number, header.number),
        }
