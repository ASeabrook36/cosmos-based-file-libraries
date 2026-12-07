"""Generate source-preserving pairs for a frozen global or confirmed-file library without reading ground truth."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.scoped.reader import ScopedLibrary

from .engine import EvidenceExpansion
from .pairs import pair


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for a in ("fixture", "questions", "output", "audit"):
        p.add_argument("--" + a, required=True, type=Path)
    p.add_argument("--scope", required=True, choices=("library", "confirmed"))
    p.add_argument("--cache", type=Path)
    args = p.parse_args()
    qs = json.loads(args.questions.read_text())
    assert all(set(q) == {"id", "question"} for q in qs)
    views = {}
    scope = None
    global_index = None
    rows = []
    audits = []
    with DenseEncoder(args.cache) as encoder:
        try:
            if args.scope == "confirmed":
                scope = ScopedLibrary(
                    args.fixture / "corpus",
                    encoder,
                    json.loads((args.fixture / "provenance.json").read_text()).get("files", {}),
                )
            else:
                global_index = Engine(args.fixture / "corpus", encoder)
            for i, q in enumerate(qs):
                if scope:
                    s = scope.resolver.resolve(q["question"])
                    doc, query = s.document, s.query
                    e = scope.get_engine(doc)
                else:
                    doc, query, e = None, q["question"], global_index
                if doc not in views:
                    views[doc] = RawReader(e), EvidenceExpansion(e)
                raw, expansion = views[doc]
                arms = {}
                notes = {}
                for name in ("raw_multiscale", "structure") if i % 2 else ("structure", "raw_multiscale"):
                    before, after, notes[name] = pair(expansion, raw, query, name)
                    for arm, v in ((name, before), (name + "_append", after)):
                        assert doc is None or all(r["document"] == doc for r in v["sources"])
                        arms[arm] = {**v, "resolvedDocument": doc, "searchQuery": query}
                rows.append({**q, "arms": arms})
                audits.append(dict(id=q["id"], file=doc, arms=notes))
            args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
            args.audit.write_text(json.dumps(audits, indent=2) + "\n")
        finally:
            for raw, _ in views.values():
                raw.close()
            if scope:
                scope.close()
            if global_index:
                global_index.close()


if __name__ == "__main__":
    main()
