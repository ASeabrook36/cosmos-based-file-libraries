"""Queue locked 16-paper blocks at the same 900-token ceiling for both model tiers."""

import argparse
import fcntl
import gzip
import json
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from demo.library_transfer.eval import study
from demo.library_transfer.menu_replication import bank
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.published_pdf.strict_completion import source_only

from . import prepare, retrieve


def stage(panel, block):
    return study.root_for("paper-para-" + panel.lower() + str(block))


def source_cards(q, receipt):
    source = prepare.OUT / q["panel"] / "corpus" / q["document"]
    assert study.filehash(source) == q["sha256"] == receipt["source"]
    text = source.read_bytes().decode()
    model = Source(text)
    lines = text.splitlines()
    raw = receipt["rows"][0]
    assert raw["id"] == q["id"]
    packed = {}
    renderer = Packet(model, q["document"], 900)
    for arm in retrieve.NATIVE:
        data = raw["views"][arm + "/900"]
        body = "\n\n".join(renderer.card(a, b) for a, b in data["ranges"])
        assert study.qc.digest(body.encode()) == data["sha256"]
        spans = []
        for a, b in data["ranges"]:
            for n in range(model.line(a), model.line(b - 1) + 1):
                origin = model.lines[n - 1]
                x, y = max(0, a - origin), min(len(lines[n - 1]), b - origin)
                if x < y:
                    exact = lines[n - 1][x:y]
                    assert exact in body and text[origin + x : origin + y] == exact
                    spans.append(
                        dict(
                            document=q["document"],
                            source_sha256=q["sha256"],
                            start_line=n,
                            end_line=n,
                            start_char=x,
                            end_char=y,
                            text=exact,
                        )
                    )
        packed[arm] = dict(text=body, tokens=data["tokens"], sources=spans)
    return dict(id=q["id"], question=q["question"], arms=packed)


def freeze(panel, block):
    root = prepare.OUT / panel
    out = stage(panel, block)
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return
    out.mkdir(exist_ok=True)
    lock = study.read(root / "retrieval-lock.json")
    rows = sorted(study.read(root / "neutral.json"), key=lambda q: prepare.key("block/" + q["id"]))
    selected = rows[16 * (block - 1) : 16 * block]
    assert len(selected) == 16
    fixture = prepare.OUT / "native-fixtures" / (panel + str(block))
    (fixture / "corpus").mkdir(exist_ok=True, parents=True)
    gold = {r["id"]: r for r in study.read(root / "evaluator/gold.json")}
    packed = []
    for q in selected:
        receipt = root / "openings" / (q["id"] + ".json.gz")
        assert study.filehash(receipt) == lock["files"][q["id"]]
        packed.append(source_cards(q, json.loads(gzip.decompress(receipt.read_bytes()))))
        source = root / "corpus" / q["document"]
        prepare.file_write(fixture / "corpus" / q["document"], source.read_bytes())
    study.write_once(fixture / "gold.json", [gold[q["id"]] for q in selected])
    raw = out / "reader-packets.json"
    study.write_once(raw, packed)
    files = [
        Path(__file__),
        prepare.HERE / "protocol.md",
        prepare.OUT / "selection-lock.json",
        prepare.OUT / "reader-lock.json",
        prepare.OUT / "reader-metadata-amendment.json",
        root / "retrieval-lock.json",
        root / "evaluator/lock.json",
        raw,
    ]
    args = SimpleNamespace(
        stage=out.name,
        arms=retrieve.NATIVE,
        cap=900,
        reuse_baselines=None,
        packets_file=raw,
        seal_file=[f.resolve() for f in files],
    )
    study.freeze(args, out, fixture)


def released(previous):
    if not (previous / "quota-guard.json").is_file():
        return False
    with (previous / "worker.lock").open() as f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def run(panel, live):
    root = prepare.OUT / panel
    if live:
        previous = bank.MAIN if panel == "A" else bank.ORDINARY
        while not (
            released(previous) and (root / "retrieval-lock.json").is_file() and (root / "evaluator/lock.json").is_file()
        ):
            time.sleep(30)
    for block in (1, 2):
        freeze(panel, block)
        out = stage(panel, block)
        with (out / "worker.lock").open("a") as lock, study.context(out, out.name), source_only(out):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert study.native.live.USAGE_CEILING == 90
            if live and not (out / "answers.json").is_file():
                study.answers(out, out.name, True, 2)
            study.answers(out, out.name, False, 2)
            if live and not (out / "reviews.json").is_file():
                study.grades(out, True, 2)
            study.grades(out, False, 2)
            if live and not (out / "quota-guard.json").is_file():
                subprocess.run(
                    [sys.executable, str(study.HERE / "meters.py"), "--stage", out.name], cwd=study.ROOT, check=True
                )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    cli.add_argument("action", choices=("freeze", "live", "verify"))
    args = cli.parse_args()
    if args.action == "freeze":
        for block in (1, 2):
            freeze(args.panel, block)
    else:
        run(args.panel, args.action == "live")
