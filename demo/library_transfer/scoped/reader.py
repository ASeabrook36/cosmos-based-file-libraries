"""Use only titles confirmed in the ingested source. Unresolved queries stay library-wide."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from demo.library_transfer.catalogue.bundles import BundleReader
from demo.library_transfer.reader import Engine

EXPLICIT = re.compile(r"^\s*source\s*:\s*", re.I)
QUOTED = re.compile(r"""^\s*(?:in|according to)\s+["“](.+?)["”]\s*[,.:]\s*(\S.+)$""", re.I | re.S)


def normalize(title):
    return " ".join(unicodedata.normalize("NFC", title).casefold().split())


@dataclass(frozen=True)
class Resolution:
    query: str
    document: str | None
    reason: str


class Resolver:
    def __init__(self, ingested, file_metadata):
        self.by_title = defaultdict(list)
        for file, title in ingested.items():
            self.by_title[normalize(title)].append(file)
        self.confirmed = {
            key
            for key, matches in self.by_title.items()
            if len(matches) == 1
            and key
            and matches[0] in file_metadata
            and normalize(file_metadata[matches[0]]["title"]) == key
        }

    def resolve(self, query):
        if m := QUOTED.match(query):
            title = normalize(m[1])
            candidates = [(title, m[2].strip())] if title in self.by_title else []
        elif prefix := EXPLICIT.match(query):
            rest = query[prefix.end() :]
            # Use the longest known exact title ending at a real delimiter, including internal title punctuation.
            candidates = [
                (normalize(rest[: m.start()]), rest[m.end() :].strip())
                for m in re.finditer(r"\.\s+", rest)
                if normalize(rest[: m.start()]) in self.by_title and rest[m.end() :].strip()
            ]
        else:
            return Resolution(query, None, "no explicit title")
        if not candidates:
            return Resolution(query, None, "no matching title")
        title, body = max(candidates, key=lambda pair: len(pair[0]))
        if title not in self.confirmed:
            return Resolution(query, None, "ambiguous or unconfirmed title")
        return Resolution(body, self.by_title[title][0], "verified title")


class DocumentEngine(Engine):
    """Build exact within-document hybrid indexes while retaining original library-relative coordinates."""

    def __init__(self, corpus, encoder, document, extra_records=()):
        self.only_document = document
        super().__init__(corpus, encoder, extra_records=extra_records)

    def _ingest(self, file):
        if file.relative_to(self.corpus).as_posix() == self.only_document:
            super()._ingest(file)


class ScopedLibrary:
    def __init__(self, root, encoder, titles, catalog=()):
        self.root = root
        self.encoder = encoder
        self.catalog = list(catalog)
        self.global_index = Engine(root, encoder, extra_records=self.catalog)
        self.resolver = Resolver(self.global_index.titles, titles)
        self.engines = {None: self.global_index}
        self.bundles = {}

    def get_engine(self, document):
        if document not in self.engines:
            extra = [r for r in self.catalog if r["document"] == document]
            self.engines[document] = DocumentEngine(self.root, self.encoder, document, extra)
        return self.engines[document]

    def get_bundle(self, document):
        if document not in self.bundles:
            rows = [r for r in self.catalog if document is None or r["document"] == document]
            if not rows:
                raise ValueError("No source bundles available for this document")
            self.bundles[document] = BundleReader(self.get_engine(document), rows)
        return self.bundles[document]

    def packet(self, query, arm, budget=900):
        scope = self.resolver.resolve(query)
        if arm == "bundle":
            result = self.get_bundle(scope.document).retrieve(scope.query, arm, budget)
        else:
            result = self.get_engine(scope.document).packet(scope.query, arm, budget)
        return {**result, "resolvedDocument": scope.document, "resolution": scope.reason, "searchQuery": scope.query}

    def close(self):
        for bundle in self.bundles.values():
            bundle.index.db.close()
        for engine in self.engines.values():
            engine.close()
