"""Grade source support separately from the diagnostic of showing annotated spans' native headings."""

import bisect
import math
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.claim_evidence import heading_only as frozen
from demo.library_transfer.claim_evidence import search
from demo.library_transfer.claim_transfer import material
from demo.library_transfer.claim_transfer.grade import public_keys
from demo.library_transfer.claim_transfer.trial import sha
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships.evidence import assess
from demo.library_transfer.reader.engine import tokens

from .run import OUT


def scope_facts(q, structures, texts):
    expanded = []
    has_head = False
    for f in q["facts"]:
        expanded_opts = []
        for alt in [f["evidence"], *f.get("alternatives", [])]:
            augmented = list(alt)
            seen = set()
            for s in alt:
                d, a = s["document"], s["start"]
                while a < s["end"] and texts[d][a].isspace():
                    a += 1
                starts, paths = structures[d]
                k = bisect.bisect_right(starts, a) - 1
                if k < 0:
                    continue
                for lo, hi in paths[k]:
                    if (d, lo, hi) in seen:
                        continue
                    has_head = True
                    seen.add((d, lo, hi))
                    augmented.append(dict(document=d, start=lo, end=hi, quote=texts[d][lo:hi]))
            expanded_opts.append(augmented)
        expanded.append(dict(evidence=expanded_opts[0], alternatives=expanded_opts[1:]))
    return dict(q, facts=expanded), has_head


def overlap_keys(q, heads):
    return any(
        s["document"] == d and a < s["end"] and s["start"] < b
        for f in q["facts"]
        for alt in [f["evidence"], *f.get("alternatives", [])]
        for s in alt
        for d, a, b, _ in heads
    )


def process(panel):
    src = material.OUT / panel
    dst = OUT / panel
    assert study.filehash(src / "sources.json.gz") == study.read(src / "source-lock.json")["sources"]
    pages = {p["document"]: p for p in search.load(src / "sources.json.gz")}
    texts = {d: p["text"] for d, p in pages.items()}
    headings = search.load(dst / "heading-map.json.gz")
    structures = {x["document"]: ([a for a, _ in x["paths"]], [p for _, p in x["paths"]]) for x in headings}
    qs = public_keys(texts) if panel == "Public40" else study.read(material.MIXED / panel / "eval/gold.json")
    keys = {q["id"]: q for q in qs}
    cases = []
    for mode in ("library", "supplied"):
        folder = dst / mode
        lock = study.read(folder / "rank-lock.json")
        oldlock = study.read(src / mode / "rank-lock.json")
        assert lock["originalRanks"] == study.filehash(src / mode / "rank-lock.json") and set(lock["packets"]) == set(
            oldlock["archives"]
        )
        for file, h in lock["packets"].items():
            assert study.filehash(folder / file) == h and study.filehash(src / mode / file) == oldlock["archives"][file]
            v = search.load(folder / file)
            orig = search.load(src / mode / file)
            assert orig["id"] == v["id"] and orig["allowed"] == v["allowed"]
            q = keys[v["id"]]
            qscope, has_heading = scope_facts(q, structures, texts)
            vals = {}
            for key, packet in v["cases"].items():
                arm, cap, variant = key.split("/")
                before = orig["cases"][f"{arm}/{cap}"]
                assert packet["original"] == before["sha256"]
                if variant == "original":
                    assert all(packet[k] == before[k] for k in ("sha256", "blocks", "tokens"))
                blocks = packet["blocks"]
                ranges = []
                render = []
                for i, block in enumerate(blocks, 1):
                    doc = block[0][0]
                    assert v["allowed"] is None or doc in v["allowed"]
                    assert all(d == doc and 0 <= a < b <= len(texts[d]) for d, a, b in block)
                    render.append(f"[S{i}] {pages[doc]['title']}\n" + "\n".join(texts[doc][a:b] for _, a, b in block))
                    ranges.extend(block)
                view = "\n\n".join(render)
                assert sha(view) == packet["sha256"] and tokens(view) == packet["tokens"] <= int(cap)
                slim = dict(ranges=ranges, tokens=packet["tokens"])
                full = assess(texts, q, slim)["fullProof"]
                enriched = assess(texts, qscope, slim)["fullProof"]
                assert enriched is not True or full is True
                vals[key] = dict(
                    full=full,
                    withHeading=enriched,
                    changed=packet["original"] != packet["sha256"],
                    newChars=packet["newChars"],
                    gainedHeads=len(packet["originalHeadingGains"]),
                    goldHeadOverlap=overlap_keys(q, packet["originalHeadingGains"]),
                    ms=packet["ms"],
                    packMs=packet["addMs"],
                    tokens=packet["tokens"],
                    sha=packet["sha256"],
                )
            cases.append(
                dict(
                    id=q["id"],
                    scope=mode,
                    panel=panel,
                    genre=q["genre"],
                    source=q["sourceDocument"],
                    anyCanonicalHeading=has_heading,
                    methods=vals,
                )
            )
    search.store(dst / "verified-cases.json.gz", cases)
    return cases


