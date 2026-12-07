"""Character-level paired opening overlap and file-rank changes, independent of the native answers."""

import json
from collections import Counter
from statistics import median

from demo.library_transfer.eval import study

from .sizes import OUT, REGISTRY


def visible(arm):
    spans = set()
    for r in arm["sources"]:
        assert r["start_line"] == r["end_line"]
        spans.update((r["source_sha256"], r["start_line"], x) for x in range(r["start_char"], r["end_char"]))
    return spans


def main():
    allrows = []
    for k, (panel, _) in REGISTRY.items():
        cases = study.read(OUT / k / "packets.json")
        for q in cases:
            earlier, later = [q["arms"][name] for name in ("v500Nearby", "v425Nearby")]
            a, b = visible(earlier), visible(later)
            jaccard = len(a & b) / len(a | b)
            band = "under 50%" if jaccard < 0.50 else ("50% to under 90%" if jaccard < 0.90 else "90% or more")
            allrows.append(
                dict(
                    id=q["id"],
                    panel=panel,
                    earlierDocument=earlier["sources"][0]["document"],
                    laterDocument=later["sources"][0]["document"],
                    sameVisibleCharacters=a == b,
                    samePromptText=earlier["text"] == later["text"],
                    jaccard=round(jaccard, 4),
                    group=band,
                )
            )
    result = {}
    for group in ("all", *dict.fromkeys(r["panel"] for r in allrows), "standalone"):
        rows = [
            r
            for r in allrows
            if group == "all" or group == r["panel"] or group == "standalone" and r["panel"] in ("U1", "U2")
        ]
        result[group] = dict(
            n=len(rows),
            samePrompt=sum(r["samePromptText"] for r in rows),
            sameCharacters=sum(r["sameVisibleCharacters"] for r in rows),
            medianJaccard=round(median(r["jaccard"] for r in rows), 3),
            changedFirstDocument=sum(r["earlierDocument"] != r["laterDocument"] for r in rows),
            groups=Counter(r["group"] for r in rows),
        )
    study.write_once(OUT / "opening-overlap.json", dict(summary=result, rows=allrows))
    print(json.dumps(result["standalone"], indent=2))


if __name__ == "__main__":
    main()
