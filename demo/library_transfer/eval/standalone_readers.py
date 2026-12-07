"""Join the same two native models on both standalone public libraries, clustering shared source files."""

from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study


def main():
    cases = defaultdict(dict)
    origins = {}
    hashes = {}
    for panel in ("u1", "u2"):
        baseline = study.root_for(panel + "-base")
        canonical = study.root_for("current-size-" + panel)
        for stage in (baseline, canonical):
            design, packets = study.verify_seal(stage)
            fixture = study.ROOT / design["fixture"]
            sources = {r["id"]: r["sourceDocument"] for r in study.read(fixture / "candidates.json")}
            answers = {(a["tier"], a["id"], a["arm"]): a for a in study.read(stage / "answers.json")}
            reviews = study.read(stage / "reviews.json")
            assert reviews["answersSHA256"] == study.filehash(stage / "answers.json")
            hashes[stage.name] = study.filehash(stage / "reviews.json")
            for row in reviews["rows"]:
                t, q, a = (row[k] for k in ("tier", "id", "arm"))
                key = panel + "/" + q
                origins[key] = study.filehash(fixture / "corpus" / sources[q])
                ans = answers[t, q, a]
                cases[t, key][a] = dict(
                    supported=row["supported"],
                    correct=row["correct"],
                    genre=packets[q]["genre"],
                    tokens=ans["usage"]["input_tokens"] + ans["usage"]["output_tokens"],
                    ms=ans["elapsedMs"],
                )
    arms = sorted(next(iter(cases.values())))
    assert len(cases) == 128 and all(sorted(r) == arms for r in cases.values())

    def summary(rows):
        return {
            a: {
                "n": len(rows),
                "supported": sum(v[a]["supported"] for v in rows),
                "correct": sum(v[a]["correct"] for v in rows),
                "meanProviderTokens": mean(v[a]["tokens"] for v in rows),
                "medianElapsedSeconds": median(v[a]["ms"] for v in rows) / 1000,
            }
            for a in arms
        }

    totals = {
        k: summary([v for (tier, q), v in cases.items() if k in ("all", tier, q.split("/")[0])])
        for k in ("all", "luna", "sol", "u1", "u2")
    }
    contrasts = {
        a + " vs " + b: paired(cases, b, a, origins)
        for a in ("structure", "current425Near")
        for b in ("flat", "nearby", "raw425_neighbor", "current500Near")
        if a != b
    }
    out = {
        "reviewHashes": hashes,
        "physicalSourceClusters": len(set(origins.values())),
        "questions": len(origins),
        "panelsAndTiers": totals,
        "contrasts": contrasts,
    }
    study.write_once(study.RECORDS / "standalone-native-readers.json", out)
    print({k: v["supported"] for k, v in totals["all"].items()})


if __name__ == "__main__":
    main()
