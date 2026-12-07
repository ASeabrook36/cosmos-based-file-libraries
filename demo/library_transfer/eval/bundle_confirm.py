"""Confirm source bundles at both budgets, reusing a real interactive control only after source-level replay."""

import argparse
import json
import socket
import sys
from pathlib import Path
from unittest.mock import patch

import interactive
import interactive_tools
import study

from demo.library_transfer import reader
from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.scoped.reader import ScopedLibrary

HERE = Path(__file__).resolve().parent
ARMS = ["flat", "nearby", "bundle760", "bundle900"]
CAPS = {a: 760 if a == "bundle760" else 900 for a in ARMS}
BASE_BROKER = interactive_tools.broker
BASE_EPISODE = interactive.episode


class BundleService:
    def __init__(self, corpus, encoder, config, records):
        self.routing = config["routing"]
        titles = {}
        for source in Path(corpus).glob("*.md"):
            with source.open() as input_file:
                title = input_file.readline().strip().removeprefix("# ")
            titles[source.name] = {"title": title}
        if self.routing == "scoped":
            metadata = json.loads((Path(corpus).parent / "provenance.json").read_bytes())["files"]
            titles = {n: {"title": v["title"]} for n, v in metadata.items()}
        self.library = ScopedLibrary(corpus, encoder, titles, records)
        self.has_cards = {z["document"] for z in records}
        e = self.library.global_index
        self.by_doc, self.lines, self.atoms = e.by_doc, e.lines, e.atoms
        self._pack = e._pack
        for doc in [None, *sorted(self.by_doc)]:
            self.library.get_engine(doc)
            if doc in self.has_cards or (doc is None and records):
                self.library.get_bundle(doc)

    def packet(self, q, arm, budget=900, document=None):
        if arm not in ARMS or not isinstance(q, str) or not q.strip():
            raise ValueError("Invalid arm or search")
        res = self.library.resolver.resolve(q)
        if document is not None:
            if document not in self.by_doc:
                raise ValueError("Unknown source document")
            scope, query = document, res.query if res.document == document else q
        elif self.routing == "scoped":
            scope, query = res.document, res.query
        else:
            scope, query = None, q
        cap = min(budget, CAPS[arm])
        index = self.library.get_engine(scope)
        if arm in {"flat", "nearby"}:
            packet = index.packet(query, arm, cap)
            method = arm
        else:
            packet = (
                self.library.get_bundle(scope).retrieve(query, "bundle", cap) if scope in self.library.bundles else None
            )
            method = "bundle"
            if packet is None or not packet["sources"]:
                packet = index.packet(query, "structure", cap)
                method = "structure-fallback"
        return {**packet, "resolvedDocument": scope, "searchQuery": query, "retriever": method}

    def close(self):
        self.library.close()


def broker(args):
    config = study.read(args.extra)
    source = study.ROOT / config["catalogue"]
    assert study.filehash(source) == config["catalogueSHA256"]
    validate(args.corpus, source.parent)
    records = study.read(source)

    def factory(corpus, encoder, extra_records=()):
        return BundleService(corpus, encoder, config, records)

    # The inherited broker reads its extra file; use an empty local record list and the separately checked catalogue.
    args.extra = None
    with patch.object(reader, "Engine", factory):
        BASE_BROKER(args)


