"""Generate small human-readable tables from the frozen evidence and paired outcome joins."""

import csv
from collections import Counter

from .census import OUT, read

ORDER = [
    "fits_190",
    "fits_425_only",
    "separated_within_document",
    "over_425_dense_witness",
    "multiple_documents",
    "within_document_distance_unresolved",
    "unknown",
    "unknown_source_key",
    "no_external_positive_witness",
]
LABELS = [
    "≤190",
    "191–425",
    "Gap >425",
    "Dense >425",
    "Multiple files",
    "Unmapped distance",
    "Missing",
    "Faulty key",
    "No positive evidence",
]


def table(headings, rows):
    rows = [headings, ["---"] * len(headings), *rows]
    return "\n".join("| " + " | ".join(map(str, r)) + " |" for r in rows)


def source():
    co = read(OUT / "cohorts.json")
    rows = read(OUT / "rows.json")
    assert all(set(counts) <= set(ORDER) for counts in co["counts"].values())
    data = []
    for p in co["preferred"]:
        counts = co["counts"][p]
        data.append([p, sum(counts.values()), *[counts.get(k, 0) for k in ORDER]])
    whole = read(OUT / "base-rows.json")
    primary = []
    for version in ("whole-lines", "verified-character", "verified-question-composite"):
        counts = Counter(r["geometry"] for r in whole if r["panel"] == "Primary" and r["version"] == version)
        primary.append([version, sum(counts.values()), *[counts[k] for k in ORDER]])
    x = [r for r in rows if r["chosenSupplemental"]]
    n = sum(r["acceptedSupplementaryProofs"] for r in rows)
    text = [
        "# Where a complete known proof fits",
        (
            "Each row keeps its full question denominator. The inclusive widths use cl100k_base tokens of "
            "one continuous source interval, counting the words between required excerpts. Each target may "
            "have several sufficient proofs. The table uses the cheapest known one that survived the "
            "corresponding source audit."
        ),
        table(["Panel", "All questions", *LABELS], data),
        (
            "Gap >425 means a single-document interval spanning a known proof is wider than 425 tokens "
            "although the disjoint evidence itself fits within 425. Dense >425 means even the known evidence "
            "union exceeds 425. Multiple files means every documented sufficient proof uses multiple "
            "original documents. A missing, damaged or under-specified key cannot establish a distance. "
            "Positive evidence excludes abstention-only conversational targets. The OCR diagnostic appears "
            "separately."
        ),
        "## Effect of the width of the source key",
        table(["Primary evidence version", "All", *LABELS], primary),
        (
            "The original generous version retains entire lines or line ranges. The strict version requires "
            "independently verified excerpts for every originally assigned fact. The question-composite "
            "version accepts existing independently checked excerpts in that question jointly, including the "
            "two cases that had ambiguous same-fact attribution."
        ),
        (
            f"The additional cross-panel source search produced {n} independently accepted and mappable "
            f"alternative proofs. One of these became the cheapest known proof on {len(x)} questions. Source "
            "review was deliberately concentrated on missing anchors or wide original spans. Every declined "
            "or unmappable proposal remains in the receipt files."
        ),
        "## Source families",
        table(
            ["Panel", "Family", "All", *LABELS],
            [
                [p, g, sum(c.values()), *[c.get(k, 0) for k in ORDER]]
                for p in co["preferred"]
                for g, c in sorted(co["byGenre"][p].items())
            ],
        ),
    ]
    (OUT / "source-tables.md").write_text("\n\n".join(text) + "\n")


def outcomes():
    data = read(OUT / "outcome-latest.json")
    done = [z for z in data["results"] if z["status"] == "complete"]
    fields = [
        "panel",
        "mode",
        "stage",
        "arm",
        "baselineStage",
        "baseline",
        "tier",
        "dimension",
        "level",
        "n",
        "clusters",
        "candidateSupported",
        "baselineSupported",
        "wins",
        "losses",
        "deltaPP",
        "clusterInterval",
        "meanNativeTokenDifference",
        "medianPairedEpisodeMsDifference",
        "meanOptionalCallDifference",
    ]
    with (OUT / "outcome-cells.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(done)
    high = [z for z in done if z["mode"] == "named-file interactive" and z["dimension"] in ("all", "opportunity")]
    headings = [
        "Panel",
        "Reader",
        "Against",
        "Evidence",
        "Questions",
        "Wins/losses",
        "Net pp",
        "95% cluster interval",
        "Mean token change",
        "Median time change (s)",
    ]

    def result(z):
        ci = z["clusterInterval"]
        return [
            z["panel"],
            z["tier"],
            z["baseline"],
            z["level"],
            z["n"],
            f"{z['wins']}/{z['losses']}",
            z["deltaPP"],
            f"{ci[0]:g} to {ci[1]:g}" if ci else "fewer than 5 clusters",
            z["meanNativeTokenDifference"],
            round(z["medianPairedEpisodeMsDifference"] / 1000, 1),
        ]

    text = [
        "# Supported answers by known evidence distance",
        (
            "All contrasts retain the same question IDs, file library, source cap and model. The "
            "all-questions row includes source problems and unknown distances. Dispersed includes separated "
            "same-file proofs and proofs requiring multiple original files. Within 425 includes both compact "
            "bins. Each paired win is a fully supported answer with the candidate and an unsupported answer "
            "with the control. The reverse is a loss. The cluster interval resamples source-connected groups "
            "and is descriptive in this post hoc breakdown."
        ),
        "## Named-file interactive trials",
        table(headings, [result(z) for z in high]),
        "## Other whole-panel comparisons",
    ]
    text.append(
        table(
            ["Candidate", "Stage", *headings],
            [
                [z["arm"], z["stage"], *result(z)]
                for z in done
                if z["dimension"] == "all" and z["mode"] != "named-file interactive"
            ],
        )
    )
    pending = [z for z in data["results"] if z["status"] != "complete"]
    text.extend(
        [
            "## Incomplete or unmatched contrasts",
            table(
                ["Panel", "Stage", "Candidate", "Baseline stage", "Baseline", "Status"],
                [[z["panel"], z["stage"], z["arm"], z["baselineStage"], z["baseline"], z["status"]] for z in pending],
            ),
        ]
    )
    (OUT / "outcome-tables.md").write_text("\n\n".join(text) + "\n")


if __name__ == "__main__":
    source()
    if (OUT / "outcome-latest.json").exists():
        outcomes()
