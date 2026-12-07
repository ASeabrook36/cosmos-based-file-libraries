"""Hold search descriptions and their ranking fixed while changing what each matched description opens."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.scoped.reader import ScopedLibrary


def neighbor_spans(spans, engine):
    if len(spans) < 2:
        return spans
    first = spans[0]
    rest = set(k for group in spans[1:] for k in group) - set(first)
    allowance = sum(tokens(engine.atoms[k].text) + 1 for k in rest)
    doc = engine.atoms[first[0]].doc
    keys = engine.by_doc[doc]
    selected = set()
    for d in range(1, len(keys)):
        for k in (first[0] - d, first[-1] + d):
            if k < keys[0] or k > keys[-1] or k in first:
                continue
            cost = tokens(engine.atoms[k].text) + 1
            if cost <= allowance:
                selected.add(k)
                allowance -= cost
        if allowance < 6 or d >= 64:
            break
    # Each neighboring fragment must pass the same per-pointer size bound as a distant fragment.
    return [first, *[[k] for k in sorted(selected)]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "ingest", "questions", "out"):
        parser.add_argument("--" + n, type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    a = parser.parse_args()
    corpus = a.fixture / "corpus"
    validate(corpus, a.ingest)
    records = json.loads((a.ingest / "records.json").read_bytes())
    sources = json.loads((a.fixture / "provenance.json").read_bytes()).get("files", {})
    with DenseEncoder(a.cache) as enc:
        lib = ScopedLibrary(corpus, enc, sources, records)
        try:
            alternatives = {}
            out = []
            for q in json.loads(a.questions.read_bytes()):
                if set(q) != {"id", "question"}:
                    raise ValueError("Expected neutral id and question")
                scope = lib.resolver.resolve(q["question"])
                b = lib.get_bundle(scope.document)
                if scope.document not in alternatives:
                    original = b.groups
                    alternatives[scope.document] = {
                        "bundle900": original,
                        "firstPointer": [v[:1] for v in original],
                        "pointerNeighbor": [neighbor_spans(v, b.engine) for v in original],
                    }
                variants = alternatives[scope.document]
                views = {}
                try:
                    for arm, spans in variants.items():
                        b.groups = spans
                        views[arm] = b.retrieve(scope.query, "bundle", 900)
                finally:
                    b.groups = variants["bundle900"]
                out.append({**q, "arms": views})
            a.out.write_text(json.dumps(out, indent=2) + "\n")
        finally:
            lib.close()


if __name__ == "__main__":
    main()
