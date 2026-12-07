"""Compare the three equally sized source openings on a previously consumed development corpus."""

import argparse
from pathlib import Path

from quota_cli import digest, load, save
from score_pilot import covers

from fli_demo.section_links_mcp import LinkedLibrary
from fli_demo.section_row_links_mcp import AnchoredLibrary


def compare(corpus, gold):
    readers = {
        "global_evidence": LinkedLibrary(corpus, "global_evidence"),
        "linked_evidence": LinkedLibrary(corpus, "linked_evidence"),
        "anchored_evidence": AnchoredLibrary(corpus),
    }
    results = {}
    for case in load(gold):
        question = case["question"]
        first = readers["global_evidence"].search(question)["sources"]
        by_arm = {}
        for arm, reader in readers.items():
            sources = reader.extra(question)
            rows = first + [s for s, _ in sources]
            by_arm[arm] = {
                "supplements": [{"citation": s["citation"], **reason} for s, reason in sources],
                "completeListedClaims": [
                    c["id"]
                    for c in case["claims"]
                    if not c.get("abstention") and all(covers(e, rows) for e in c["evidence"])
                ],
            }
        extras = {a: [r["citation"] for r in data["supplements"]] for a, data in by_arm.items()}
        assert (
            len(set(map(len, extras.values()))) == 1
            and extras["anchored_evidence"][:1] == extras["global_evidence"][:1]
        )
        results[case["id"]] = {"question": question, "commonPassages": [r["citation"] for r in first], "arms": by_arm}
    totals = {}
    for arm in readers:
        wins = losses = changed = 0
        for r in results.values():
            a, b = r["arms"][arm], r["arms"]["global_evidence"]
            changed += {s["citation"] for s in a["supplements"]} != {s["citation"] for s in b["supplements"]}
            wins += len(set(a["completeListedClaims"]) - set(b["completeListedClaims"]))
            losses += len(set(b["completeListedClaims"]) - set(a["completeListedClaims"]))
        totals[arm] = {
            "questionsWithDifferentOriginalsVersusGlobal": changed,
            "completeListedClaimsGainedVersusGlobal": wins,
            "completeListedClaimsDisplacedVersusGlobal": losses,
        }
    return {
        "designation": "Development replay of the consumed reserve. Counts represent exact listed source acquisition. "
        "These cases were used to design the anchored candidate and cannot establish held-out answer accuracy.",
        "modelCalls": 0,
        "azureSpendUSD": 0,
        "corpusSHA256": {p.name: digest(p.read_bytes()) for p in sorted(corpus.glob("*.md"))},
        "goldSHA256": digest(gold.read_bytes()),
        "byArm": totals,
        "questions": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = compare(args.corpus, args.gold)
    save(args.output, report)
    print(report["byArm"])
