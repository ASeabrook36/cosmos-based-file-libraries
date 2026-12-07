"""Pair the fixed production parameter arms and show their vector entry and source-token costs."""

from collections import defaultdict
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.census import OUT as GEO
from demo.library_transfer.geometry.join import intervals
from demo.library_transfer.geometry.report import table

from .sizes import OUT, REGISTRY


def run():
    loc = {(r["panel"], r["id"]): r for r in study.read(GEO / "rows.json")}
    results = []
    sizes = []
    stage_counts = []
    for tag, (panel, _) in REGISTRY.items():
        path = OUT / tag
        rr = study.read(path / "exposure.json")["arms"]
        hashes = study.read(path / "chunk-digests.json")
        size = {v: sum(len(z) for z in docs.values()) for v, docs in hashes.items()}
        sizes.append([panel, size["v500"], size["v425"], size["v190"], round(size["v190"] / size["v500"], 2)])
        counts = {a: sum(z["formatSensitiveCorrected"] is True for z in arr) for a, arr in rr.items()}
        keyed = sum(z["formatSensitiveCorrected"] is not None for z in rr["v500"])
        stage_counts.append(
            [
                panel,
                f"{keyed}/{len(rr['v500'])}",
                *[counts[k] for k in ("v500", "v425", "v190", "v500Nearby", "v425Nearby", "v190Nearby")],
            ]
        )
        for arm in ["v425", "v425Nearby", "v190", "v190Nearby"]:
            baseline = "v500Nearby" if "Nearby" in arm else "v500"
            gold = {z["id"]: z for z in rr[baseline]}
            groups = defaultdict(list)
            for z in rr[arm]:
                b = gold[z["id"]]
                y = z["formatSensitiveCorrected"]
                if y is None:
                    assert b["formatSensitiveCorrected"] is None
                    continue
                info = loc[panel, z["id"]]
                row = dict(
                    id=z["id"],
                    delta=int(y) - int(b["formatSensitiveCorrected"]),
                    cluster=info["cluster"],
                    tokens=z["tokens"] - b["tokens"],
                )
                groups["all"].append(row)
                groups[info["geometry"]].append(row)
            for group, data in groups.items():
                results.append(
                    dict(
                        panel=panel,
                        stage=tag,
                        arm=arm,
                        baseline=baseline,
                        geometry=group,
                        n=len(data),
                        win=sum(z["delta"] == 1 for z in data),
                        loss=sum(z["delta"] == -1 for z in data),
                        deltaPP=round(mean(z["delta"] for z in data) * 100, 2),
                        interval=intervals(data),
                        meanTokenChange=round(mean(z["tokens"] for z in data), 1),
                        moreVectorEntries=(size[arm.removesuffix("Nearby")] - size["v500"]),
                    )
                )
    study.write_once(OUT / "paired.json", results)
    text = [
        "# Production chunk-size comparison",
        (
            "All settings use the same existing parser, native chunker, carried headings, hybrid ranking, "
            "file scope and 900-token cap. Each count indicates an opening packet with a complete known "
            "source proof after the same formatting normalization. The final row is the separate named-file B "
            "replication. Native answers are a separate measurement."
        ),
        table(
            ["Panel", "Scorable/all", "500", "425", "190", "500 adjacent", "425 adjacent", "190 adjacent"], stage_counts
        ),
        "## Index entries",
        table(["Panel", "500", "425", "190", "190/500"], sizes),
        (
            "Each native chunk contributes one vector index entry. A shorter target can increase ingestion "
            "and index costs even when the answerer's packet remains capped at the same size. No Azure "
            "indexing costs were measured."
        ),
        "## Paired outcomes by library",
        table(
            [
                "Panel",
                "Setting",
                "Baseline",
                "Wins",
                "Losses",
                "Net pp",
                "95% source-cluster interval",
                "Mean packet-token change",
            ],
            [
                [
                    r["panel"],
                    r["arm"],
                    r["baseline"],
                    r["win"],
                    r["loss"],
                    r["deltaPP"],
                    r["interval"],
                    r["meanTokenChange"],
                ]
                for r in results
                if r["geometry"] == "all"
            ],
        ),
    ]
    (OUT / "readout.md").write_text("\n\n".join(text) + "\n")


if __name__ == "__main__":
    run()
