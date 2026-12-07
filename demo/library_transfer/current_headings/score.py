"""Score sealed, identical-boundary heading treatments with the independently frozen exact proof map."""

import gzip
import json
from statistics import mean

from demo.library_transfer.current_baseline.format_coverage import adjusted
from demo.library_transfer.current_baseline.sizes import OUT as ORIGINAL
from demo.library_transfer.current_baseline.sizes import REGISTRY
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.census import OUT as GEO
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.geometry.join import intervals
from demo.library_transfer.geometry.report import table

from .build import ARMS, OUT


def run():
    loc = {(r["panel"], r["id"]): r for r in study.read(GEO / "rows.json")}
    detail = []
    metadata = []
    for label, (panel, _) in REGISTRY.items():
        path = OUT / label / "packets.json.gz"
        seal = study.read(OUT / label / "seal.json")
        assert study.filehash(path) == seal["packetsSHA256"]
        rows = json.loads(gzip.decompress(path.read_bytes()))
        previous = {r["id"]: r for r in study.read(ORIGINAL / label / "exposure.json")["arms"]["v425Nearby"]}
        ev = ProofCoverage(panel)
        adj = adjusted(ev)
        metadata.append(dict(panel=panel, **seal["reach"]))
        for qid, arms in rows.items():
            scores = {}
            for name, v in arms.items():
                p = v["packet"]
                strict = ev.score(qid, p)
                corrected = adj.score(qid, p)
                assert not strict or corrected
                scores[name] = dict(
                    strict=strict,
                    complete=corrected,
                    sourceTokens=p["tokens"],
                    firstCandidate=v["firstCandidate"],
                    sameFirst=v["firstCandidate"] == arms["actual"]["firstCandidate"],
                    sameRank=v["rankingSHA"] == arms["actual"]["rankingSHA"],
                    samePacket=p["text"] == arms["actual"]["packet"]["text"],
                )
            assert scores["actual"]["complete"] == previous[qid]["formatSensitiveCorrected"]
            detail.append(dict(panel=panel, stage=label, id=qid, cluster=loc[panel, qid]["cluster"], arms=scores))
    study.write_once(OUT / "source-rows.json", detail)
    groups = {"All six": detail, "Standalone": [r for r in detail if r["panel"] in ("U1", "U2")]}
    groups.update({v[0]: [r for r in detail if r["panel"] == v[0]] for v in REGISTRY.values()})
    summary = []
    pairs = []
    for tag, rs in groups.items():
        valid = [r for r in rs if r["arms"]["actual"]["complete"] is not None]
        summary.append([tag, len(valid), len(rs), *[sum(r["arms"][a]["complete"] for r in valid) for a in ARMS]])
        for arm in ARMS[1:]:
            differences = [
                dict(cluster=r["cluster"], delta=int(r["arms"]["actual"]["complete"]) - int(r["arms"][arm]["complete"]))
                for r in valid
            ]
            pairs.append(
                dict(
                    panel=tag,
                    control=arm,
                    n=len(valid),
                    all=len(rs),
                    actualWins=sum(r["delta"] == 1 for r in differences),
                    actualLosses=sum(r["delta"] == -1 for r in differences),
                    differencePP=round(100 * mean(r["delta"] for r in differences), 2),
                    sourceCluster95=intervals(differences),
                    identicalReturnedText=sum(r["arms"][arm]["samePacket"] for r in rs),
                    sameFirstHit=sum(r["arms"][arm]["sameFirst"] for r in rs),
                    identicalFullRanks=sum(r["arms"][arm]["sameRank"] for r in rs),
                )
            )
    study.write_once(OUT / "paired.json", pairs)
    md = [
        "# Indexed source heading with the same 425-token chunks",
        "Every variant returns identical original source whenever its ranking agrees. Each searchable document "
        "produces the same vector rows under every treatment. The primary comparison keeps the filename and "
        "title and drops only the carried heading at indexing. Search still returns the original heading if visible.",
        table(
            [
                "Panel",
                "Scorable",
                "All",
                "Actual",
                "File/title + body",
                "Body only",
                "Rotated heading",
                "File/title only",
            ],
            summary,
        ),
        "## Primary paired comparison",
        table(
            [
                "Panel",
                "Actual wins",
                "Actual losses",
                "Net pp",
                "95% source-cluster interval",
                "Same first / all",
                "Same packet / all",
            ],
            [
                [
                    r["panel"],
                    r["actualWins"],
                    r["actualLosses"],
                    r["differencePP"],
                    r["sourceCluster95"],
                    f"{r['sameFirstHit']}/{r['all']}",
                    f"{r['identicalReturnedText']}/{r['all']}",
                ]
                for r in pairs
                if r["control"] == "fileTitleBody"
            ],
        ),
        "## Ingestion reach",
        table(
            [
                "Panel",
                "Files",
                "Chunks",
                "Carried heading",
                "Repeated original heading",
                "Heading differs from title",
                "Rotated heading changed",
            ],
            [
                [
                    r["panel"],
                    r["documents"],
                    r["chunks"],
                    r.get("heading", 0),
                    r.get("repeatedSourceHeading", 0),
                    r.get("nonTitleHeading", 0),
                    r.get("rotatedChanged", 0),
                ]
                for r in metadata
            ],
        ),
        "The rotated-heading diagnostic substitutes another original section name from the same file wherever one "
        "exists. The file/title-only diagnostic removes every chunk body from indexing, keeping every vector row "
        "and the unchanged display. These are source-exposure outcomes on previously used panels.",
    ]
    (OUT / "readout.md").write_text("\n\n".join(md) + "\n")
    print("\n".join(md[:3]))


if __name__ == "__main__":
    run()
