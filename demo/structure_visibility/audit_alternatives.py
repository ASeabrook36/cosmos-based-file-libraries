"""Check whether equivalent published passages change the frozen exact-source scoring."""

import argparse
import json
from pathlib import Path

import tiktoken
from score_trial import HERE, LONG_RECORD, RECORD, ROOT, SourceKey, load, report, score_trace

OUTPUT = ROOT / "records/local-structure-visibility-alternative-evidence-20261204.json"
PANELS = {"short": (HERE / "fixture", RECORD), "long": (HERE / "long_fixture", LONG_RECORD)}


def reviewer_input():
    forms = {}
    for panel, (folder, record) in PANELS.items():
        key = SourceKey(folder)
        freeze_name = "fli-structure-visibility" + ("-long" if panel == "long" else "") + "-20261204"
        freeze = load(record)["freeze"] if record.exists() else load(Path("/private/tmp") / freeze_name / "freeze.json")
        cases = []
        for q in load(folder / "evaluation/gold.json"):
            seen = key.delivered(freeze["openings"]["flat"][q["id"]])
            for c in q["claims"]:
                if not any(option <= seen for option in key.claims[q["id"]][c["id"]]):
                    cases.append(
                        {
                            "id": c["id"],
                            "question": q["question"],
                            "fact": c["fact"],
                            "key": [
                                [[s["document"], s["start_line"], s["end_line"]] for s in option]
                                for option in c["alternatives"]
                            ],
                        }
                    )
        sources = {
            f: {str(i): text for i, text in enumerate(lines, 1) if text.strip()} for f, lines in key.lines.items()
        }
        forms[panel] = {"sources": sources, "cases": cases}
    return forms


def normalize(review, key):
    result = {}
    claim_owner = {k: case for case, claims in key.claims.items() for k in claims}
    for claim, alternatives in review.items():
        assert claim in claim_owner
        groups = set()
        for alt in alternatives:
            refs = set()
            for doc, lo, hi in alt:
                assert 1 <= lo <= hi <= len(key.lines[doc])
                refs.update((doc, n) for n in range(lo, hi + 1))
            assert refs
            groups.add(tuple(sorted(refs)))
        result[claim] = groups
    return result


def sensitivity(reviews):
    panels = {}
    enc = tiktoken.get_encoding("cl100k_base")
    for panel, (folder, path) in PANELS.items():
        original = SourceKey(folder)
        a, b = [normalize(r[panel], original) for r in reviews]
        accepted = {}
        for claims in original.claims.values():
            for c, paths in claims.items():
                for alt in sorted(a.get(c, set()) & b.get(c, set())):
                    if any(p <= set(alt) for p in paths):
                        continue
                    paths.append(set(alt))
                    accepted.setdefault(c, []).append(alt)
        rows = [score_trace(original, t, enc) for t in load(path)["trials"]]
        panels[panel] = {"consensusAdditions": accepted, "summary": report(rows)}
    return {"reviews": reviews, "panels": panels}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--prepare", type=Path, help="Write the two blinded source-only review packets")
    cli.add_argument("--reviews", nargs=2, type=Path, help="Write the separate sensitivity record")
    opts = cli.parse_args()
    if opts.prepare:
        opts.prepare.mkdir(parents=True, exist_ok=True)
        (opts.prepare / "sources.json").write_text(json.dumps(reviewer_input(), ensure_ascii=False, indent=2))
        return
    if opts.reviews:
        result = sensitivity([load(p) for p in opts.reviews])
        OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    else:
        stored = load(OUTPUT)
        assert json.loads(json.dumps(sensitivity(stored["reviews"]))) == stored
        result = stored
    for name, panel in result["panels"].items():
        counts = {arm: v["complete"] for arm, v in panel["summary"]["arms"].items()}
        print(name, panel["consensusAdditions"], counts)


if __name__ == "__main__":
    main()
