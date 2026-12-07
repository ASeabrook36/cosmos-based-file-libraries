"""Local paired retrieval pilot. Only the optional authored-section action varies.

The granular worker publishes the sources. In-memory services and a deterministic
BM25 order stand in for cloud storage and vector ranking. Every search and read
uses IndexClient and the normal REST handlers. A transport can deliver Session's
JSON to a model without accessing the corpus, the fixture or the scoring rubric.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import copy
import hashlib
import json
import math
import re
import threading
from collections import Counter
from pathlib import Path

from fli.chunking import Chunker, default_tokenizer
from fli_demo.agent import build_tools
from fli_demo.client import IndexClient
from fli_demo.client import IndexError_ as IndexAPIError
from fli_demo.navigation_refs import NavigationSession, ReferenceError, target_of
from fli_demo.navigation_view import present
from tests.fakes import api
from tests.test_modular_ingestion import setup, upload
from tests.test_worker_handlers import drain

ACTOR = "pilot-reader"
INSTRUCTIONS = (
    "Answer the question using the library. Each hit includes the neighboring indexed passages. "
    "Search again or read a numbered source range when helpful. Cite the source IDs (filename#number) "
    "for factual claims. Distinguish what the documents support from anything they do not establish."
)


def words(text):
    return re.findall(r"[^\W_]+", text.casefold(), re.UNICODE)


def tool(name, description, properties):
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
        "strict": True,
    }


TOOLS = (
    tool("search", "Search all files for three ranked passages with neighbors.", {"query": {"type": "string"}}),
    tool(
        "read",
        "Read an inclusive range of 1–100 numbered source paragraphs or Markdown blocks in a listed file.",
        {"file": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}},
    ),
    tool(
        "section",
        "Read a hit's own authored section, excluding nested subsections. Copy its readSection reference.",
        {"reference": {"type": "string"}},
    ),
)


class Library:
    def __init__(self, client, services, library_id):
        self.services, self.id = services, library_id
        self.index = IndexClient("http://testserver", "k", http=client)
        self.lock = threading.Lock()
        self.pins, self.atoms, self.numbers = {}, {}, {}
        for doc in services.documents.m.items.values():
            file = doc["fileName"]
            self.pins[file] = {
                "documentId": doc["id"],
                "generation": doc["activeGeneration"],
                "contentRevision": doc["contentRevision"],
            }
            rows = json.loads(services.blobs.blobs[doc["fullText"]["blobPath"]][0])
            self.atoms[file] = [r["location"]["sourceAtomId"] for r in rows]
            self.numbers[file] = {atom: n for n, atom in enumerate(self.atoms[file], 1)}
        self.chunks = sorted(services.chunks.items.values(), key=lambda c: (c["fileName"], c["chunkIndex"]))
        self.counts = [Counter(words(c["text"])) for c in self.chunks]
        self.lengths = [counts.total() for counts in self.counts]
        self.average = sum(self.lengths) / len(self.lengths)
        df = Counter(term for counts in self.counts for term in counts)
        self.idf = {w: math.log1p((len(self.chunks) - n + 0.5) / (n + 0.5)) for w, n in df.items()}
        self.definitions, self.owners = build_tools(self.index, [self.id], ACTOR)

    @classmethod
    async def build(cls, corpus_dir):
        paths = sorted(p for p in Path(corpus_dir).iterdir() if p.suffix.lower() in {".docx", ".md"})
        if not paths:
            raise ValueError("expected DOCX or Markdown originals")
        client, services, lib, worker = setup("custom-granular-v1")
        worker.chunker = Chunker(default_tokenizer())
        for path in paths:
            identifier = upload(client, lib, path.read_bytes(), path.name)
            await drain(services, worker)
            doc = await services.documents.get(lib, identifier)
            if doc["status"] != "ready":
                raise ValueError(f"{path.name} did not publish: {doc.get('statusDetail')}")
        return cls(client, services, lib)

    def pack(self):
        """Capture the active snapshots for identical IDs and reads in other processes."""
        s = self.services
        return {
            "schema": "fli.section-choice-pilot.v1",
            "library": next(iter(s.libraries.m.items.values())),
            "documents": list(s.documents.m.items.values()),
            "chunks": self.chunks,
            "blobs": {
                path: base64.b64encode(s.blobs.blobs[path][0]).decode("ascii")
                for doc in s.documents.m.items.values()
                for key in ("fullText", "imageAssets")
                if doc.get(key)
                for path in [doc[key]["blobPath"]]
            },
        }

    @classmethod
    def restore(cls, pack):
        if pack["schema"] != "fli.section-choice-pilot.v1":
            raise ValueError("invalid pilot pack")
        client, s = api()
        lib = pack["library"]["id"]
        s.libraries.m.items[lib, lib] = pack["library"]
        for d in pack["documents"]:
            s.documents.m.items[lib, d["id"]] = d
        for c in pack["chunks"]:
            s.chunks.items[lib, c["documentId"], c["id"]] = c
        s.blobs.blobs.update(
            {p: (base64.b64decode(data, validate=True), "application/json") for p, data in pack["blobs"].items()}
        )
        return cls(client, s, lib)

    def search(self, query):
        terms = set(words(query))
        scored = []
        for chunk, counts, length in zip(self.chunks, self.counts, self.lengths, strict=True):
            k = 1.2 * (0.25 + 0.75 * length / self.average)
            score = sum(self.idf[t] * counts[t] * 2.2 / (counts[t] + k) for t in sorted(terms & counts.keys()))
            if score:
                scored.append((score, chunk["id"]))
        # Python's stable sort retains source filename/ordinal order on ties.
        with self.lock:
            self.services.reader.order = [identifier for _, identifier in sorted(scored, key=lambda v: -v[0])[:3]]
            return self.index.search(self.id, ACTOR, query, top=3, include_neighbors=True)["evidence"]

    def session(self, question, section_enabled):
        return Session(self, question, section_enabled)


class Session:
    def __init__(self, library, question, section_enabled):
        self.library, self.section_enabled = library, section_enabled
        self.navigation = NavigationSession(ACTOR, [library.id], target_of(library.index), namespace="choice")
        self.navigation.tools(library.definitions, library.owners)
        self.tools = copy.deepcopy(list(TOOLS if section_enabled else TOOLS[:2]))
        self.initial = {
            "instructions": INSTRUCTIONS,
            "question": question,
            "files": {f: len(atoms) for f, atoms in library.atoms.items()},
            **self._search(question),
        }
        self.trace = [{"action": "initial", "response": copy.deepcopy(self.initial)}]

    def _row(self, file, row):
        number = self.library.numbers[file][row["location"]["sourceAtomId"]]
        return {
            "id": f"{file}#{number}",
            "file": file,
            "number": number,
            "heading": row.get("heading"),
            "text": row["text"],
            "citation": row["citation"],
        }

    def _search(self, query):
        evidence = self.library.search(query)
        if self.section_enabled:
            evidence = present(evidence, library_id=self.library.id, register=self.navigation.register, introduced={})
        results = []
        for hit in evidence["results"]:
            file = hit["fileName"]
            row = self._row(file, hit)
            row["evidenceId"] = hit["evidenceId"]
            row["neighbors"] = [self._row(file, n) for n in hit.get("neighbors") or []]
            if action := hit.get("actions", {}).get("readSection"):
                row["readSection"] = action
            results.append(row)
        return {"results": results}

    def _read(self, selection):
        result = self.library.index.read_documents(self.library.id, ACTOR, **selection, maxTokens=200000)["evidence"]
        if not result.get("selectionComplete"):
            return {"disposition": result["disposition"], "complete": False}
        return {
            "complete": True,
            "sources": [self._row(d["fileName"], r) for d in result["documents"] for r in d["sections"]],
        }

    def call(self, name, args):
        try:
            if name == "answer" and isinstance(args.get("answer"), str) and set(args) == {"answer"}:
                result = {"answer": args["answer"]}
            elif (
                name == "search"
                and set(args) == {"query"}
                and isinstance(args["query"], str)
                and 1 <= len(args["query"].strip()) <= 4000
            ):
                result = self._search(args["query"])
            elif name == "section" and self.section_enabled and set(args) == {"reference"}:
                selection = self.navigation.resolve_arguments("read", self.library.id, ACTOR, args)
                result = self._read(selection)
            elif name == "read" and set(args) == {"file", "start", "end"}:
                file, start, end = args["file"], args["start"], args["end"]
                atoms = self.library.atoms.get(file, []) if isinstance(file, str) else []
                if (
                    type(start) is not int
                    or type(end) is not int
                    or not 1 <= start <= end <= len(atoms)
                    or end - start >= 100
                ):
                    raise ValueError("Use an inclusive range of 1–100 source numbers within the listed file.")
                result = self._read(
                    {"mode": "selected", "documents": [{**self.library.pins[file], "nodeIds": atoms[start - 1 : end]}]}
                )
            else:
                raise ValueError("Use an available action and its declared arguments.")
        except (ValueError, ReferenceError, IndexAPIError) as exc:
            result = {"error": str(exc)}
        self.trace.append({"action": name, "arguments": copy.deepcopy(args), "response": copy.deepcopy(result)})
        return result

    def act(self, action):
        return self.call(action.get("action"), {k: v for k, v in action.items() if k != "action"})


def write_new(path, data):
    with Path(path).open("x") as output:
        json.dump(data, output, ensure_ascii=False, separators=(",", ":"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    freeze = sub.add_parser("freeze")
    for name in ("corpus", "questions", "output"):
        freeze.add_argument("--" + name, required=True, type=Path)
    for op in ("start", "act"):
        p = sub.add_parser(op)
        p.add_argument("--pack", required=True, type=Path)
        p.add_argument("--state", required=True, type=Path)
        if op == "start":
            p.add_argument("--case", required=True)
            p.add_argument("--arm", choices=("nearby", "section"), required=True)
        else:
            p.add_argument("--action", type=json.loads, required=True)
    opts = parser.parse_args()
    if opts.operation == "freeze":
        library = asyncio.run(Library.build(opts.corpus))
        pack = library.pack()
        pack["cases"] = {c["id"]: c["question"] for c in json.loads(opts.questions.read_text())}
        pack["sourceSHA256"] = {d["fileName"]: d["sha256"] for d in pack["documents"]}
        write_new(opts.output, pack)
        print(
            json.dumps(
                {"files": len(pack["documents"]), "chunks": len(pack["chunks"]), "questions": len(pack["cases"])}
            )
        )
        return
    raw = opts.pack.read_bytes()
    fingerprint = hashlib.sha256(raw).hexdigest()
    pack = json.loads(raw)
    library = Library.restore(pack)
    if opts.operation == "start":
        session = library.session(pack["cases"][opts.case], opts.arm == "section")
        write_new(opts.state, {"packSHA256": fingerprint, "case": opts.case, "arm": opts.arm, "trace": session.trace})
        delivered = {**session.initial, "tools": session.tools}
    else:
        state = json.loads(opts.state.read_text())
        if fingerprint != state["packSHA256"]:
            raise ValueError("pilot pack differs from saved conversation")
        session = library.session(pack["cases"][state["case"]], state["arm"] == "section")
        for entry in state["trace"][1:]:
            session.call(entry["action"], entry["arguments"])
        if state["trace"] != session.trace:
            raise ValueError("pilot history did not reproduce exactly")
        delivered = session.act(opts.action)
        state["trace"] = session.trace
        tmp = opts.state.with_suffix(opts.state.suffix + ".tmp")
        write_new(tmp, state)
        tmp.replace(opts.state)
    print(json.dumps(delivered, ensure_ascii=False))


if __name__ == "__main__":
    main()
