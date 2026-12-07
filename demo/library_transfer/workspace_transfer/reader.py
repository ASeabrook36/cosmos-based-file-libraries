"""Serve neutral questions with ordinary passages, adding a verified operation only for an identified source."""

import argparse
import gzip
import json
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import load, sha, wire
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.workspace_build import reader as ordinary
from demo.library_transfer.workspace_build.fast_packet import FastPacket
from demo.library_transfer.workspace_build.index import CACHE, WIDTHS
from demo.library_transfer.workspace_build.reader import SEEDS, Library

from .operations import Catalog, digest, reopen

CAP = 1900
OUT = study.RECORDS / "workspace-transfer"


def render(docs, blocks):
    parts = []
    sources = []
    for n, block in enumerate(blocks, 1):
        d = docs[block[0][0]]
        assert all(docs[i]["id"] == d["id"] for i, a, b in block)
        label = f"S{n}"
        parts.append(f"[{label}] {d['title']}\n" + "\n".join(d["text"][a:b] for _, a, b in block))
        sources.append(
            dict(
                citation=label,
                document=d["id"],
                path=d["title"],
                revision=d["revision"],
                spans=[[int(a), int(b)] for _, a, b in block],
            )
        )
    return "\n\n".join(parts), sources


def covered(blocks, d, ranges):
    available = sorted((a, b) for block in blocks for i, a, b in block if i == d)
    for start, end in ranges:
        cursor = start
        for a, b in available:
            if a > cursor:
                break
            cursor = max(b, cursor)
            if cursor >= end:
                break
        if cursor < end:
            return False
    return True


def display(proposal, doc):
    p = proposal["proof"]
    detail = dict(source=doc["title"], method=p["operation"], result=proposal["answer"], receipt=digest(p))
    if "sheet" in p and p["sheet"]:
        detail["worksheet"] = p["sheet"]
    if p["operation"] == "locateQuote":
        detail.update(original=doc["text"][p["start"] : p["end"]], start=p["start"], end=p["end"])
    elif p.get("locations"):
        detail["locations"] = p["locations"][:12]
        if len(p["locations"]) > 12:
            detail["locationCount"] = len(p["locations"])
    else:
        detail.update(
            headerRow=p["headerRow"],
            columns=p["columns"],
            bodyRows=[p["firstRow"], p["lastRow"]],
            records=p["rows"],
            matchCount=p["matchCount"],
            expression=p["expression"],
        )
        if p.get("units"):
            detail["storedNumberFormats"] = p["units"]
    return "[V1] Verified original-source operation\n" + wire(detail)


def retrieve(lib, catalog, q, vec):
    arms = {}
    by_width = {}
    for width in WIDTHS:
        start = time.perf_counter()
        scores = lib.flat[width].scores(q, vec)
        ranks = np.argsort(-scores, kind="stable")[:SEEDS].tolist()
        rank_ms = (time.perf_counter() - start) * 1000
        by_width[width] = (ranks, scores, rank_ms)
        for mode in ("flat", "near", "whole"):
            start = time.perf_counter()
            packet = lib.packet(width, mode, ranks, scores, [], set(), CAP)
            packet["ms"] = rank_ms + (time.perf_counter() - start) * 1000
            arms[f"{CAP}/{mode}{width}"] = packet
    base = arms[f"{CAP}/flat190"]
    start = time.perf_counter()
    discovered = {i for block in base["blocks"] for i, _, _ in block}
    proposal = catalog.propose(q, discovered)
    text = ""
    if proposal:
        text = display(proposal, lib.docs[proposal["doc"]])
        if tokens(text) > CAP:
            proposal = None
            text = ""
    if proposal:
        assert reopen(catalog, proposal)
        d = proposal.pop("doc")
        ranges = proposal.pop("ranges")
        proposal["controlProof"] = {key.rsplit("/", 1)[1]: covered(v["blocks"], d, ranges) for key, v in arms.items()}
        proposal["responseTokens"] = tokens(text)
        proposal["ms"] = (time.perf_counter() - start) * 1000
        ranks, scores, _ = by_width[190]
        space = max(0, CAP - tokens(text) - 2)
        while space:
            packet = lib.packet(190, "flat", ranks, scores, [], set(), space)
            original, _ = render(lib.docs, packet["blocks"])
            visible = text + ("\n\n" + original if original else "")
            count = tokens(visible)
            if count <= CAP:
                break
            space = max(0, space - (count - CAP))
        if not space:
            packet = dict(blocks=[], tokens=0, events=[])
            original, visible, count = "", text, tokens(text)
        packet.update(
            tokens=count,
            visiblePrefix=text,
            sourceSHA256=sha(original),
            visibleSHA256=sha(visible),
            events=[dict(kind=proposal["method"], file=d)],
        )
    else:
        packet = {**base, "visiblePrefix": "", "sourceSHA256": base["visibleSHA256"]}
    packet["ms"] = base["ms"] + (time.perf_counter() - start) * 1000
    arms[f"{CAP}/agent"] = packet
    return arms, proposal


