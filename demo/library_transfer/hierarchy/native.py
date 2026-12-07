"""Blinded paired answers for the large-chunk comparison, using the original included-only runner."""

import argparse
import gzip
import json
from pathlib import Path
from types import SimpleNamespace

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from . import reader, trial

ARMS = ["near190", "fixed500", "near500", "direct5000", "wholeSection", "neutralParent", "authoredParent"]
CAP = 5500


def prepare(panel):
    fixture = trial.PANELS[panel]
    seal = trial.OUT / panel / "protocol.json"
    raw = trial.OUT / panel / "packets.json.gz"
    design = study.read(seal)
    stage = "hierarchy-5500-" + panel.lower()
    out = study.root_for(stage)
    args = SimpleNamespace(
        stage=stage,
        arms=ARMS,
        cap=CAP,
        reuse_baselines=None,
        seal_file=[
            Path(__file__),
            Path(reader.__file__),
            Path(trial.__file__),
            raw,
            seal,
            Path(__file__).with_name("protocol.md"),
        ],
    )
    questions, _ = study.design(args, out, fixture)
    saved = json.loads(gzip.decompress(raw.read_bytes()))
    assert saved["protocol"] == study.filehash(seal)
    docs = {
        k: reader.Source(k, (fixture / "corpus" / k).read_text())
        for k, digest in design["source"].items()
        if study.filehash(fixture / "corpus" / k) == digest
    }
    assert docs.keys() == design["source"].keys()
    packets = []
    for q in questions:
        result = dict(q)
        for arm in ARMS:
            view = saved["rows"][q["id"]][arm + "/" + str(CAP)]
            cards = []
            for name, a, b in view["ranges"]:
                doc = docs[name]
                assert 0 <= a < b <= len(doc.text)
                cards.append(doc.card(reader.Span(name, a, b)))
            text = "\n\n".join(cards)
            assert tokens(text) == view["tokens"] <= CAP
            result[arm] = dict(text=text, tokens=view["tokens"], ranges=view["ranges"])
        packets.append(result)
    study.write_once(out / "packets.json", packets)
    study.write_once(
        out / "freeze.json",
        dict(
            designSHA256=study.filehash(out / "design.json"),
            packetsSHA256=study.filehash(out / "packets.json"),
            rawPacketsSHA256=study.filehash(raw),
        ),
    )
    return out


def run(panel, workers, live):
    out = prepare(panel)
    with study.context(out, out.name):
        if live and not (out / "answers.json").exists():
            study.answers(out, out.name, True, workers)
        study.answers(out, out.name, False, workers)
        if live and not (out / "reviews.json").exists():
            study.grades(out, True, workers)
        study.grades(out, False, workers)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=["U1", "U2"])
    cli.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    cli.add_argument("--live", action="store_true")
    args = cli.parse_args()
    run(args.panel, args.workers, args.live)