def statistics(rows):
    scores = {}
    for arm in frozen.BASES:
        for cap in search.BUDGETS:
            prefix = f"{arm}/{cap}/"
            orig = [q["methods"][prefix + "original"] for q in rows]
            for variant in frozen.VARIANTS:
                vv = [q["methods"][prefix + variant] for q in rows]
                pairs = list(zip(orig, vv, strict=True))
                known = sum(v["full"] is not None for v in vv)
                wins = sum(o["full"] is False and v["full"] is True for o, v in pairs)
                losses = sum(o["full"] is True and v["full"] is False for o, v in pairs)
                g = wins + losses
                sign = min(1.0, 2 * sum(math.comb(g, k) for k in range(min(wins, losses) + 1)) / (2**g))
                scores[prefix + variant] = dict(
                    n=len(rows),
                    mapped=known,
                    complete=sum(v["full"] is True for v in vv),
                    plusHeading=sum(v["withHeading"] is True for v in vv),
                    goldWithHeading=sum(q["anyCanonicalHeading"] for q in rows),
                    changed=sum(v["changed"] for v in vv),
                    newHeading=sum(bool(v["gainedHeads"]) for v in vv),
                    gainsIntersectAnnotatedSource=sum(v["goldHeadOverlap"] for v in vv),
                    wins=wins,
                    losses=losses,
                    pairedExactSignP=sign,
                    medianMs=median(v["ms"] for v in vv),
                    medianPackMs=median(v["packMs"] for v in vv),
                    meanVisibleTokens=mean(v["tokens"] for v in vv),
                    changedMeanExtraTokens=mean(v["tokens"] - o["tokens"] for o, v in pairs if v["changed"])
                    if any(v["changed"] for v in vv)
                    else None,
                    pathDifferentFromDeepest=sum(
                        q["methods"][prefix + "path"]["sha"] != q["methods"][prefix + "nearest"]["sha"] for q in rows
                    ),
                )
    return scores


def run():
    cases = [q for panel in material.PANELS for q in process(panel)]
    buckets = defaultdict(list)
    for q in cases:
        prefix = f"{q['scope']}/" + ("mixed" if q["panel"] in ("A", "B") else "named")
        for k in set([prefix, prefix + "/" + q["genre"], prefix + "/" + q["panel"]]):
            buckets[k].append(q)
    summary = {k: statistics(v) for k, v in buckets.items()}
    study.write_once(
        OUT / "summary.json",
        dict(
            verified={p: study.filehash(OUT / p / "verified-cases.json.gz") for p in material.PANELS},
            groups=summary,
            notes="plusHeading is secondary, derived from native governing headings at each published span's start.",
        ),
    )
    for k in ("library/mixed", "supplied/mixed", "library/named", "supplied/named"):
        for cap in search.BUDGETS:
            print(
                k, cap, [(m, [summary[k][f"{m}/{cap}/{v}"]["complete"] for v in frozen.VARIANTS]) for m in frozen.BASES]
            )


if __name__ == "__main__":
    run()
