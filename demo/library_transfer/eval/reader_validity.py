"""Apply independent public-service key validity labels to the completed B and C reader comparisons."""

import argparse
from collections import Counter, defaultdict

from demo.library_transfer import analysis

from . import study


def summarize(letter):
    panel = "external-" + letter + "-scoped"
    path = study.TRIAL / "public_panel" / f"audit-{letter}.json"
    validity = study.read(path)
    target = study.root_for(("raw-" if letter == "b" else "append-") + panel)
    design, packets = study.verify_seal(target)
    fixture = study.ROOT / design["fixture"]
    gold_path = fixture / "gold.json"
    assert study.filehash(gold_path) == validity["keySHA256"]
    gold = {q["id"]: q for q in study.read(gold_path)}
    labels = {r["id"]: r["classification"] for r in validity["rows"]}
    assert set(labels) == {q for q, r in gold.items() if r["genre"] in {"dmv", "studentaid"}}
    assert set(labels.values()) <= {"valid", "underspecified", "invalid_source_key"}
    excluded = {qid for qid, label in labels.items() if label != "valid"}
    data = defaultdict(dict)
    names = set()
    sources = [study.root_for(panel), target] if letter == "b" else [target]
    for folder in sources:
        for r in study.read(folder / "reviews.json")["rows"]:
            t, q, a = r["tier"], r["id"], r["arm"]
            names.add(a)
            if q in excluded:
                continue
            if a in data[t, q]:
                assert data[t, q][a]["caseId"] == r["caseId"]
            else:
                data[t, q][a] = {**r, "genre": gold[q]["genre"]}
    assert len(data) == (len(gold) - len(excluded)) * 2 and all(set(v) == names for v in data.values())
    checks = (
        [(b, "structure") for b in ("flat", "nearby", "raw425", "raw425_neighbor", "raw_multiscale")]
        if letter == "b"
        else [(s, s + "_append") for s in ("structure", "raw_multiscale")]
    )
    documents = {
        r["id"]: r["arms"]["structure"]["resolvedDocument"] for r in study.read(target / "reader-packets.json")
    }
    assert all(documents[q] for q in packets)
    totals = {}
    for tier in study.native.MODELS:
        for arm in sorted(names):
            rows = [v[arm] for (t, _), v in data.items() if t == tier]
            totals[tier + "/" + arm] = {
                "questions": len(rows),
                "fullySupported": sum(r["supported"] for r in rows),
                "correct": sum(r["correct"] for r in rows),
            }
    result = {
        "panel": panel,
        "scope": "Secondary sensitivity using independently source-audited public-service key classifications.",
        "allQuestions": len(gold),
        "classificationCountsAmongAuditedPublicServiceItems": dict(Counter(labels.values())),
        "excluded": sorted(excluded),
        "included": len(gold) - len(excluded),
        "auditPath": str(path.relative_to(study.ROOT)),
        "auditSHA256": study.filehash(path),
        "metrics": totals,
        "paired": {a + " vs " + b: analysis.paired(data, b, a, documents) for b, a in checks},
    }
    out = target / "public-key-validity-sensitivity.json"
    study.write_once(out, result)
    print(out)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("letter", choices=("b", "c"))
    summarize(p.parse_args().letter)
