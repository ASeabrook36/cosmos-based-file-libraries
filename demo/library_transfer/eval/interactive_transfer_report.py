"""Compare the nominated native readers, preserving dependence across answers that share source files."""

import argparse
from collections import Counter, defaultdict
from statistics import mean, median

import study
from pooled_public import p95

from demo.library_transfer.analysis import paired
from demo.library_transfer.scoped.reader import Resolver


def source_clusters(gold, fixture):
    # An official multi-file question connects every source it depends on, transitively.
    # Both model answers share a question and every read of a shared file stays in the same draw.
    groups = []
    for q in gold:
        docs = {s["document"] for fact in q["facts"] for s in fact["evidence"]}
        if not docs:
            metadata = study.read(fixture / "provenance.json")["files"]
            resolved = Resolver({n: row["title"] for n, row in metadata.items()}, metadata).resolve(q["question"])
            assert resolved.document
            docs = {resolved.document}
        ids = {q["id"]}
        for old_docs, old_ids in list(groups):
            if docs & old_docs:
                groups.remove((old_docs, old_ids))
                docs |= old_docs
                ids |= old_ids
        groups.append((docs, ids))
    families = {q["id"]: q["genre"] for q in gold}
    assert all(len({families[i] for i in ids}) == 1 for _, ids in groups)
    return {qid: sorted(docs)[0] for docs, ids in groups for qid in ids}


def metrics(rows):
    usage = Counter()
    for z in rows:
        usage.update(z["usage"])
    n = len(rows)
    return dict(
        n=n,
        fullySupported=sum(z["supported"] for z in rows),
        correct=sum(z["correct"] for z in rows),
        optionalCalls=sum(z["followupCalls"] for z in rows),
        meanVisibleSourceTokens=mean(z["visible"] for z in rows),
        meanFullModelTokens=(usage["input_tokens"] + usage["output_tokens"]) / n,
        meanUncachedInputTokens=(usage["input_tokens"] - usage["cached_input_tokens"]) / n,
        medianNativeSeconds=median(z["elapsedMs"] for z in rows) / 1000,
        p95NativeSeconds=p95([z["elapsedMs"] / 1000 for z in rows]),
        usage=dict(usage),
    )


def run(stage):
    out = study.root_for(stage)
    design, qs = study.verify_seal(out)
    fixture = study.ROOT / design["fixture"]
    gold = study.read(fixture / "gold.json")
    cluster = source_clusters(gold, fixture)
    grades = {(r["tier"], r["id"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
    matches = defaultdict(dict)
    all_rows = []
    for a in study.read(out / "answers.json"):
        tier, qid, arm = a["tier"], a["id"], a["arm"]
        q = qs[qid]
        g = grades[tier, qid, arm]
        visible = q[arm]["tokens"] + sum(z["packet"]["tokens"] for z in a["followups"])
        z = dict(**a, supported=g["supported"], correct=g["correct"], genre=q["genre"], visible=visible)
        all_rows.append(z)
        matches[tier, qid][arm] = z
    assert len(all_rows) == len(grades) == len(qs) * len(design["arms"]) * len(design["models"])
    arms = design["arms"]
    comparisons = {
        f"{arm} vs {base}": paired(matches, base, arm, cluster)
        for arm in arms
        if arm not in {"flat", "nearby"}
        for base in (["flat", "nearby", "named"] if arm == "linked" else ["flat", "nearby"])
    }
    by_arm = {a: metrics([z for z in all_rows if z["arm"] == a]) for a in arms}
    by_kind = {}
    for keys in [("tier",), ("genre",), ("genre", "tier")]:
        groups = defaultdict(list)
        for z in all_rows:
            groups[tuple(z[k] for k in (*keys, "arm"))].append(z)
        by_kind["+".join(keys)] = [
            {**dict(zip((*keys, "arm"), key, strict=True)), **metrics(rs)} for key, rs in sorted(groups.items())
        ]
    target = out / "paired-source-groups.json"
    study.write_once(
        target,
        dict(
            stage=stage,
            hashes={f: study.filehash(out / f) for f in ["freeze.json", "answers.json", "reviews.json"]},
            sourceGroups=cluster,
            modelAnswersPerArm=len(matches),
            families=len({q["genre"] for q in gold}),
            baselineReceiptStage=design.get("reusedStage"),
            byArm=by_arm,
            detail=by_kind,
            paired=comparisons,
            latency="From native agent launch through answer, including live optional retrieval and host contention.",
            cost="Full model tokens include cached input; visible source includes opening and successful follow-ups.",
        ),
    )
    print(
        stage,
        {
            a: (v["fullySupported"], v["n"], round(v["meanFullModelTokens"]), round(v["medianNativeSeconds"], 1))
            for a, v in by_arm.items()
        },
    )
    for name, v in comparisons.items():
        print(name, v["gainPP"], v["pairedClusterBootstrap95PP"], v["wins"], v["losses"], "clusters", v["clusters"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True)
    run(parser.parse_args().stage)
