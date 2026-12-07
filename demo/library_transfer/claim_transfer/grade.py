"""Reopen every evidence receipt and score the immutable original human evidence keys."""

import argparse
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships.evidence import assess
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.sparse_fields.grade import bounds, public_targets

from .material import MIXED, OUT, PANELS, PUBLIC
from .trial import sha


def public_keys(texts):
    evidence, _ = public_targets(PUBLIC, texts, {d: bounds(v) for d, v in texts.items()})
    result = []
    for q in study.read(PUBLIC / "neutral.json"):
        d = q["document"]
        facts = []
        for alternatives in evidence[q["id"]]:
            options = [
                [dict(document=d, start=a, end=b, quote=texts[d][a:b]) for a, b, *_ in alt] for alt in alternatives
            ]
            facts.append(dict(evidence=options[0] if options else [], alternatives=options[1:]))
        result.append(dict(id=q["id"], facts=facts, sourceDocument=d, genre=q["genre"], cohort="named"))
    return result


def geography(q, cell_spans):
    common = None
    any_group_with_table = False
    requires_some_table = False
    for f in q["facts"]:
        opts = [x for x in [f["evidence"], *f.get("alternatives", [])] if x]
        if not opts:
            return "missing", "missing"
        docs = [{s["document"] for s in alt} for alt in opts]
        ones = {next(iter(ds)) for ds in docs if len(ds) == 1}
        common = ones if common is None else common & ones
        cell_hit = [
            any(any(a < s["end"] and s["start"] < b for a, b in cell_spans.get(s["document"], [])) for s in alt)
            for alt in opts
        ]
        requires_some_table |= all(cell_hit)
        any_group_with_table |= any(cell_hit)
    if common is None:
        return "missing", "missing"
    shape = (
        "table-required"
        if requires_some_table
        else "table-optional"
        if any_group_with_table
        else "no-table-intersection"
    )
    return ("single-source-possible" if common else "multiple-sources-required"), shape


def score(panel):
    folder = OUT / panel
    paths = [folder / mode / "rank-lock.json" for mode in ["supplied", "library"]]
    if not all(p.exists() for p in paths):
        raise ValueError("Both original scope and full-library packets must be sealed before grading.")
    seal = study.read(folder / "source-lock.json")
    assert study.filehash(folder / "sources.json.gz") == seal["sources"]
    pages = {p["document"]: p for p in search.load(folder / "sources.json.gz")}
    texts = {d: p["text"] for d, p in pages.items()}
    if panel == "Public40":
        assert all((PUBLIC / "corpus" / d).read_bytes() == s.encode() for d, s in texts.items())
        key_path = PUBLIC / "original-reference.json"
        qs = public_keys(texts)
    else:
        assert search.load(MIXED / panel / "whole-library/sources.json.gz")["texts"] == texts
        key_path = MIXED / panel / "eval/gold.json"
        qs = study.read(key_path)
    byid = {q["id"]: q for q in qs}
    cells = defaultdict(list)
    for d, p in pages.items():
        cells[d] = [(v["start"], v["end"]) for v in p["elements"].values() if v["kind"] in ("header_cell", "cell")]
    cases = []
    for mode in ("library", "supplied"):
        dst = folder / mode
        ranklock = study.read(dst / "rank-lock.json")
        assert ranklock["source"] == study.filehash(folder / "source-lock.json")
        ids = set()
        for file, h in ranklock["archives"].items():
            assert study.filehash(dst / file) == h
            item = search.load(dst / file)
            q = byid[item["id"]]
            assert q["id"] not in ids
            ids.add(q["id"])
            gm, shape = geography(q, cells)
            methods = {}
            for arm, v in item["cases"].items():
                ranges = []
                display = []
                for i, blk in enumerate(v["blocks"], 1):
                    d = blk[0][0]
                    assert all(doc == d and 0 <= a < b <= len(texts[d]) for doc, a, b in blk)
                    assert item["allowed"] is None or d in item["allowed"]
                    display.append(f"[S{i}] {pages[d]['title']}\n" + "\n".join(texts[d][a:b] for _, a, b in blk))
                    ranges.extend(blk)
                packet = "\n\n".join(display)
                assert sha(packet) == v["sha256"] and tokens(packet) == v["tokens"] <= int(arm.split("/")[1])
                result = assess(texts, q, dict(ranges=ranges, tokens=v["tokens"]))
                assert result["hasPublishedProof"] == (gm != "missing")
                methods[arm] = dict(
                    **result,
                    ms=v["ms"],
                    sha256=v["sha256"],
                    blocks=len(v["blocks"]),
                    seedBlocks=v["seedBlocks"],
                    seedTokens=v["seedTokens"],
                    seedKinds=v["seedKinds"],
                    contextSeedBlocks=v["contextSeedBlocks"],
                )
            cases.append(
                dict(
                    id=q["id"],
                    panel=panel,
                    scope=mode,
                    document=q["sourceDocument"],
                    genre=q["genre"],
                    cohort=q["cohort"],
                    geometry=gm,
                    shape=shape,
                    candidates=item["candidates"],
                    methods=methods,
                )
            )
        assert ids == set(byid)
    study.write_once(
        folder / "grades.json",
        dict(
            grade=study.filehash(Path(__file__)),
            keys=study.filehash(key_path),
            originalAssess=study.filehash(study.TRIAL / "mixed_relationships/evidence.py"),
            scopeRanks={p.parent.name: study.filehash(p) for p in paths},
            cases=cases,
        ),
    )
    print("Graded", panel, len(cases), "question scopes", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=PANELS)
    score(cli.parse_args().panel)
