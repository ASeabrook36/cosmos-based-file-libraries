"""Join sealed retrievals to human source positions, checking each visible packet against the original article."""

import gzip
import json
from collections import Counter
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import HEADING, tokens

from . import prepare, retrieval


def merge(ranges, original):
    out = []
    for start, end in sorted(ranges):
        assert 0 <= start < end <= len(original)
        if out and (start <= out[-1][1] or not original[out[-1][1] : start].strip()):
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return out


def covers(needed, actual):
    return any(start <= needed[0] and needed[1] <= end for start, end in actual)


def panel(name):
    root = prepare.OUT / name
    source_lock = study.read(prepare.OUT / "source-lock.json")["panels"][name]
    assert all(study.filehash(root / k) == v for k, v in source_lock["receipts"].items())
    files = sorted((root / "openings").glob("*.json.gz"))
    assert len(files) == 64
    gold = {r["id"]: r for r in study.read(root / "gold.json")}
    docs = study.read(root / "documents.json")
    sources = {d: Source((root / "corpus" / d).read_text()) for d in docs}
    shapes = {}
    for d, src in sources.items():
        assert prepare.h(src.text) == docs[d]["textSHA256"]
        _, method = retrieval.ranges(src.text, docs[d])
        lengths = {
            key: Counter(n.hi - n.lo for n in method[key])
            for key in ("sections", "shiftedSections", "blocks", "shiftedBlocks")
        }
        shapes[d] = {
            "matchedSectionSizes": lengths["sections"] == lengths["shiftedSections"],
            "matchedBlockSizes": lengths["blocks"] == lengths["shiftedBlocks"],
            "headings": sum(bool(HEADING.match(line)) for line in src.text.splitlines()),
            "tokens": len(src.chars) - 1,
        }
    assert all(s["matchedBlockSizes"] for s in shapes.values())
    rows = []
    for path in files:
        obs = json.loads(gzip.decompress(path.read_bytes()))
        q = gold[obs["question"]]
        d = q["document"]
        article = sources[d].text
        assert all(all(0 <= a < b <= len(article) for a, b in v) for v in [q["long"], *q["short"]])
        metrics = {}
        for scope, variants in obs["scopes"].items():
            for arm, view in variants.items():
                seen = view["ranges"]
                text = "\n\n".join(Packet(sources[f], f, 6000).card(a, b) for f, a, b in seen)
                assert prepare.h(text) == view["visibleSHA256"] and tokens(text) == view["tokens"] <= int(
                    arm.split("/")[1]
                )
                captured = merge([(a, b) for f, a, b in seen if f == d], article)
                metrics[scope + "/" + arm] = dict(
                    tokens=view["tokens"],
                    firstFile=bool(seen and seen[0][0] == d),
                    anyFile=bool(captured),
                    long=(any(covers(target, captured) for target in q["long"]) if q["long"] else None),
                    short=(
                        any(all(covers(target, captured) for target in alternative) for alternative in q["short"])
                        if q["short"]
                        else None
                    ),
                )
        rows.append(
            dict(
                id=q["id"],
                document=d,
                panel=name,
                category=q["category"],
                yesNo=q["yesNo"],
                selectedFileCorrect=obs["predictedFile"] == d,
                shortestLongTokens=min((tokens(article[a:b]) for a, b in q["long"]), default=None),
                **shapes[d],
                metrics=metrics,
            )
        )
    return rows, shapes


def aggregate(rows):
    result = {}
    for k in rows[0]["metrics"]:
        vals = [z["metrics"][k] for z in rows]
        result[k] = {}
        for key in ("long", "short", "firstFile", "anyFile"):
            valid = [v[key] for v in vals if v[key] is not None]
            result[k][key] = [sum(valid), len(valid)]
        result[k]["meanTokens"] = round(mean(v["tokens"] for v in vals), 1)
    return result


def paired(rows, a, b, key):
    diffs = [int(r["metrics"][a][key]) - int(r["metrics"][b][key]) for r in rows if r["metrics"][a][key] is not None]
    d = np.array(diffs)
    assert len({r["document"] for r in rows}) == len(rows)
    rng = np.random.default_rng(17122026)
    sample = rng.choice(d, (5000, len(d)), replace=True).mean(axis=1)
    return dict(
        n=len(d),
        wins=diffs.count(1),
        losses=diffs.count(-1),
        deltaPP=round(100 * d.mean(), 2),
        intervalPP=[round(100 * i, 2) for i in np.quantile(sample, [0.025, 0.975])],
    )


def run():
    rows = []
    shapes = {}
    for p in "AB":
        r, s = panel(p)
        shapes[p] = s
        rows += r
    groups = {key: aggregate([r for r in rows if key == "all" or r["panel"] == key]) for key in ("A", "B", "all")}
    tests = {}
    for scope in ("supplied", "selected", "library"):
        for cap in (900, 5500):
            for method in ("sections", "blocks"):
                arm = f"{scope}/{method}/{cap}"
                res = {}
                for p in ("A", "B", "all"):
                    vals = groups[p]
                    cand = vals[arm]
                    peers = [f"{scope}/{k}/{cap}" for k in ("fine", "fixed500", "fixed5000", "nearby")]
                    best = max(peers, key=lambda k: vals[k]["long"][0])
                    long, n = cand["long"]
                    base = max(vals[k]["long"][0] for k in peers)
                    eligible = long >= base and cand["short"][0] >= max(vals[k]["short"][0] for k in peers)
                    saved = cand["meanTokens"] <= 0.9 * min(vals[k]["meanTokens"] for k in peers)
                    res[p] = dict(
                        bestConventional=best,
                        bestLong=base,
                        supportsPromotion=eligible and (100 * (long - base) / n >= 5 or saved),
                        againstBest=paired([r for r in rows if p == "all" or r["panel"] == p], arm, best, "long"),
                    )
                tests[arm] = res
    promotion = [k for k, v in tests.items() if v["A"]["supportsPromotion"] and v["B"]["supportsPromotion"]]
    shape_summary = {
        p: dict(
            documents=len(s),
            matchedSectionSizes=sum(v["matchedSectionSizes"] for v in s.values()),
            matchedBlockSizes=sum(v["matchedBlockSizes"] for v in s.values()),
            noHeadings=sum(v["headings"] == 0 for v in s.values()),
            medianDocumentTokens=median(v["tokens"] for v in s.values()),
        )
        for p, s in shapes.items()
    }
    study.write_once(
        prepare.OUT / "outcomes.json",
        dict(
            panels=groups,
            contrasts=tests,
            promoted=promotion,
            shapes=shape_summary,
            rows=rows,
            metric="Complete original annotated evidence. Nulls do not supply a positive location.",
        ),
    )
    print("promoted", promotion, shape_summary, flush=True)


if __name__ == "__main__":
    run()
