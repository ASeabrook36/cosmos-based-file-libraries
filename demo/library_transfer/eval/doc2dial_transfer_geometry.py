"""Compare the available official evidence and its position across the original and newly sampled agencies."""

import gzip
import json
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.eval import doc2dial_neighbors as study_arm
from demo.library_transfer.eval import doc2dial_sections as trial
from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader.engine import tokens


def run():
    result = []
    cohorts = defaultdict(list)
    stages = {}
    for label, root in study_arm.SOURCES.items():
        stages[label] = study.filehash(root / "selection-lock.json")
        for p in "AB":
            d = root / p
            gold = {q["id"]: q for q in study.read(d / "gold.json")}
            proofs = {q["id"]: q for q in study.read(d / "proof.json")}
            primary = json.loads(gzip.decompress((d / "openings.json.gz").read_bytes()))
            short = study.read(d / "short-controls.json")["rows"]
            poses = {k: reader.Source(k, (d / "corpus" / k).read_text()) for k in study.read(d / "files.json")}
            for v in primary + short:
                if v["cap"] != 300 or v["arm"] not in study_arm.ARMS:
                    continue
                key = v["id"]
                ref = proofs[key]
                doc = ref["document"]
                src = poses[doc]
                sol = ref["solution"]
                req = ref["condition"]
                left = min(x[0] for x in sol)
                right = max(x[1] for x in sol)
                witness = [z for z in src.sections if any(x[0] < z.hi and x[1] > z.lo for x in sol)]
                shown = [(a, b) for k, a, b in v["ranges"] if k == doc]
                row = dict(
                    panel=p,
                    study=label,
                    id=key,
                    genre=gold[key]["genre"],
                    scope=v["scope"],
                    arm=v["arm"],
                    tokens=v["tokens"],
                    complete=trial.contains(sol, shown),
                    conditionsAlso=trial.contains(sol + req, shown),
                    firstFile=v["ranges"][0][0] == doc,
                    anyFile=bool(shown),
                    referenceSpans=len(sol),
                    originalFileTokens=tokens(src.text),
                    officialSpanTokens=sum(tokens(src.text[a:b]) for a, b, _, _ in sol),
                    governingSections=len(witness),
                    completeGoverningTokens=sum(tokens(src.card(z)) for z in witness),
                    minWindowTokens=tokens(src.text[left:right]),
                    firstPosition=left / len(src.text),
                )
                result.append(row)
                for g in ((label, p), (label, "all"), (label, row["genre"]), ("pooled", "all")):
                    cohorts[g, row["scope"], row["arm"]].append(row)
    summaries = []
    for ((label, p), scope, arm), rs in sorted(cohorts.items()):
        summaries.append(
            dict(
                study=label,
                panel=p,
                scope=scope,
                arm=arm,
                n=len(rs),
                supportedSource=sum(r["complete"] for r in rs),
                conditionAndSource=sum(r["conditionsAlso"] for r in rs),
                meanSourceTokens=mean(r["tokens"] for r in rs),
                firstFileHits=sum(r["firstFile"] for r in rs),
                sourceFilePresent=sum(r["anyFile"] for r in rs),
                singleGoverningSection=sum(r["governingSections"] == 1 for r in rs),
                allGoverningSectionsFit=sum(r["completeGoverningTokens"] <= 300 for r in rs),
                medianMinWitnessWindowTokens=median(r["minWindowTokens"] for r in rs),
                medianPosition=median(r["firstPosition"] for r in rs),
            )
        )
    study.write_once(
        study.root_for("doc2dial-neighbor-transfer") / "source-geometry.json",
        dict(
            inputs=stages,
            allowance=300,
            method="Post hoc description of human designated spans, source locations and physically returned ranges. "
            "The outcome of this check does not gate the prespecified follow-on native answer trial.",
            summary=summaries,
            rows=result,
        ),
    )
    print(len(result), flush=True)


if __name__ == "__main__":
    run()
