"""Describe how changing the production chunk size changes the distribution of returned original evidence."""

from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.eval import production_window_native as trial
from demo.library_transfer.eval import study


def unique_lengths(ranges):
    parts = defaultdict(list)
    for name, line, a, b in ranges:
        parts[name, line].append((a, b))
    totals = defaultdict(int)
    for (name, _), spans in parts.items():
        end = 0
        for a, b in sorted(spans):
            if b > end:
                totals[name] += b - max(a, end)
                end = b
    return totals


def run():
    rows = []
    for panel in trial.PANELS:
        design, qs = study.verify_seal(trial.stage(panel))
        fixture = study.ROOT / design["fixture"]
        owners = {
            v["id"]: v["sourceDocument"] for v in study.read(fixture / "candidates.json") if v.get("sourceDocument")
        }
        for qid, q in qs.items():
            owner = owners[qid]
            for arm in trial.ARMS:
                v = q[arm]
                docs = unique_lengths(v["ranges"])
                length = docs.get(owner, 0)
                rows.append(
                    dict(
                        panel=panel,
                        id=qid,
                        arm=arm,
                        origin=owner,
                        genre=q["genre"],
                        distinctFiles=len(docs),
                        originFirst=v["ranges"][0][0] == owner,
                        originPresent=bool(length),
                        originUniqueCharacters=length,
                        allUniqueCharacters=sum(docs.values()),
                        originCharacterShare=length / sum(docs.values()),
                    )
                )
    summary = []
    for panel in ("all", *trial.PANELS):
        for arm in trial.ARMS:
            c = [r for r in rows if r["arm"] == arm and (panel == "all" or r["panel"] == panel)]
            summary.append(
                dict(
                    panel=panel,
                    arm=arm,
                    n=len(c),
                    meanDistinctFiles=mean(r["distinctFiles"] for r in c),
                    medianDistinctFiles=median(r["distinctFiles"] for r in c),
                    originFirst=sum(r["originFirst"] for r in c),
                    originPresent=sum(r["originPresent"] for r in c),
                    meanOriginShare=mean(r["originCharacterShare"] for r in c),
                )
            )
    study.write_once(
        trial.POOLED / "evidence-distribution.json",
        dict(
            inputs={p: study.filehash(trial.stage(p) / "freeze.json") for p in trial.PANELS},
            rows=rows,
            summary=summary,
            interpretation="The source document is the human question’s original article or report. Other files "
            "may offer alternate proof. Source share counts unique original characters and excludes formatter text.",
        ),
    )
    print(summary)


if __name__ == "__main__":
    run()
