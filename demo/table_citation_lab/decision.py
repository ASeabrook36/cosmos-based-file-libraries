"""Build aggregate paired evidence results without combining different answers or reader conditions."""

from collections import Counter

import trial


def stats(rows):
    out = {}
    for tier in trial.MODELS:
        rs = [r for r in rows if r["tier"] == tier]
        indexed = {(r["id"], r["arm"]): r for r in rs}
        ids = sorted({r["id"] for r in rs})
        counts = Counter()
        for q in ids:
            old, new = indexed[q, "literal"], indexed[q, "with_headers"]
            counts.update(
                dict(
                    n=1,
                    literal=old["supported"],
                    withHeaders=new["supported"],
                    literalCorrect=old["correct"],
                    withHeadersCorrect=new["correct"],
                    won=new["supported"] and not old["supported"],
                    lost=old["supported"] and not new["supported"],
                    factualFlips=old["correct"] != new["correct"],
                )
            )
        out[tier] = dict(counts)
    return out


def main():
    base = trial.OUT
    dests = {
        "historical": base / "line-open/prior",
        "stationsAndPenguins": base / "line-open/fresh",
        "office": base / "line-open/native",
        "demographicsAndVehicles": base / "line-transfer",
    }
    allcases = []
    out = {}
    for name, path in dests.items():
        rows = trial.read(path / "reviews.json")["rows"]
        out[name] = stats(rows)
        allcases.extend([{**r, "id": name + "/" + r["id"]} for r in rows])
    out["all"] = stats(allcases)
    out["total"] = {k: sum(v[k] for v in out["all"].values()) for k in next(iter(out["all"].values()))}
    audits = [
        trial.read(base / f"witness-{name}.json")["overall"] for name in ("prior", "fresh", "native", "line-transfer")
    ]
    out["specifiedSourceCoordinates"] = {
        k: sum(a[k] for a in audits)
        for k in (
            "answers",
            "literalAllWitnesses",
            "withHeadersAllWitnesses",
            "exactWitnessGains",
            "exactWitnessLosses",
        )
    }
    assert out["specifiedSourceCoordinates"]["answers"] == out["total"]["n"]
    print(out)
    trial.save(base / "passive-outcomes.json", out)


if __name__ == "__main__":
    main()