def unmask(docs, rec, question):
    out = {}
    for key in ("flat190", "near190", "agent"):
        arm = rec["arms"][f"{CAP}/{key}"]
        text, sources = render(docs, arm["blocks"])
        prefix = arm.get("visiblePrefix")
        if prefix:
            p = rec["proposal"]
            sources.insert(
                0,
                dict(
                    citation="V1",
                    document=p["proof"]["source"],
                    revision=p["proof"]["revision"],
                    proof=p["proof"],
                    path=next(d["title"] for d in docs if d["id"] == p["proof"]["source"]),
                ),
            )
            text = prefix + ("\n\n" + text if text else "")
        assert sha(text) == arm["visibleSHA256"] and tokens(text) == arm["tokens"]
        out[key] = dict(text=text, sources=sources, tokens=arm["tokens"])
    out["proposal"] = out["agent"]
    return dict(id=rec["id"], question=question, arms=out)


def run(panel, development):
    if development:
        if panel not in ("product_manager", "backend_developer"):
            raise ValueError("Development mode is limited to the two previous personas")
        data = study.RECORDS / "workspace-build" / panel
        dest = OUT / "development" / panel
    else:
        from .freeze import verify

        verify()
        dest = data = OUT / panel
    questions = study.read(data / "queries.json")
    assert all(set(q) == {"id", "question"} for q in questions)
    dest.mkdir(parents=True, exist_ok=True)
    receipt_root = dest / "serving"
    receipt_root.mkdir(exist_ok=True)
    code = study.filehash(Path(__file__))
    ops = study.filehash(Path(__file__).with_name("operations.py"))
    with ExitStack() as stack:
        stack.enter_context(patch.object(ordinary, "Packet", FastPacket))
        lib = Library(CACHE / "local-index-v1" / panel, stack)
        t = time.perf_counter()
        catalog = Catalog(lib.docs)
        build_seconds = time.perf_counter() - t
        encoder = stack.enter_context(DenseEncoder())
        for q in questions:
            f = receipt_root / (sha(q["id"]) + ".json.gz")
            if f.exists():
                rec = load(f)
                if rec.get("binding") == [code, ops, sha(q["question"])]:
                    continue
                if not development:
                    raise ValueError("Frozen serving inputs changed")
            t = time.perf_counter()
            vector = encoder.encode([q["question"]], cache=False)[0]
            ms = (time.perf_counter() - t) * 1000
            arms, proposal = retrieve(lib, catalog, q["question"], vector)
            rec = dict(id=q["id"], binding=[code, ops, sha(q["question"])], queryMs=ms, arms=arms, proposal=proposal)
            tmp = f.with_suffix(".part")
            tmp.write_bytes(gzip.compress(wire(rec).encode(), mtime=0))
            tmp.replace(f)
        for name, evidence in (("packets", False), ("offline-evidence", True)):
            output = dest / (name + ".jsonl.gz")
            temp = output.with_suffix(".part")
            with temp.open("wb") as f, gzip.GzipFile(fileobj=f, mode="wb", filename="", mtime=0) as stream:
                for q in questions:
                    rec = load(receipt_root / (sha(q["id"]) + ".json.gz"))
                    stream.write((wire(unmask(lib.docs, rec, q["question"]) if evidence else rec) + "\n").encode())
            temp.replace(output)
        summary = dict(
            grids=len(catalog.grids),
            sources=len(lib.docs),
            explicitFields=len(catalog.fields),
            sourcesWithGrids=len({g.document for g in catalog.grids}),
            catalogWallSeconds=build_seconds,
            questions=len(questions),
            packets=study.filehash(dest / "packets.jsonl.gz"),
            modelEvidence=study.filehash(dest / "offline-evidence.jsonl.gz"),
        )
        (dest / "serving-complete.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(panel, summary, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel")
    cli.add_argument("--development", action="store_true")
    args = cli.parse_args()
    run(args.panel, args.development)
