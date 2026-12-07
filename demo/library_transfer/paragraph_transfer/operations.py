"""Collect index sizes, structural reach, exact evidence budgets and paired real examples after scoring."""


from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from . import search, validated
from .fetch import OUT, h


def main():
    d = study.read(validated.DEST / "outcomes.json")
    info = study.read(OUT / "neutral.json")
    queries = {q["id"]: (f, q) for f in info for q in f["questions"]}
    stats = []
    examples = []
    for fam, primary in validated.score.PRIMARY.items():
        group = [r for r in d["documents"] if r["family"] == fam]
        for arm in search.ARMS:
            key = arm.replace("near", "flat") if arm.startswith("near") else arm
            # The common 85-token locator is available to every non-85 reader for an oversized final excerpt.
            keys = {key, "flat85"}
            metrics = [doc["cost"][k] for doc in group for k in keys]
            stats.append(
                dict(
                    family=fam,
                    arm=arm,
                    files=len(group),
                    serviceVectors=sum(x["units"] for x in metrics),
                    indexedOriginalTokens=sum(x["indexedOriginalTokens"] for x in metrics),
                    vectorBytes=sum(x["vectorBytes"] for x in metrics),
                    lexicalBytes=sum(x["lexicalBytes"] for x in metrics),
                    buildSeconds=round(sum(x["buildMs"] for x in metrics) / 1000, 2),
                    mean900Evidence=d["metrics"][fam + "/combined/" + arm + "/900"]["meanTokens"],
                )
            )
        rows = [r for r in d["rows"] if r["family"] == fam]
        for other in ("shifted", "near190", "near425"):
            eligible = [r for r in rows if r["views"]["paragraph/900"][primary] is not None]
            for sign in (1, -1):
                matching = [
                    r
                    for r in eligible
                    if sign * (r["views"]["paragraph/900"][primary] - r["views"][other + "/900"][primary]) > 0
                ]
                if not matching:
                    continue
                w = min(matching, key=lambda v: h("example/" + other + "/" + v["id"]))
                f, q = queries[w["id"]]
                examples.append(
                    dict(
                        family=fam,
                        control=other,
                        direction="gain" if sign == 1 else "loss",
                        possible=len(matching),
                        id=w["id"],
                        title=f["title"],
                        question=q["question"],
                        paragraphResult=w["views"]["paragraph/900"][primary],
                        controlResult=w["views"][other + "/900"][primary],
                        renderedSource=f["document"],
                    )
                )
    study.write_once(validated.DEST / "operations.json", dict(costs=stats, examples=examples))
    md = [
        "# Serving costs and paired examples",
        "The service estimates count the selected candidate index plus the common 85-token crop locator. "
        "An application can reuse that locator across representations. Vector and SQLite lexical bytes are measured "
        "locally and exclude runtime, the shared model and the original files. Build durations reflect the actual "
        "warm embedding cache and concurrent family runs; cold deployment performance needs its own measurement.",
        table(
            [
                "Corpus",
                "Reader",
                "Service vectors",
                "Source tokens indexed",
                "Vector MB",
                "Lexical MB",
                "Build seconds",
                "Mean source tokens returned",
            ],
            [
                [
                    s["family"],
                    s["arm"],
                    s["serviceVectors"],
                    s["indexedOriginalTokens"],
                    round(s["vectorBytes"] / 1e6, 2),
                    round(s["lexicalBytes"] / 1e6, 2),
                    s["buildSeconds"],
                    s["mean900Evidence"],
                ]
                for s in stats
            ],
        ),
        "## Reopen a real case",
        "The first stable-hash question for each observed direction was chosen after evaluation. The denominator column "
        "says how many different examples could have been chosen. Run the local viewer for either reader at 900 tokens.",
        table(
            ["Family", "Comparison", "Direction", "Available examples", "Original question", "ID"],
            [
                [r["family"], r["control"], r["direction"], r["possible"], r["question"].replace("|", " "), r["id"]]
                for r in examples
            ],
        ),
    ]
    (validated.DEST / "operations.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    main()
