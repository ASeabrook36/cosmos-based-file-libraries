"""Partition independently graded answers by a second source examiner's verified evidence proof."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.sufficiency.audit import STAGES, select


def report():
    d = study.RECORDS / "source-sufficiency"
    cases, links = select()
    assert links == study.read(d / "design.json")["link"]
    info = study.read(d / "design.json")
    from demo.library_transfer.sufficiency.audit import sig

    assert all(sig(c) == info["inputHashes"][i] for i, c in cases.items())
    first, second = [study.read(d / f"examiner-{i}.json") for i in (1, 2)]
    rows, group, key = [], defaultdict(Counter), {}
    for stage in STAGES:
        p = study.root_for(stage)
        grades = study.read(p / "reviews.json")
        assert grades["answersSHA256"] == study.filehash(p / "answers.json")
        key[stage] = {(r["id"], r["arm"], r["tier"]): r for r in grades["rows"]}
    for link in links:
        i, s = link["case"], link["stage"]
        enough1 = all(f["eligibleProof"] for f in first[i])
        enough2 = all(f["eligibleProof"] for f in second[i])
        for t in study.native.MODELS:
            r = key[s][link["id"], link["arm"], t]
            outcome = ("proof_found" if enough2 else "proof_missing") + (
                "_supported" if r["supported"] else "_unsupported"
            )
            cell = group[s, link["arm"], t]
            cell[outcome] += 1
            cell["attempts"] += 1
            cell["examinerDisagreement"] += int(enough1 != enough2)
            cell["invalidQuote"] += int(any(not f["quotesVerified"] for f in second[i]))
            rows.append(
                {
                    **link,
                    "tier": t,
                    "firstVerified": enough1,
                    "secondVerified": enough2,
                    "fullySupported": r["supported"],
                    "answerCase": r["caseId"],
                    "outcome": outcome,
                }
            )
    return {
        "sources": {k: study.filehash(d / k) for k in ("design.json", "examiner-1.json", "examiner-2.json")},
        "limits": (
            "Failure to verify a sufficient source quotation can reflect missed alternatives. "
            "The second examiner saw the first examiner's proposed quotations."
        ),
        "grouped": [{"stage": s, "arm": a, "tier": t, **counts} for (s, a, t), counts in sorted(group.items())],
        "rows": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.write_text(json.dumps(report(), indent=2) + "\n")


if __name__ == "__main__":
    main()
