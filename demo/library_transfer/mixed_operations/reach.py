"""Judge discovery independently of the serving index and any agent decisions."""

import argparse
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.eval import study

from .reader import OUT, STATIC, load, questions, sources


def labels(panel):
    base = OUT / panel
    result = {}
    for family in ("version", "prose"):
        for row in study.read(base / family / "eval.json"):
            result[row["id"]] = {**row, "family": family}
    for qid, row in study.read(base / "table/gold.json").items():
        result[qid] = dict(family="table", targetIds=[row["source"]], answer=" | ".join(str(x) for x in row["answers"]))
    assert len(result) == 24
    return result


def rows(panel, kind):
    base = OUT / panel / kind
    done = study.read(base / "complete.json")
    docs = sources(panel)
    assert [d["id"] for d in docs] == done["documentOrder"]
    gold = labels(panel)
    out = []
    for q in questions(panel):
        path = base / (q["id"] + ".json.gz")
        assert study.filehash(path) == done["receipts"][q["id"]]
        pack = load(path)
        g = gold[q["id"]]
        valid = set(g["targetIds"])
        assert valid and valid.issubset(done["documentOrder"])
        options = pack["offers"]
        any_indices = [k for k, o in enumerate(options, 1) if o["id"] in valid]
        specialized = g["family"] in ("table", "version") and bool(any_indices)
        vals = {}
        for arm in STATIC:
            ids = {docs[s[0]]["id"] for block in pack["static"][arm]["blocks"] for s in block}
            vals[arm] = dict(hasTarget=bool(ids & valid), tokens=pack["static"][arm]["tokens"])
        earlier = pack["initial"]
        ii = {docs[s[0]]["id"] for block in earlier["blocks"] for s in block}
        out.append(
            dict(
                id=q["id"],
                panel=panel,
                family=g["family"],
                initialHasTarget=bool(valid & ii),
                targetFirst=1 in any_indices,
                targetTopThree=bool(any_indices),
                first=any_indices[:1],
                reachableSpecialized=specialized,
                wholeTargetAffordable=any(o["id"] in valid and o["whole"] is not None for o in options),
                lookupMS=pack["lookupMS"],
                controls=vals,
            )
        )
    return out


def run(kind):
    rr = [r for panel in "AB" for r in rows(panel, kind)]
    groups = defaultdict(list)
    for r in rr:
        for key in ("all", r["panel"], r["family"], r["panel"] + "/" + r["family"]):
            groups[key].append(r)
    stats = {}
    for key, group in groups.items():
        stats[key] = dict(
            n=len(group),
            **{
                k: sum(r[k] for r in group)
                for k in (
                    "initialHasTarget",
                    "targetFirst",
                    "targetTopThree",
                    "reachableSpecialized",
                    "wholeTargetAffordable",
                )
            },
            ordinary={
                a: dict(
                    anyTargetInEvidence=sum(r["controls"][a]["hasTarget"] for r in group),
                    meanTokens=mean(r["controls"][a]["tokens"] for r in group),
                )
                for a in STATIC
            },
            medianLookupMS={w: median(r["lookupMS"][w] for r in group) for w in ("190", "425")},
        )
    promote = all(stats[p]["reachableSpecialized"] >= 4 for p in "AB")
    study.write_once(
        OUT / (kind + "-reach.json"),
        dict(
            nativeGate=promote and kind == "hybrid",
            groups=stats,
            rows=rr,
            definition="An acceptable target file occurs among three distinct sources returned by ordinary search. "
            "This is an opportunity to read a source; it does not establish that edition listing or calculation "
            "would answer the question. Several version items admit alternative target files.",
        ),
    )
    print(
        kind,
        "of 48, correct source top 3:",
        stats["all"]["targetTopThree"],
        "; operation reachable by panel:",
        [stats[p]["reachableSpecialized"] for p in "AB"],
        flush=True,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("kind", choices=["bm25", "hybrid"])
    run(cli.parse_args().kind)
