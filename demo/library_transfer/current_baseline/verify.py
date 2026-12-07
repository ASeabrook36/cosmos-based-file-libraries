"""Independently replay the normal extraction/chunking API and exercise original-source checks."""

import argparse
import asyncio
import hashlib
from collections import defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import GEOMETRY_SEAL, ProofCoverage
from demo.library_transfer.reader.engine import tokens
from fli.chunking import Chunker, TiktokenTokenizer
from fli.extraction import extract

from .trial import PANELS


def verify(name):
    panel, parent = PANELS[name]
    stage = "current-v1-" + name
    out = study.root_for(stage)
    design, packets = study.verify_seal(out)
    _, controls = study.verify_seal(study.root_for(parent))
    evaluator = ProofCoverage(panel)
    corpus = study.ROOT / design["fixture"] / "corpus"
    audit = study.read(out / "chunk-audit.json")
    by_doc = defaultdict(list)
    for z in audit["sourceCharacterReceipts"]:
        by_doc[z["document"]].append(z)
    originals = {}
    direct = Chunker(TiktokenTokenizer())
    for f in sorted(corpus.rglob("*.md")):
        doc = f.relative_to(corpus).as_posix()
        src = f.read_bytes()
        original = src.decode().splitlines()
        revision = hashlib.sha256(src).hexdigest()
        originals[doc] = (revision, original)
        extraction = asyncio.run(extract(src, filename=doc, content_type="text/markdown", ocr=None))
        assert extraction.outcome == "ok" and not extraction.ocr_applied
        expected = direct.chunk(extraction.sections)
        audited = by_doc[doc]
        assert len(expected) == len(audited)
        for c, z in zip(expected, audited, strict=True):
            assert c.text == z["nativeText"] and c.index == z["index"] and c.heading == z["heading"]
            assert z["revision"] == revision and hashlib.sha256(c.text.encode()).hexdigest() == z["nativeSHA256"]
            last = 0
            for p in z["pieces"]:
                assert not c.text[last : p["start"]].strip()
                a, b, col = p["start"], p["end"], p["column"]
                assert c.text[a:b] == original[p["line"] - 1][col : col + b - a]
                last = b
            assert not c.text[last:].strip()
    keyed = []
    view = {r["id"]: r for r in study.read(out / "reader-packets.json")}
    for qid, row in packets.items():
        for old in ("flat", "structure"):
            assert controls[qid][old] == row[old]
        combined = {**{a: row[a] for a in design["arms"]}, "nearby": controls[qid]["nearby"]}
        if "raw425_neighbor" in controls[qid]:
            combined["raw425_neighbor"] = controls[qid]["raw425_neighbor"]
        for arm, v in combined.items():
            study.check_sources(v, originals, 900)
            if arm in ("currentV1", "currentV1Nearby"):
                chunks = view[qid]["arms"][arm]["chunks"]
                assert len({(z["document"], z["index"]) for z in chunks}) == len(chunks)
                assert not any(z["clipped"] for z in chunks[:-1])
            else:
                chunks = []
            keyed.append(
                dict(
                    id=qid,
                    arm=arm,
                    complete=evaluator.score(qid, v),
                    packetTokens=tokens(v["text"]),
                    retrievedChunks=len(chunks),
                    clippedLastChunk=any(z["clipped"] for z in chunks),
                )
            )
    result = dict(
        panel=panel,
        stage=stage,
        sourceLock=GEOMETRY_SEAL,
        verifiedChunks=sum(len(v) for v in by_doc.values()),
        verifiedFiles=len(originals),
        rows=keyed,
    )
    study.write_once(out / "source-verification.json", result)
    print(
        stage,
        result["verifiedChunks"],
        "direct native strings",
        {a: sum(z["complete"] is True for z in keyed if z["arm"] == a) for a in combined},
        flush=True,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panels", nargs="+", choices=PANELS)
    for name in cli.parse_args().panels:
        verify(name)
