"""Score published page annotations after retrieval and report conventions independently of native answers."""

import ast
import gzip
import json
from collections import Counter
from statistics import mean

from demo.library_transfer.eval import study

from . import prepare


def summarize():
    path = prepare.DATA / "mmlong-samples-v2.json"
    assert prepare.blob(path.read_bytes()) == study.read(prepare.OUT / "selection.json")["annotationBlob"]
    labels = {(q["doc_id"], q["question"]): q for q in study.read(path)}
    rows = []
    totals = Counter()
    for panel in "AB":
        files = sorted((prepare.OUT / panel / "openings").glob("*.json.gz"))
        assert len(files) == 14
        for p in files:
            contents = json.loads(gzip.decompress(p.read_bytes()))
            n = contents["pages"]
            totals["documents"] += 1
            totals["physicalPages"] += n
            totals["blankExtractionPages"] += contents["blankPages"]
            totals["sourceTokens"] += contents["textTokens"]
            totals["indexedPassages"] += contents["units"]
            for r in contents["rows"]:
                gold = labels[r["document"], r["question"]]
                refs = ast.literal_eval(gold["evidence_pages"])
                categories = ast.literal_eval(gold["evidence_sources"])
                choices = {k: v["pages"] for k, v in r["views"].items() if k != "pageImage"}
                choices.update(
                    {
                        f"{method}-top{count}": r["lookup"][key][:count]
                        for method, key in [("passage", "rankedMatchPages"), ("page", "directPageOrder")]
                        for count in (1, 3, 5)
                    }
                )
                result = {}
                for k, seen in choices.items():
                    result[k] = {}
                    for delta in (-1, 0, 1):
                        needed = {i + delta for i in refs}
                        valid = bool(needed and min(needed) >= 1 and max(needed) <= n)
                        result[k][str(delta)] = (
                            dict(
                                any=bool(needed.intersection(seen)),
                                all=needed.issubset(seen),
                                fraction=len(needed.intersection(seen)) / len(needed),
                                valid=valid,
                            )
                            if needed
                            else None
                        )
                rows.append(
                    dict(
                        id=r["id"],
                        panel=panel,
                        genre=r["genre"],
                        document=r["document"],
                        native=r["native"],
                        answerable=str(gold["answer"]).strip().casefold() != "not answerable",
                        originalPageLabels=refs,
                        sourceTypes=categories,
                        documentPages=n,
                        results=result,
                    )
                )
    sums = {}
    for group in ("all", "A", "B"):
        selected = [r for r in rows if group == "all" or r["panel"] == group]
        with_pages = [r for r in selected if r["originalPageLabels"] and r["answerable"]]
        ss = {}
        for method in with_pages[0]["results"]:
            ss[method] = {}
            for delta in ("-1", "0", "1"):
                # Invalid labels are visible and retained in the denominator across conventions.
                stats = [r["results"][method][delta] for r in with_pages]
                ss[method][delta] = dict(
                    n=len(stats),
                    inRange=sum(x["valid"] for x in stats),
                    all=sum(x["all"] for x in stats),
                    any=sum(x["any"] for x in stats),
                    meanFraction=mean(x["fraction"] for x in stats),
                )
        sums[group] = dict(
            n=len(selected),
            answerableWithPages=len(with_pages),
            nativeQuestions=sum(r["native"] for r in selected),
            methods=ss,
        )
    study.write_once(
        prepare.OUT / "locations.json",
        dict(
            corpus=dict(totals),
            summaries=sums,
            rows=rows,
            metric=(
                "Physical-page location only. Gold page membership does not establish that a visible passage "
                "contains the answer. Offsets are sensitivity checks."
            ),
        ),
    )
    print(totals, {k: v["0"]["all"] for k, v in sums["all"]["methods"].items()}, flush=True)


if __name__ == "__main__":
    summarize()