def freeze(args, out):
    initial = study.root_for(args.openings)
    d, packets = study.verify_seal(initial)
    assert set(ARMS) <= set(d["arms"]) and d["cap"] == 900
    corpus = study.ROOT / d["fixture"] / "corpus"
    cat = args.catalogue.resolve()
    assert cat.name == "records.json"
    validate(corpus, cat.parent)
    conf = dict(catalogue=str(cat.relative_to(study.ROOT)), catalogueSHA256=study.filehash(cat), routing=args.routing)
    study.write_once(out / "bundle-config.json", conf)
    rows = sorted(packets.values(), key=lambda q: (q["genre"], q["id"]))
    extras = [
        Path(__file__),
        Path(interactive.__file__),
        Path(interactive_tools.__file__),
        HERE / "bundle-confirm-protocol.md",
        HERE / "interactive-protocol.md",
        study.TRIAL / "scoped/reader.py",
        study.TRIAL / "catalogue/bundles.py",
        study.TRIAL / "catalogue/packets.py",
        study.ROOT / "src/fli_demo/section_mcp.py",
        initial / "packets.json",
        initial / "freeze.json",
        cat,
        cat.parent / "design.json",
        out / "bundle-config.json",
    ]
    if args.reuse_controls:
        donor = study.root_for(args.reuse_controls)
        donor_design, donor_packets = study.verify_seal(donor)
        assert donor_design["instructions"] == interactive.INSTRUCTIONS and donor_design["maxOptionalCalls"] == 2
        assert set(donor_packets) == set(packets)
        for q in rows:
            for a in ("flat", "nearby"):
                assert donor_packets[q["id"]][a] == q[a]
        extras += [donor / "freeze.json", donor / "design.json", donor / "packets.json"]
    files = {**d["files"], **{str(p.relative_to(study.ROOT)): study.filehash(p) for p in extras}}
    study.native.WORK.mkdir(parents=True, exist_ok=True)
    with reader.DenseEncoder(study.native.WORK / "encoder.sqlite") as enc:
        service = BundleService(corpus, enc, conf, study.read(cat))
        try:
            for q in rows:
                for a in ARMS:
                    v = service.packet(q["question"], a)
                    assert v["text"] == q[a]["text"] and v["sources"] == q[a]["sources"], (q["id"], a)
        finally:
            service.close()
    study.write_once(
        out / "design.json",
        {
            **d,
            "stage": args.stage,
            "arms": ARMS,
            "files": files,
            "schedule": study.balanced(rows, ARMS),
            "maxOptionalCalls": 2,
            "instructions": interactive.INSTRUCTIONS,
            "extraRecords": str((out / "bundle-config.json").relative_to(study.ROOT)),
            "reusedStage": args.reuse_controls,
            "openingStage": args.openings,
            "sample": "all",
            "searchEvidenceCaps": CAPS,
            "sourceWindowCap": 900,
            "routing": args.routing,
            "initialPacketReproduction": "all returned text and original slices matched",
        },
    )
    study.write_once(out / "packets.json", rows)
    study.write_once(
        out / "freeze.json",
        dict(designSHA256=study.filehash(out / "design.json"), packetsSHA256=study.filehash(out / "packets.json")),
    )
    print("Frozen", len(rows), ARMS, study.filehash(out / "freeze.json"), flush=True)


def request(address, arm, entry):
    req = dict(tool=entry["tool"], arm=arm, args=entry["args"])
    with socket.socket(socket.AF_UNIX) as stream:
        stream.connect(str(address))
        stream.sendall((json.dumps(req) + "\n").encode())
        return json.loads(stream.makefile("rb").readline())["packet"]


def episode_loader(out, d):
    origin = d["reusedStage"]
    if not origin:
        return BASE_EPISODE
    donor = study.root_for(origin)
    study.verify_seal(donor)
    aa = study.read(donor / "answers.json")
    lookup = {r["receipt"]: r for r in aa}

    def episode(folder, text, model, arm, address, live):
        if arm not in {"flat", "nearby"}:
            return BASE_EPISODE(folder, text, model, arm, address, live)
        rel = str(folder.relative_to(out / "sessions"))
        previous = BASE_EPISODE(donor / "sessions" / rel, text, model, arm, None, False)
        recorded = lookup[rel]
        assert previous["thread"] == recorded["thread"] and previous["usage"] == recorded["usage"]
        assert previous["answer"] == recorded["answer"] and previous["followups"] == recorded["followups"]
        proofs = []
        for f in previous["followups"]:
            if live:
                packet = request(address, arm, f)
                assert packet["text"] == f["packet"]["text"] and packet["sources"] == f["packet"]["sources"], rel
            proofs.append(
                dict(
                    tool=f["tool"],
                    arguments=f["args"],
                    textSHA256=study.qc.digest(f["packet"]["text"].encode()),
                    sourceSHA256=study.common.idhash(f["packet"]["sources"]),
                )
            )
        matched = dict(
            reusedFrom=origin,
            receipt=rel,
            promptSHA256=previous["promptSHA256"],
            thread=previous["thread"],
            donorReceiptSHA256=study.filehash(donor / "sessions" / rel / "receipt.json"),
            responses=proofs,
        )
        path = out / "control-replay" / (rel + ".json")
        if live:
            study.write_once(path, matched)
        else:
            assert study.read(path) == matched
        return {**previous, "reusedFrom": origin, "controlReplay": str(path.relative_to(out))}

    return episode


def main():
    if sys.argv[1:2] in (["broker"], ["proxy"]):
        with patch.object(interactive_tools, "broker", broker):
            interactive_tools.main()
        return
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("freeze", "answer", "verify-answers", "grade", "verify-grades"))
    p.add_argument("--stage", required=True)
    p.add_argument("--openings")
    p.add_argument("--catalogue", type=Path)
    p.add_argument("--routing", choices=("global", "scoped"), default="global")
    p.add_argument("--reuse-controls")
    p.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    a = p.parse_args()
    out = study.root_for(a.stage)
    with study.context(out, a.stage), patch.object(interactive, "TOOLS", Path(__file__).resolve()):
        if a.action == "freeze":
            freeze(a, out)
        elif a.action in {"answer", "verify-answers"}:
            d, _ = study.verify_seal(out)
            with patch.object(interactive, "episode", episode_loader(out, d)):
                interactive.answers(out, a.action == "answer", a.workers)
        else:
            study.grades(out, a.action == "grade", a.workers, visible_evidence=interactive.visible)


if __name__ == "__main__":
    main()
