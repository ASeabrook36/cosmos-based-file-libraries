"""Run identical native tools for passage and structure retrieval with true within-file ranking."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import interactive
import interactive_tools
import study

from demo.library_transfer import reader
from demo.library_transfer.scoped.reader import ScopedLibrary

HERE = Path(__file__).resolve().parent
ARMS = {"flat", "nearby", "structure"}
BASE_BROKER = interactive_tools.broker


class SourceScope:
    def __init__(self, corpus, encoder, extra_records=()):
        if extra_records:
            raise ValueError("This replication uses deterministic retrieval only")
        files = json.loads((Path(corpus).parent / "provenance.json").read_bytes())["files"]
        self.library = ScopedLibrary(corpus, encoder, files)
        global_index = self.library.global_index
        self.by_doc, self.lines, self.atoms = global_index.by_doc, global_index.lines, global_index.atoms
        self._pack = global_index._pack
        for doc in sorted(self.by_doc):
            self.library.get_engine(doc)

    def packet(self, question, arm, budget=900, document=None):
        if arm not in ARMS or not isinstance(question, str) or not question.strip():
            raise ValueError("Invalid arm or search")
        resolved = self.library.resolver.resolve(question)
        if document is not None:
            if document not in self.by_doc:
                raise ValueError("Unknown source document")
            query = resolved.query if resolved.document == document else question
            scope = document
            why = "explicit source filename"
        else:
            query, scope, why = resolved.query, resolved.document, resolved.reason
        view = self.library.get_engine(scope).packet(query, arm, budget)
        return {**view, "resolvedDocument": scope, "resolution": why, "searchQuery": query}

    def close(self):
        self.library.close()


def broker(args):
    with patch.object(reader, "Engine", SourceScope):
        BASE_BROKER(args)


def freeze(args, out):
    assert set(args.arms) == ARMS and not args.first_per_family and args.extra is None
    prior = study.root_for(args.openings)
    design, packets = study.verify_seal(prior)
    assert ARMS <= set(design["arms"]) and design["cap"] == 900
    corpus = study.ROOT / design["fixture"] / "corpus"
    selected = sorted(packets.values(), key=lambda x: (x["genre"], x["id"]))
    extras = [
        Path(__file__),
        Path(interactive.__file__),
        Path(interactive_tools.__file__),
        HERE / "scoped-protocol.md",
        HERE / "interactive-protocol.md",
        study.TRIAL / "scoped/reader.py",
        study.ROOT / "src/fli_demo/section_mcp.py",
        corpus.parent / "provenance.json",
        prior / "freeze.json",
        prior / "packets.json",
    ]
    files = {**design["files"], **{str(p.relative_to(study.ROOT)): study.filehash(p) for p in extras}}
    resolved = {}
    with reader.DenseEncoder() as encoder:
        engine = SourceScope(corpus, encoder)
        try:
            for q in selected:
                for arm in args.arms:
                    view = engine.packet(q["question"], arm, 900)
                    assert view["text"] == q[arm]["text"] and view["sources"] == q[arm]["sources"], (q["id"], arm)
                    if q["id"] in resolved:
                        assert resolved[q["id"]] == view["resolvedDocument"]
                    resolved[q["id"]] = view["resolvedDocument"]
        finally:
            engine.close()
    study.write_once(
        out / "design.json",
        {
            **design,
            "stage": args.stage,
            "arms": args.arms,
            "schedule": study.balanced(selected, args.arms),
            "files": files,
            "reusedStage": None,
            "openingStage": args.openings,
            "maxOptionalCalls": 2,
            "instructions": interactive.INSTRUCTIONS,
            "extraRecords": None,
            "sample": "all",
            "sourceWindowCap": 900,
            "queryRouting": "verified title or supplied filename selects local ranks, otherwise search globally",
            "initialResolvedDocuments": resolved,
            "initialPacketReproduction": "all arm/question exact text and source slices matched",
        },
    )
    study.write_once(out / "packets.json", selected)
    study.write_once(
        out / "freeze.json",
        dict(designSHA256=study.filehash(out / "design.json"), packetsSHA256=study.filehash(out / "packets.json")),
    )
    print("Frozen named-file interactive", len(selected), args.arms, study.filehash(out / "freeze.json"), flush=True)


def main():
    if sys.argv[1:2] in (["broker"], ["proxy"]):
        with patch.object(interactive_tools, "broker", broker):
            interactive_tools.main()
    else:
        with patch.object(interactive, "TOOLS", Path(__file__).resolve()), patch.object(interactive, "freeze", freeze):
            interactive.main()


if __name__ == "__main__":
    main()
