"""Expose grouped catalogue entries through the previously frozen native interactive tool interface."""

import json
import sys
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import interactive
import interactive_tools
import study

from demo.library_transfer import reader
from demo.library_transfer.catalogue.bundles import BundleReader
from demo.library_transfer.catalogue.packets import validate

HERE = Path(__file__).resolve().parent
BUDGETS = {"bundle760": 760, "bundle900": 900}
BROKER = interactive_tools.broker


class BundleEngine(reader.Engine):
    def __init__(self, corpus, encoder, extra_records):
        super().__init__(corpus, encoder)
        self.bundle_all = BundleReader(self, extra_records) if extra_records else None
        by_doc = defaultdict(list)
        for row in extra_records:
            by_doc[row["document"]].append(row)
        # Build scoped catalogue indexes once, before accepting any interactive requests.
        self.bundle_doc = {doc: BundleReader(self, rows) for doc, rows in by_doc.items()}

    def packet(self, question, arm="structure", budget=900, document=None):
        if arm not in BUDGETS:
            return super().packet(question, arm, budget, document=document)
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Empty search query")
        if document is not None and document not in self.by_doc:
            raise ValueError("Unknown source document")
        cap = min(BUDGETS[arm], budget)
        index = self.bundle_all if document is None else self.bundle_doc.get(document)
        if index is not None:
            packet = index.retrieve(question, "bundle", cap)
            if packet["sources"]:
                return {**packet, "retriever": "bundle"}
        # A valid source can have no eligible cross-span card. It remains searchable under the same token bound.
        return {**super().packet(question, "structure", cap, document=document), "retriever": "structure-fallback"}

    def close(self):
        for index in [self.bundle_all, *self.bundle_doc.values()]:
            if index is not None:
                index.index.db.close()
        super().close()


def broker(args):
    if not args.extra or args.extra.name != "records.json":
        raise ValueError("Supply the sealed source-addressed catalogue records")
    validate(args.corpus, args.extra.parent)
    with patch.object(reader, "Engine", BundleEngine):
        BROKER(args)


def freeze(args, out):
    prior = study.root_for(args.openings)
    design, packets = study.verify_seal(prior)
    assert set(args.arms) <= set(design["arms"]) and set(args.arms) & BUDGETS.keys()
    assert args.extra and args.extra.name == "records.json" and design["cap"] == 900
    records = args.extra.resolve()
    corpus = study.ROOT / design["fixture"] / "corpus"
    validate(corpus, records.parent)
    selected = sorted(packets.values(), key=lambda r: (r["genre"], r["id"]))
    if args.first_per_family:
        selected = list(
            {g: next(r for r in selected if r["genre"] == g) for g in sorted({r["genre"] for r in selected})}.values()
        )
    additions = [
        Path(__file__),
        Path(interactive.__file__),
        Path(interactive_tools.__file__),
        HERE / "interactive-protocol.md",
        HERE / "bundle-protocol.md",
        study.ROOT / "src/fli_demo/section_mcp.py",
        study.TRIAL / "catalogue/bundles.py",
        study.TRIAL / "catalogue/packets.py",
        records,
        records.parent / "design.json",
        prior / "freeze.json",
        prior / "packets.json",
    ]
    files = {**design["files"], **{str(p.relative_to(study.ROOT)): study.filehash(p) for p in additions}}
    with reader.DenseEncoder() as enc:
        engine = BundleEngine(corpus, enc, json.loads(records.read_bytes()))
        try:
            for q in selected:
                for arm in args.arms:
                    view = engine.packet(q["question"], arm, 900)
                    assert view["text"] == q[arm]["text"] and view["sources"] == q[arm]["sources"], (q["id"], arm)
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
            "extraRecords": str(records.relative_to(study.ROOT)),
            "sample": "lowest ID per family" if args.first_per_family else "all",
            "searchEvidenceCaps": {a: BUDGETS.get(a, 900) for a in args.arms},
            "sourceWindowCap": 900,
            "missingCatalogueScope": "search original structure in the requested scope",
            "initialPacketReproduction": "all selected arm/question source text and exact span metadata matched",
        },
    )
    study.write_once(out / "packets.json", selected)
    study.write_once(
        out / "freeze.json",
        dict(designSHA256=study.filehash(out / "design.json"), packetsSHA256=study.filehash(out / "packets.json")),
    )
    print("Frozen bundle interactive", len(selected), args.arms, study.filehash(out / "freeze.json"), flush=True)


def main():
    if sys.argv[1:2] in (["broker"], ["proxy"]):
        with patch.object(interactive_tools, "broker", broker):
            interactive_tools.main()
    else:
        with patch.object(interactive, "TOOLS", Path(__file__).resolve()), patch.object(interactive, "freeze", freeze):
            interactive.main()


if __name__ == "__main__":
    main()
